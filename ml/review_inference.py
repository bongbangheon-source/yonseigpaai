"""Internal predictions, protected resumable storage and review-level score inputs."""

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import islice

from apps.api.review_evidence import MetricEvidence, score_evidence
from ml.review_metrics import decisions
from ml.review_training_data import ATTRIBUTES, HEADS, LEAVES, private_path

NUMERIC = re.compile(
    r"(?P<label>시험|과제|발표)\s*(?:을|를|은|는|횟수)?\s*(?P<count>\d{1,3})\s*(?P<unit>회|번|개)"
    r"|(?P<weight_label>출석|평가|과제|시험)\s*(?:비중)?\s*(?P<weight>\d{1,3}(?:\.\d{1,2})?)\s*%"
)


def classify(model, thresholds, examples, model_version, *, source, with_context=False):
    if source not in {"synthetic", "authorized"}:
        raise ValueError("review_inference_not_approved")
    if model is None:
        return [{"state": "model_unavailable"} for _ in examples]
    if source == "synthetic" and any(not row.review_id.startswith("syn-") for row in examples):
        raise ValueError("expected_synthetic_identity")
    if not examples:
        return []
    texts = [row.text for row in examples]
    if with_context:
        groups = defaultdict(list)
        for i, row in enumerate(examples):
            groups[row.review_id].append((row.origin.start, i))
        for group in groups.values():
            order = [i for _, i in sorted(group)]
            for position, i in enumerate(order):
                nearby = order[max(0, position - 1):position + 2]
                texts[i] = " [SEP] ".join([examples[i].text, *(examples[j].text for j in nearby if i != j)])
    raw = model.scores(texts)
    selection = decisions(raw, thresholds, len(examples))
    retained = model.retained_ranges(texts) if hasattr(model, "retained_ranges") else list(map(len, texts))
    results = []
    for row, chosen, end in zip(examples, selection, retained, strict=True):
        end = min(end, len(row.text)) if end is not None else None
        leaves = {key for key, (index, _) in chosen.items() if key in LEAVES and index == 1}
        details = {}
        for key, (index, confidence) in chosen.items():
            owner = ATTRIBUTES[key][0] if key in ATTRIBUTES else key.removeprefix("direction:")
            if owner not in leaves or end is None or end == 0:
                continue
            details[key] = {"value": HEADS[key][index], "confidence": confidence,
                            "span": [row.origin.start, row.origin.start + end]}
        conflicts = []
        for noun, keys in (("teamwork", ("burden",)), ("assignment", ("volume", "difficulty", "burden"))):
            if details.get(f"{noun}_presence", {}).get("value") == "ABSENT":
                for field in keys:
                    name = f"{noun}_{field}"
                    if name in details:
                        conflicts.append(name)
                        details.pop(name)
        facts = []
        for match in NUMERIC.finditer(row.text[:end] if end is not None else ""):
            is_weight = match["weight"] is not None
            number = float(match["weight"]) if is_weight else int(match["count"])
            # A partial match before clipping is not suitable evidence.
            if (is_weight and number > 100) or (end < len(row.text) and match.end() >= end):
                continue
            facts.append({"kind": "grading_weight" if is_weight else "reported_count",
                          "label": match["weight_label"] if is_weight else match["label"], "value": number,
                          "unit": "%" if is_weight else match["unit"],
                          "span": [row.origin.start + match.start(), row.origin.start + match.end()],
                          "state": "student_claim_needs_review"})
        results.append({"dataset_version": row.dataset_version, "model_version": model_version, "source": source,
                        "review_id": row.review_id, "sentence_id": row.sentence_id, "course": row.course,
                        "term": row.term, "duplicates": row.duplicate_groups,
                        "topic_groups": sorted({LEAVES[key] for key in leaves}), "topic_details": details,
                        "claims": facts, "retained_end": None if end is None else row.origin.start + end,
                        "truncated": None if end is None else end < len(row.text), "conflicts": conflicts,
                        "attributes_unknown": sorted(ATTRIBUTES.keys() - details.keys()),
                        "state": "needs_review" if details or facts else "abstained"})
    return results


def resume_batch(path, model, thresholds, rows, model_version, *, source, batch_size=32):
    path = private_path(path)
    if not 1 <= batch_size <= 256 or model is None:
        raise ValueError("inference_unavailable_or_bad_batch")
    stream = iter(rows)
    counts = {"created": 0, "replayed": 0}
    with closing(sqlite3.connect(path)) as db:
        db.execute("""create table if not exists predictions (
            dataset text, model text, sentence text, input_hash text not null, result text not null,
            primary key(dataset,model,sentence))""")
        while batch := list(islice(stream, batch_size)):
            db.execute("begin immediate")
            pending, ids = [], set()
            for row in batch:
                key = (row.dataset_version, model_version, row.sentence_id)
                if key in ids:
                    raise ValueError("duplicate_sentence_in_batch")
                ids.add(key)
                digest = sha256(json.dumps([row.review_id, row.course, row.term, row.text,
                                            row.origin.model_dump(), row.duplicate_groups], ensure_ascii=False)
                                .encode("utf-8")).hexdigest()
                stored = db.execute("select input_hash from predictions where dataset=? and model=? and sentence=?",
                                    key).fetchone()
                if stored:
                    if stored[0] != digest:
                        raise ValueError("inference_input_revision_changed")
                    counts["replayed"] += 1
                else:
                    pending.append((row, key, digest))
            predictions = classify(model, thresholds, [item[0] for item in pending], model_version, source=source)
            with db:
                for (_, key, digest), result in zip(pending, predictions, strict=True):
                    db.execute("insert into predictions values (?,?,?,?,?)",
                               (*key, digest, json.dumps(result, ensure_ascii=True)))
                    counts["created"] += 1
    return counts


