"""Adapt approved observations to official course, instructor and section identities."""

from collections import defaultdict
from datetime import date
from math import fsum
from unicodedata import normalize

from apps.api.catalogue_routes import section_details
from apps.api.review_evidence import (
    MetricEvidence,
    ReviewWeights,
    academic_ordinal,
    score_evidence,
    summarize_metric,
    term_cutoff,
)

RPC = "/rest/v1/rpc/approved_review_evidence"
PREFERENCES = "/rest/v1/student_review_preferences"

# Exact plan-revision evidence only. Other plans keep the official operations state unknown.
SYLLABUS_TEAMWORK = {("2026-2", "sinchon", "ECO3104", "01", "00", 1): (True, "C06 PDF 2쪽")}


def instructor_key(name):
    return " ".join(normalize("NFKC", name).split()).casefold()


def syllabus_facts(section):
    syllabus = section.get("syllabus") or {}
    key = (section["term"], section["campus"], section["course_code"], section["section"], section["lab"],
           syllabus.get("revision"))
    state, evidence = SYLLABUS_TEAMWORK.get(key, (None, None))
    return {"teamwork": state, "teamwork_source": evidence, "syllabus_available": bool(syllabus),
            "grading_conflict": key == ("2026-2", "international", "STA1002", "04", "00", 1)}


def load_evidence(store, term, *, codes=None):
    return store.request("POST", RPC, data={"available_until": term_cutoff(term).isoformat(),
                                          "course_codes": sorted(codes) if codes is not None else None})


def stored_weights(profile_id, bearer, store):
    rows = store.request("GET", f"{PREFERENCES}?profile_id=eq.{profile_id}&select=rating,grade,teamwork,assignment",
                         bearer=bearer)
    return ReviewWeights.model_validate(rows[0]) if rows else ReviewWeights()


def collect_metrics(rows):
    choices = defaultdict(list)
    for row in rows:
        choices[row["metric"]].append(row)
    metrics = {}
    for name, group in choices.items():
        first = group[0]
        if first["review_term"]:
            buckets = [{"term": row["review_term"], "count": row["sample_count"], "mean": row["mean"]}
                       for row in group if row["review_term"]]
            if len({row["term"] for row in buckets}) != len(buckets):
                continue
            total = sum(row["original_count"] for row in group) if all(row["original_count"] for row in group) else None
            metrics[name] = MetricEvidence(scale=first["scale"], buckets=buckets, original_count=total)
        elif len(group) == 1:
            metrics[name] = MetricEvidence(scale=first["scale"], aggregate=first["mean"],
                                           count=first["sample_count"], raw=first["raw"])
    return metrics


class EvidenceIndex:
    def __init__(self, rows):
        self.groups = defaultdict(dict)
        for row in rows:
            subject = (row["scope"], instructor_key(row["instructor"] or ""), row["section_id"])
            snapshot = (row["observed_on"], row["source_revision"], row["origin"], row["deduplication"])
            self.groups[row["code"]].setdefault(subject, {}).setdefault(snapshot, []).append(row)
        self.groups = {code: {subject: {key: collect_metrics(rows) for key, rows in snapshots.items()}
                              for subject, snapshots in subjects.items()} for code, subjects in self.groups.items()}
        self.prior_cache = {}

    def basis(self, code, subject, term):
        cutoff = min(term_cutoff(term), date.today()).isoformat()
        snapshots = self.groups.get(code, {}).get(subject, {})
        version = max((key for key in snapshots if key[0] <= cutoff and snapshots[key]), default=None)
        return (version, snapshots[version]) if version else (None, {})

    def priors(self, term, origin, target):
        key = (term, origin, target)
        if key in self.prior_cache:
            return self.prior_cache[key]
        samples = defaultdict(list)
        for other in self.groups.keys() - {target}:
            source, metrics = self.basis(other, ("course", "", None), term)
            if not source or source[2] != origin:
                continue
            for name, metric in metrics.items():
                row = summarize_metric(metric, academic_ordinal(term))
                if row and row["sample_count"]:
                    samples[name].append((row["mean"], row["weighted_count"] or row["sample_count"]))
        priors = {}
        for name, rows in samples.items():
            strength = fsum(count for _, count in rows)
            if len(rows) >= 5 and strength >= 30:
                priors[name] = fsum(score * count for score, count in rows) / strength
        self.prior_cache[key] = priors
        return priors

    def score(self, code, term, weights=None, *, section=None, instructor=None):
        subjects = [("course", "", None)]
        teachers = section_details(section)["instructor_names"] if section is not None else []
        # Exact verified single-instructor matches. Team-taught and unassigned sections fall back to course-level.
        name = instructor if section is None else teachers[0] if len(teachers) == 1 else None
        if name:
            subjects.insert(0, ("instructor", instructor_key(name), None))
            if section is not None:
                subjects.insert(0, ("section", instructor_key(name), section["id"]))
        for subject in subjects:
            version, metrics = self.basis(code, subject, term)
            if version:
                observed_on, revision, origin, deduplication = version
                scored = score_evidence(metrics, term, weights, scope=subject[0],
                                        priors=self.priors(term, origin, code))
                if scored["observed_score"] is not None:
                    return {**scored, "course_code": code, "instructor": name if subject[1] else None,
                            "section_match": "verified" if subject[2] else "unverified",
                            "instructor_match": "verified" if subject[1] else "unverified",
                            "observed_on": observed_on, "source_revision": revision,
                            "source": origin, "deduplication": deduplication}
        return {**score_evidence({}, term, weights, availability="unavailable"), "course_code": code,
                "instructor": None, "instructor_match": "unverified", "section_match": "unverified"}


def rank_key(item):
    score = item["evaluation"]
    value = score["rank_score"]
    age = min((row["latest_age"] for row in score["metrics"].values() if row.get("latest_age") is not None),
              default=float("inf"))
    return (value is None, -(value or 0), -score["coverage"], score["instructor_match"] != "verified",
            age, -(score["sample_strength"] or 0), item["course_code"], item.get("section_id") or "")
