"""Load the registered C01 catalogue and C02–C11 syllabi into local development review."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import NAMESPACE_URL, uuid5

from scripts.import_catalog import read_catalog, render_statements
from scripts.inspect_yonsei_archive import ECONOMICS_LABELS, index
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli, status
from scripts.parse_syllabus import SENSITIVE, parse_pdf
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source

SQL = Path(__file__).with_suffix(".sql")
SYLLABUS_IDS = tuple(f"C{number:02}" for number in range(2, 12))


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def archive_source(code, checksum):
    return {"id": str(uuid5(NAMESPACE_URL, f"yonsei-ai-planner/source-data/{code}/{checksum}")),
            "ref": f"source_data:{code}", "checksum": checksum}


def syllabus_document(parsed):
    assessment = parsed["assessment"]
    review_status = "conflict" if parsed["flags"] else "pending"
    return {
        "modified_at": parsed["modified"]["value"].replace(" ", "T") + "+09:00" if parsed["modified"] else None,
        "summary": parsed["overview"], "objectives": parsed["objectives"],
        "prerequisite_notes": parsed["prerequisites"], "assignment_details": parsed["assignments"],
        "assessment": assessment, "assessment_status": review_status, "exams": parsed["exams"],
        "teamwork_presence": parsed["teamwork_presence"], "weekly_plan": parsed["weekly_plan"],
        "conflict_flags": parsed["flags"],
    }


def archive_batch(root, dictionary=None):
    catalog = read_catalog(unique_source(root, "C01"), dictionary)
    sections = catalog["sections"]
    if not sections or any(row["issue"] != "catalog_name_mismatch" for row in catalog["issues"]):
        raise ValueError("C01 is empty or has unresolved section parsing issues")
    index(sections)
    courses = {}
    for row in sections:
        item = row["normalized"]
        if item["term"] != "2026-2" or item["department"] not in ECONOMICS_LABELS:
            raise ValueError("Unexpected C01 scope")
        course = (item["name"], item["credits"])
        if courses.setdefault(item["course_code"], course) != course:
            raise ValueError("Conflicting C01 course names or credits")
        row["raw"] = {key: value for key, value in row["raw"].items() if not SENSITIVE.search(value)}
        if SENSITIVE.search(json_text(item)):
            raise ValueError("Review required for a normalized catalogue field")
    c01 = archive_source("C01", sections[0]["source_sha256"])
    syllabi = []
    for code in SYLLABUS_IDS:
        parsed = parse_pdf(unique_source(root, code), catalog)
        if len(parsed["section_candidates"]) != 1 or "no_text_layer" in parsed["flags"]:
            raise ValueError(f"{code} requires a unique section match and readable text")
        doc = syllabus_document(parsed)
        if SENSITIVE.search(json_text(doc)):
            raise ValueError(f"{code} requires review of a normalized syllabus field")
        syllabi.append({**archive_source(code, parsed["source_sha256"]), "section_key": parsed["section_candidates"][0],
                        "text_hash": hashlib.sha256(json_text(doc).encode()).hexdigest(), "document": doc})
    return catalog, c01, syllabi


def batch_sql(catalog, c01, syllabi):
    # Hex encoding preserves the exact normalized JSON without interpolating user text into SQL literals.
    bundle = json_text({"catalog": c01, "syllabi": syllabi, "sections": len(catalog["sections"])}).encode().hex()
    return SQL.read_text(encoding="utf-8").replace("__ARCHIVE_BUNDLE__", bundle).replace(
        "__ARCHIVE_OBSERVATIONS__", render_statements(catalog),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write only to the dedicated local development DB")
    parser.add_argument("--dictionary", type=Path, help="Existing Phase 04 normalized course dictionary")
    args = parser.parse_args()
    dictionary = json.loads(args.dictionary.read_text(encoding="utf-8")) if args.dictionary else None
    catalog, c01, syllabi = archive_batch(source_root(None, ROOT / ".env"), dictionary)
    sections = [row["normalized"] for row in catalog["sections"]]
    report = {"courses": len({row["course_code"] for row in sections}), "sections": len(sections),
              "section_status": dict(Counter(row["status"] for row in sections)), "syllabi": len(syllabi),
              "syllabus_flags": dict(Counter(flag for row in syllabi for flag in row["document"]["conflict_flags"])),
              "catalog_issues": dict(Counter(row["issue"] for row in catalog["issues"]))}
    if args.apply:
        status(DEV_DIR, DEV_ID)
        statement = batch_sql(catalog, c01, syllabi).encode()
        with NamedTemporaryFile(dir=DEV_DIR, prefix="archive-c01-", suffix=".sql", delete=False) as handle:
            path = Path(handle.name)
            handle.write(statement)
        try:
            cli(DEV_DIR, DEV_ID, "db", "query", "--file", str(path))
        finally:
            path.unlink()
        report["mode"] = "development_applied"
    else:
        report["mode"] = "preview"
    print(json_text(report))


if __name__ == "__main__":
    main()
