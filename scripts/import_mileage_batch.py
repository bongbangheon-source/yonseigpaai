"""Validate a resumable mileage batch against the dedicated local catalogue, then optionally load it."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from collectors.yonsei.mileage_batch import (
    PRIVATE,
    checkpoint_path,
    load_checkpoint,
    save_checkpoint,
)
from scripts.import_yonsei_live import apply_snapshots, mileage_snapshot
from scripts.local_supabase import DEV_DIR, DEV_ID, status
from scripts.verify_review_recommendations import sql

TARGETS = """
select s.term || '|' || s.campus || '|' || s.section_key as target_key, s.term, s.campus, s.status,
  s.item->>'name_ko' as course_name, s.item->>'instructors' as instructors,
  exists(select from private.yonsei_section_mileage m where m.section_id=s.id) as stored,
  exists(select from private.portal_collection_snapshots p
    where p.resource_key='official:yonsei:uic-first:' || s.term || '|' || s.campus || '|' || s.section_key)
      as has_separate_uic_observation
from private.yonsei_integrated_sections s
order by target_key;
"""


def validate_batch(entries, targets):
    records = []
    excluded = Counter()
    for key, attempt in sorted(entries.items()):
        if attempt["status"] != "collected":
            continue
        if key not in targets or targets[key]["status"] != "open":
            excluded["unmatched_or_closed"] += 1
            continue
        path = (PRIVATE / attempt["capture"]["file"]).resolve(strict=True)
        if not path.is_relative_to(PRIVATE) or path.name != "mileage.json":
            raise ValueError("invalid_mileage_capture_path")
        capture = json.loads(path.read_text(encoding="utf-8"))
        record = mileage_snapshot(capture)
        if record["resource_key"] != "live:yonsei:mileage:" + key:
            raise ValueError("mileage_target_capture_mismatch")
        records.append(record)
    return records, dict(excluded)


def inventory_from(targets, attempts):
    result = {}
    counts = defaultdict(Counter)
    for key, target in targets.items():
        attempt = attempts.get(key, {})
        stored = target["stored"]
        collected = attempt.get("status") == "collected" or stored
        state = ("cancelled" if target["status"] == "cancelled" else "collected" if collected
                 else attempt.get("status", "unverified"))
        offered_terms = attempt.get("offered_terms")
        eligible = True if collected else None
        queryable = (True if collected else target["term"] in offered_terms if offered_terms is not None
                     and attempt.get("reason") != "unverified_read_request" else None)
        if state == "cancelled":
            eligible, queryable = False, False
        result[key] = {**target, "state": state, "mileage_applicable": eligible, "term_queryable": queryable,
                       "attempted_at": attempt.get("attempted_at"), "reason": attempt.get("reason"),
                       "offered_terms": offered_terms}
        counts[target["term"]][state] += 1
    return result, {term: dict(states) for term, states in counts.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    status(DEV_DIR, DEV_ID)
    targets = {row["target_key"]: row for row in sql(TARGETS)}
    entries = load_checkpoint(checkpoint_path(args.checkpoint))
    started = perf_counter()
    records, excluded = validate_batch(entries, targets)
    inventory, counts = inventory_from(targets, entries)
    report = {"targets": len(inventory), "existing": sum(row["stored"] for row in targets.values()),
              "valid_records": len(records), "excluded": excluded, "by_term": counts,
              "validation_seconds": round(perf_counter() - started, 3)}
    if args.apply:
        started = perf_counter()
        report["inserted"] = apply_snapshots(records) if records else 0
        report["import_seconds"] = round(perf_counter() - started, 3)
    if args.inventory:
        save_checkpoint(checkpoint_path(args.inventory), inventory)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
