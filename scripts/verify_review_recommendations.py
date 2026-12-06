"""Audit protected archive aggregates locally and optionally store private I rating buckets."""

import argparse
import json
import re
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from unittest.mock import patch

from apps.api.catalogue_routes import CatalogueQuery, read_catalogue, section_details
from apps.api.review_catalog import instructor_key
from apps.api.review_evidence import (
    PRESETS,
    MetricEvidence,
    academic_ordinal,
    distribution,
    rating_score,
    score_evidence,
    summarize_metric,
)
from apps.api.roadmap_inputs import digest
from apps.api.student_store import StudentStore
from collectors.everytime.ybigta_archive import COURSE, records, require
from scripts.import_ybigta_archive import file_hash, official_course_codes
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, cli
from scripts.phase00_inventory import source_root

PRIVATE = ROOT / "artifacts/private"
FOCUS = ("ECO1003", "ECO1101", "ECO1103", "ECO1104", "ECO2101", "ECO2102")
COUNTS = dict(zip(FOCUS, (0, 60, 238, 213, 218, 221), strict=True))
MODES = ("all", "within_section", "conservative")
REFERENCE = "2026-2"
RATES = {20, 40, 60, 80, 100}

BASELINE = """
select s.checksum as source_checksum, b.row_counts->'counts' as counts, b.row_counts->'groups' as groups,
  b.row_counts->'files' as files, b.row_counts->'catalogue_mapping'->'counts' as matches,
  b.row_counts->'catalogue_mapping'->'cancelled_section_candidates' as cancelled,
  b.row_counts->'labels'->'label_counts' as label_counts,
  (select count(*) from private.everytime_review_observations) as review_rows,
  (select count(*) from private.yonsei_integrated_sections) as sections,
  (select count(*) from private.yonsei_integrated_sections where status='cancelled') as cancelled_sections,
  (select count(*) from public.syllabi sy join private.yonsei_integrated_sections sec on sec.id=sy.section_id) as syllabi,
  jsonb_array_length(public.approved_review_evidence(current_date)) as approval_function_rows,
  (select count(*) from private.review_score_observations) as private_score_rows
from private.import_batches b join private.data_sources s on s.id=b.source_id
where b.importer_version='ybigta-archive-audit-v2' order by b.created_at desc limit 1;
"""


def sql(statement, *, write=False):
    with NamedTemporaryFile(dir=DEV_DIR, prefix="review-score-", suffix=".sql", delete=False) as handle:
        target = Path(handle.name)
        handle.write(statement.encode("utf-8"))
    try:
        return json.loads(cli(DEV_DIR, DEV_ID, "db", "query", *(() if write else ("--read-only",)),
                              "--file", str(target)))["rows"]
    finally:
        target.unlink()


def numeric_archive(path):
    samples = defaultdict(Counter)
    seen = set()
    rate_counts, stage_counts, course_counts = Counter(), Counter(), Counter()
    for item in records(path):
        code, term, rate = (item[field] for field in ("course_code", "term", "rate_raw"))
        require(COURSE.fullmatch(code) and rate in RATES and item["rating_5_inferred"] == rate / 20,
                "archive_rating_invalid")
        term = term.replace("-summer", "-3").replace("-winter", "-4")
        require(re.fullmatch(r"(19|20)\d{2}-[1-4]", term), "archive_term_invalid")
        rate_counts[rate] += 1
        course_counts[code] += 1
        cross = item["cross_section_candidate_group"]
        unique = item["is_duplicate_candidate_representative"]
        strategies = ("all", *("within_section",) * bool(unique), *("conservative",) * (cross not in seen))
        seen.add(cross)
        for strategy in strategies:
            stage_counts[strategy] += 1
            samples[(code, term, strategy)][rate] += 1
    require([stage_counts[strategy] for strategy in MODES] == [18406, 17226, 16058], "archive_duplicate_totals")
    require({code: course_counts[code] for code in FOCUS} == COUNTS, "archive_focus_totals")
    return samples, rate_counts, stage_counts, course_counts


def market_metrics(samples, codes):
    buckets = defaultdict(list)
    for (code, term, strategy), histogram in sorted(samples.items()):
        if code in codes:
            count = histogram.total()
            buckets[(code, strategy)].append({"term": term, "count": count,
                                             "mean": fsum(rate * size for rate, size in histogram.items()) / count})
    return {key: MetricEvidence(scale="archive_rate_20_100", buckets=rows,
                                original_count=sum(row["count"] for row in buckets[(key[0], "all")]))
            for key, rows in buckets.items()}


