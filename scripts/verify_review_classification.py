"""Compare source hashes against the prior private audit without opening training text."""

import json

from scripts.import_ybigta_archive import file_hash
from scripts.local_supabase import ROOT
from scripts.phase00_inventory import source_root
from scripts.verify_review_recommendations import BASELINE, sql


def verify():
    root = source_root(None, ROOT / ".env") / "I"
    (baseline,) = sql(BASELINE)
    files = ("README.md", "audit_summary.json", "reprocess.py", "reviews.jsonl", "sentences.jsonl",
             "training_labels.jsonl", "course_coverage.json")
    matched = {name: file_hash(root / name) == baseline["files"][name]["sha256"] for name in files}
    if not all(matched.values()):
        raise ValueError("archive_manifest_changed")
    if (baseline["approval_function_rows"], baseline["private_score_rows"], baseline["review_rows"]) != (0, 150, 0):
        raise ValueError("development_baseline_changed")
    return {"verified_hashes": len(matched), "approved_service_rows": baseline["approval_function_rows"],
            "existing_private_numeric_rows": baseline["private_score_rows"],
            "archive_review_rows": baseline["review_rows"], "official_sections": baseline["sections"],
            "cancelled_sections": baseline["cancelled_sections"], "syllabi": baseline["syllabi"],
            "audit_counts": baseline["counts"], "audit_groups": baseline["groups"],
            "legacy_label_counts": baseline["label_counts"], "real_training_rows": 0}


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), ensure_ascii=True))
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"Review baseline verification failed ({type(exc).__name__}).") from None
