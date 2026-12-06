"""Stage reviewed live Yonsei catalogue data in the dedicated development DB."""

import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from collectors.common.collection import render_snapshot_sql
from collectors.yonsei import mileage_capture as mileage
from collectors.yonsei.catalogue_capture import CAMPUS_LABELS, REGULAR_TERMS, SCOPE
from collectors.yonsei.live_pilot import HOST
from scripts.import_catalog import read_catalog
from scripts.inspect_yonsei_archive import compare, index, scope
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli, status
from scripts.parse_syllabus import SENSITIVE
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source


def snapshots(capture):
    selected = capture.get("scope", {})
    campus = selected.get("campus")
    term = selected.get("term")
    if (capture.get("source") != "yonsei_public_catalogue" or campus not in CAMPUS_LABELS
            or term not in REGULAR_TERMS or selected != {**SCOPE, "term": term, "campus": campus}):
        raise ValueError("Unexpected live capture scope")
    checksum = capture["source_sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("Invalid response hash")
    observed = datetime.fromisoformat(capture["observed_at"])
    if observed.utcoffset() is None:
        raise ValueError("Capture time must contain a time zone")
    sections = capture["sections"]
    index(sections)
    result = []
    for row in sections:
        item = row["normalized"]
        key = "|".join(item[field] for field in ("term", "campus"))
        key += "|" + "-".join(item[field] for field in ("course_code", "section_code", "lab_code"))
        data = json.dumps(item, sort_keys=True, ensure_ascii=False)
        if key != row["section_key"] or (item["term"], item["campus"]) != (term, campus):
            raise ValueError("Unexpected captured section identity")
        if item["status"] not in {"open", "cancelled"}:
            raise ValueError("Unexpected captured section status")
        if SENSITIVE.search(data):
            raise ValueError("Captured course text requires review")
        result.append({
            "resource_key": f"live:yonsei:{key}",
            "content_sha256": hashlib.sha256(data.encode()).hexdigest(),
            "payload": {
                "source": capture["source"], "source_sha256": checksum, "observed_at": observed.isoformat(),
                "scope": selected, "source_row": row["row"], "normalized": item,
            },
        })
    return result


def mileage_snapshot(capture):
    selected = capture.get("scope")
    if (capture.keys() != {"source", "source_url", "source_sha256", "observed_at", "scope", "normalized"}
            or capture["source"] != mileage.SOURCE or not mileage.valid_scope(selected)
            or capture["source_url"] != f"https://{HOST}{mileage.SUMMARY_PATH}"
            or not re.fullmatch(r"[a-f0-9]{64}", capture["source_sha256"])
            or datetime.fromisoformat(capture["observed_at"]).utcoffset() is None):
        raise ValueError("Unexpected public mileage capture provenance")
    mileage.validate_summary_values(capture["normalized"])
    content = json.dumps(capture["normalized"], sort_keys=True).encode()
    return {"resource_key": "live:yonsei:mileage:" + "|".join(selected[key] for key in mileage.SAMPLE),
            "content_sha256": hashlib.sha256(content).hexdigest(), "payload": capture}


def apply_snapshots(records):
    status(DEV_DIR, DEV_ID)
    statement = render_snapshot_sql(records).strip().removesuffix(";")
    query = f"with added as ({statement} returning 1) select count(*)::int as inserted from added;"
    with NamedTemporaryFile(dir=DEV_DIR, prefix="live-catalogue-", suffix=".sql", delete=False) as handle:
        path = Path(handle.name)
        handle.write(query.encode("utf-8"))
    try:
        (result,) = json.loads(cli(DEV_DIR, DEV_ID, "db", "query", "--file", str(path)))["rows"]
        return result["inserted"]
    finally:
        path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    path = args.capture.resolve(strict=True)
    if not path.is_relative_to(ROOT / "artifacts/private"):
        parser.error("Select a capture in artifacts/private.")
    capture = json.loads(path.read_text(encoding="utf-8"))
    if capture.get("source") == mileage.SOURCE:
        record = mileage_snapshot(capture)
        report = {"scope": capture["scope"], "summaries": 1}
        if args.apply:
            report["inserted"] = apply_snapshots([record])
        print(json.dumps(report))
        return
    records = snapshots(capture)
    report = {"scope": capture["scope"], "sections": len(records), "baseline_sections": None, "comparison": None}
    if capture["scope"]["term"] == SCOPE["term"]:
        root = source_root(None, ROOT / ".env")
        baseline = scope(read_catalog(unique_source(root, "C01")), term=SCOPE["term"], campus=capture["scope"]["campus"],
                         department="경제학부", course=None, section=None)
        report.update(baseline_sections=len(baseline), comparison=compare(capture["sections"], baseline))
    if args.apply:
        report["inserted"] = apply_snapshots(records) if records else 0
    print(json.dumps(report))


if __name__ == "__main__":
    main()