def sensitivity(metrics, settings=None):
    setting = settings or {}
    prior_samples = {code: summarize_metric(value, academic_ordinal(REFERENCE))
                     for (code, mode), value in metrics.items() if mode == "conservative" and code.startswith("ECO")}
    variants = {}
    for (code, mode), evidence in metrics.items():
        if not code.startswith("ECO"):
            continue
        other = [row for key, row in prior_samples.items() if key != code]
        count = fsum(row["weighted_count"] for row in other)
        prior = fsum(row["mean"] * row["weighted_count"] for row in other) / count if count else None
        configs = ([(mode, 4, 10)] if mode != "conservative" else
                   [(f"half_{half}", half, 10) for half in (None, 2, 4, 8)]
                   + [(f"prior_{strength}", 4, strength) for strength in (0, 5, 10, 20)]
                   + [(mode, 4, 10)])
        for config, half, strength in configs:
            variants.setdefault(config, {})[code] = score_evidence({"rating": evidence}, REFERENCE, setting or None,
                                                                   priors={"rating": prior}, strength=strength,
                                                                   half_life=half)
    rankings = {name: sorted(scores, key=lambda code: (-scores[code]["rank_score"], code))
                for name, scores in variants.items()}
    return variants, rankings


def private_rows(metrics, samples, checksum):
    rows = []
    for (code, mode), evidence in sorted(metrics.items()):
        if mode != "conservative" or not code.startswith("ECO"):
            continue
        for bucket in evidence.buckets:
            if bucket.count < 5:
                continue
            rows.append({"code": code, "term": bucket.term, "mean": bucket.mean, "sample_count": bucket.count,
                         "original_count": samples[(code, bucket.term, "all")].total(),
                         "key": digest([checksum, "i-numeric-v1", code, bucket.term, "conservative"])})
    return rows


def ingest(rows, checksum):
    require(re.fullmatch(r"[a-f0-9]{64}", checksum), "archive_checksum_invalid")
    payload = json.dumps(rows, sort_keys=True).encode().hex()
    statement = f"""
with vetted_source as (
 select id from private.data_sources where checksum='{checksum}'
   and source_type='student_review' and permission_scope @> '{{"local_aggregate_audit":true}}'
   and permission_scope @> '{{"raw_storage":false,"redistribution":false}}'
), incoming as (
 select * from pg_catalog.jsonb_to_recordset(convert_from(decode('{payload}','hex'),'UTF8')::jsonb)
   as x(code text, term text, mean numeric, sample_count integer, original_count integer, key text)
), resolved as (
 select i.*, c.id course_id, s.id source_id from incoming i
 join public.courses c on c.course_code=i.code and c.catalog_namespace='YONSEI' and c.validation_status='verified'
 join public.universities u on u.id=c.university_id and u.code='YONSEI'
 cross join vetted_source s
), inserted as (
 insert into private.review_score_observations (source_id,origin,source_revision,observation_key,course_id,scope,
   verified,review_term,metric,scale,mean,sample_count,original_count,deduplication)
 select source_id,'archive_i','i-numeric-v1',key,course_id,'course',false,term,'rating','archive_rate_20_100',
   mean,sample_count,original_count,'conservative' from resolved
 where (select count(*) from resolved)=(select count(*) from incoming)
 and not exists (
   select 1 from resolved r join private.review_score_observations old
     on old.source_id=r.source_id and old.observation_key=r.key
   where (old.course_id,old.review_term,old.mean,old.sample_count,old.original_count) is distinct from
         (r.course_id,r.term,r.mean,r.sample_count,r.original_count))
 on conflict (source_id,observation_key) do nothing returning id
)
select (select count(*) from inserted) inserted, (select count(*) from resolved) resolved,
  (select count(*) from incoming) expected,
  (select count(*) from resolved r join private.review_score_observations old
    on old.source_id=r.source_id and old.observation_key=r.key
   where (old.course_id,old.review_term,old.mean,old.sample_count,old.original_count) is not distinct from
         (r.course_id,r.term,r.mean,r.sample_count,r.original_count)) existing;
"""
    (result,) = sql(statement, write=True)
    require(result["resolved"] == result["expected"] == len(rows) == result["inserted"] + result["existing"],
            "archive_private_course_unresolved")
    return result