SCORES = {
    "grade": ("grade_generosity", {"GENEROUS": 100, "NORMAL": 50, "STRICT": 0}),
    "teamwork": ("teamwork_burden", {"LOW": 100, "MEDIUM": 50, "HIGH": 0}),
    "assignment": ("assignment_burden", {"LOW": 100, "MEDIUM": 50, "HIGH": 0}),
}


def review_estimates(results):
    """Retain conflicting values and use one observation per review and metric."""
    results = list(results)
    aliases, first = {}, {}

    def root(subject):
        aliases.setdefault(subject, subject)
        while aliases[subject] != subject:
            subject = aliases[subject]
        return subject

    for row in results:
        scope = (row["dataset_version"], row["model_version"], row["course"], row["term"])
        subject = (*scope, row["review_id"])
        root(subject)
        for group in row.get("duplicates", []):
            a, b = sorted((root(subject), root(first.setdefault((*scope, group), subject))))
            aliases[b] = a
    grouped = defaultdict(set)
    for row in results:
        dataset, model, course, term, key = root((row["dataset_version"], row["model_version"], row["course"],
                                                row["term"], row["review_id"]))
        subject = (dataset, model, key, course, term)
        values = row["topic_details"]
        for metric, (key, scale) in SCORES.items():
            detail = values.get(key, {}).get("value")
            if metric != "grade":
                presence = values.get(f"{metric}_presence", {}).get("value")
                if any(name.startswith(f"{metric}_") for name in row.get("conflicts", ())):
                    grouped[*subject, metric].add("CONFLICT")
                observations = {v for v in (presence, detail)
                                if v in (*scale, "ABSENT", "PRESENT", "CONDITIONAL")}
                if observations:
                    grouped[*subject, metric].update(observations)
            elif detail in (*scale, "MIXED"):
                grouped[*subject, metric].add(detail)
    for key, raw in grouped.items():
        metric = key[-1]
        _, scale = SCORES[metric]
        burden = raw.intersection(scale)
        if raw == {"ABSENT"}:
            score, state = 100, "MODEL_ESTIMATED"
        elif len(burden) == 1 and not raw.intersection({"CONDITIONAL", "MIXED", "ABSENT", "CONFLICT"}):
            score, state = scale[next(iter(burden))], "MODEL_ESTIMATED"
        else:
            score = None
            conflicted = "CONFLICT" in raw or len(burden) > 1 or "ABSENT" in raw and len(raw) > 1
            state = "conflict" if conflicted else "UNKNOWN"
        yield {"subject": key, "raw": sorted(raw), "score": score, "state": state,
               "review_status": "needs_review", "service_available": False}


def preview_estimated_score(observations, reference_term):
    """Compare one hypothetical course's estimates with the Phase 07 numeric engine."""
    grouped = defaultdict(lambda: defaultdict(list))
    seen, scopes = set(), set()
    for row in observations:
        dataset, model, _review, course, term, metric = row["subject"]
        scopes.add((dataset, model, course))
        if row["subject"] in seen:
            raise ValueError("duplicate_review_metric")
        seen.add(row["subject"])
        if row["state"] == "MODEL_ESTIMATED" and term is not None:
            grouped[metric][term].append(row["score"])
    if len(scopes) > 1:
        raise ValueError("mixed_estimate_scope")
    metrics = {metric: MetricEvidence(scale="normalized_0_100", buckets=[
        {"term": term, "count": len(values), "mean": sum(values) / len(values)}
        for term, values in sorted(periods.items())
    ]) for metric, periods in grouped.items()}
    output = score_evidence(metrics, reference_term)
    for detail in output["metrics"].values():
        if detail["score"] is not None:
            detail["state"] = "MODEL_ESTIMATED"
    return {"review_state": "needs_review", "service_available": False, "calculation": output}


def rag_reference(result):
    """Metadata-only record for the later approved retrieval pipeline."""
    return {key: result[key] for key in ("dataset_version", "review_id", "sentence_id", "course", "term",
                                        "model_version", "source", "topic_groups", "topic_details",
                                        "retained_end", "truncated")} | {
        "official_course_id": None, "verified_instructor_id": None, "verified_section_id": None,
        "review_status": "needs_review", "publication": "restricted",
    }