def screen_scores(root, path, store):
    template = json.loads(path.read_text(encoding="utf-8"))
    result = {}
    for item in template:
        code, screen, teacher = (item[field] for field in ("code", "screen", "instructor"))
        require(re.fullmatch(r"D0[678]", screen) and code in FOCUS, "invalid_screen_scope")
        image = next((root / "D").glob(f"{screen}*1.png"))
        require(file_hash(image) == item["sha256"], "archive_screen_hash_changed")
        courses = read_catalogue(store, "courses", CatalogueQuery(q=code, limit=10))["items"]
        course = next((row for row in courses if row["course_code"] == code), None)
        require(course and course["name_ko"].replace(" ", "") == item["course_name"].replace(" ", ""),
                "archive_course_title_unmatched")
        details = read_catalogue(store, "sections", CatalogueQuery(history=True, limit=200), code=code)["items"]
        strong = [section_details(row) for row in details if row["eligible_for_selection"]]
        official = [row for row in strong if len(row["instructor_names"]) == 1
                    and instructor_key(row["instructor_names"][0]) == instructor_key(teacher)]
        rating = MetricEvidence(scale="stars_1_5", raw=[item["rating"]], aggregate=rating_score(item["rating"]),
                                count=item["ratings_count"])
        observations = {"rating": rating, **{name: MetricEvidence(scale="three_percent", raw=value,
                                                                  aggregate=distribution(value))
                                             for name, value in item["distributions"].items()}}
        result[code] = {"official_title": True, "official_course_instructor_match": bool(official),
                        "adopted_terms": sorted({row["term"] for row in official}),
                        "approved_section_matches": 0, "observed_on": None, "service_allowed": False,
                        "normalized_scores": {name: score_evidence(observations, REFERENCE, values, scope="instructor")
                                              for name, values in PRESETS.items()}}
    return result


def verify(screen_input, *, apply=False):
    start = perf_counter()
    root = source_root(None, ROOT / ".env")
    (baseline,) = sql(BASELINE)
    archive = root / "I"
    for name in ("reviews.jsonl", "course_coverage.json", "training_labels.jsonl", "sentences.jsonl"):
        require(file_hash(archive / name) == baseline["files"][name]["sha256"], "archive_manifest_changed")
    samples, rates, strategies, counts = numeric_archive(archive / "reviews.jsonl")
    checked_at = perf_counter()
    with patch.dict("os.environ", app_environment()):
        store = StudentStore()
        vocab = read_catalogue(store, "courses", CatalogueQuery(limit=200))["items"]
        retained = {row["course_code"] for row in vocab}
        d = screen_scores(root, screen_input, store)
    official_codes = official_course_codes(root) | retained
    metrics = market_metrics(samples, official_codes)
    variants, rankings = sensitivity(metrics)
    safe_rows = private_rows({key: value for key, value in metrics.items() if key[0] in retained}, samples,
                             baseline["source_checksum"])
    applied = ingest(safe_rows, baseline["source_checksum"]) if apply else None
    require(baseline["review_rows"] == baseline["approval_function_rows"] == 0, "unexpected_visible_review_rows")
    require((baseline["sections"], baseline["cancelled_sections"], baseline["syllabi"]) == (590, 15, 10)
            and baseline["matches"]["CANCELLED_SECTION_CANDIDATE"] == 12, "archive_scope_changed")
    return {"catalogue_courses": len(vocab), "catalogue_sections": baseline["sections"],
            "archive_courses": len(counts), "eco_codes": sum(c.startswith("ECO") for c in counts),
            "i_official_eco_scored": len(rankings["conservative"]), "i_score_scopes": {"instructor": 0, "section": 0},
            "i_official_eco_reviews": sum(size for code, size in counts.items()
                                          if code.startswith("ECO") and code in official_codes),
            "D": d, "I": variants, "rankings": rankings, "rates": rates, "strategies": strategies, "focus": COUNTS,
            "private_rows_expected": len(safe_rows), "private_courses_expected": len({row["code"] for row in safe_rows}),
            "private_rows_before": baseline["private_score_rows"], "applied": applied, "public_approved_rows": 0,
            "read_archive_ms": round((checked_at - start) * 1000, 2),
            "total_ms": round((perf_counter() - start) * 1000, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--d-observations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--apply-private-i", action="store_true")
    args = parser.parse_args()
    try:
        require(args.d_observations.resolve().is_relative_to(PRIVATE.resolve())
                and args.output.resolve().is_relative_to(PRIVATE.resolve()), "expected_private_audit_paths")
        report = verify(args.d_observations, apply=args.apply_private_i)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        keys = ("catalogue_courses", "catalogue_sections", "archive_courses", "eco_codes", "i_official_eco_scored",
                "i_official_eco_reviews", "i_score_scopes",
                "rates", "strategies", "focus", "private_rows_expected", "private_courses_expected",
                "private_rows_before", "applied", "public_approved_rows", "read_archive_ms", "total_ms")
        print(json.dumps({key: report[key] for key in keys} | {
            "d_reviewed": len(report["D"]), "d_instructor_matches": sum(
                row["official_course_instructor_match"] for row in report["D"].values())}))
    except (KeyError, StopIteration, ValueError, OSError, RuntimeError) as exc:
        raise SystemExit(f"Protected recommendation verification failed ({type(exc).__name__}).") from None


if __name__ == "__main__":
    main()
