"""Audit SOURCE_DATA_DIR/I and optionally persist aggregate evidence in the local development DB."""

import argparse
import csv
import json
import re
import shutil
import stat
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5
from zipfile import BadZipFile, ZipFile

from collectors.everytime.ybigta_archive import (
    COURSE,
    FILES,
    SECTION,
    audit,
    catalogue_group_evidence,
    require,
)
from scripts.audit_everytime_matching import catalogue_offerings, read_catalogue_rows
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source

IMPORTER_VERSION = "ybigta-archive-audit-v2"
PUBLIC_REFERENCE = "https://github.com/YBIGTA/25th-project-EverytimeAnalyzer"
ORIGINALS = {"original/raw.json", "original/processed.json", "original/train_dataset.csv"}
MAX_UNCOMPRESSED = 256 * 1024 * 1024
REVIEWED_REPROCESS = "a428bbc24a5d0b91eb19236694bc87acb897cb69e9c7aa8a2ded47761453b266"


def extract_archive(archive, target):
    copied = set()
    with ZipFile(archive) as source:
        members = source.infolist()
        require(sum(row.file_size for row in members) <= MAX_UNCOMPRESSED, "archive_too_large")
        for member in members:
            path = PurePosixPath(member.filename)
            require(not path.is_absolute() and ".." not in path.parts and "\\" not in member.filename
                    and ":" not in member.filename and not stat.S_ISLNK(member.external_attr >> 16),
                    "unsafe_archive_member")
            if member.is_dir():
                continue
            parts = path.parts
            name = "/".join(parts)
            allowed = set(FILES) | ORIGINALS
            if name not in allowed and len(parts) > 1:
                name = "/".join(parts[1:])
            if name not in allowed:
                continue
            require(name not in copied, "duplicate_archive_member")
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as stream, destination.open("xb") as output:
                shutil.copyfileobj(stream, output)
            copied.add(name)
    require(set(FILES) <= copied, "archive_missing_required_files")


@contextmanager
def corpus_directory(root):
    directory = root / "I"
    if all((directory / name).is_file() for name in FILES):
        yield directory
        return
    archives = sorted(directory.glob("*.zip")) if directory.is_dir() else []
    if (root / "I.zip").is_file():
        archives.append(root / "I.zip")
    require(len(archives) == 1, "archive_files_missing_or_ambiguous")
    private = ROOT / "artifacts/private"
    private.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=private, prefix="ybigta-archive-") as temporary:
        target = Path(temporary)
        extract_archive(archives[0], target)
        yield target


def official_course_codes(root):
    with unique_source(root, "A01").open(encoding="utf-8-sig", newline="") as source:
        return {code for row in csv.DictReader(source) if COURSE.fullmatch(code := row["학정번호"].strip())}


def file_hash(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def reproduce(directory, report):
    if not all(report["originals"].values()):
        return {"status": "original_inputs_unavailable"}
    if report["files"]["reprocess.py"]["sha256"] != REVIEWED_REPROCESS:
        return {"status": "reprocess_version_unreviewed"}
    original = directory / "original"
    input_hashes = {Path(name).name: file_hash(directory / name) for name in sorted(ORIGINALS)}
    private = ROOT / "artifacts/private"
    private.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=private, prefix="ybigta-replay-") as temporary:
        result = subprocess.run(
            [sys.executable, "-IB", str(directory / "reprocess.py"), "--input-dir", str(original),
             "--output-dir", temporary],
            cwd=temporary, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=180,
        )
        if result.returncode:
            return {"status": "reprocess_failed", "exit_code": result.returncode, "input_sha256": input_hashes}
        outputs = ("reviews.jsonl", "sentences.jsonl", "training_labels.jsonl", "course_coverage.json")
        differences = [name for name in outputs if not (Path(temporary) / name).is_file()
                       or file_hash(Path(temporary) / name) != report["files"][name]["sha256"]]
    return {"status": "different" if differences else "byte_identical", "differences": differences,
            "input_sha256": input_hashes}


def metadata(report):
    mapping = report["mapping"]
    return {
        "storage_scope": "private_aggregate_audit", "dataset_version": report["version"],
        "counts": report["counts"], "groups": report["groups"], "files": report["files"],
        "by_term": report["by_term"], "rates": report["rates"], "coverage": report["coverage"],
        "labels": report["labels"], "catalogue_mapping": {
            **{key: mapping[key] for key in ("counts", "by_course", "reasons", "portal_divisions", "portal_terms")},
            "cancelled_section_candidates": [
                {key: group[key] for key in ("term", "course_code", "section", "lab", "candidate_campuses",
                                            "portal_status", "status", "review_count")}
                for group in mapping["groups"] if group.get("status") == "CANCELLED_SECTION_CANDIDATE"
            ],
        },
        "summary_difference_count": len(report["summary_differences"]),
        "coverage_difference_count": len(report["coverage_differences"]),
    }


def render_metadata_sql(report):
    payload = metadata(report)
    dataset_checksum = report["checksum"]
    require(re.fullmatch(r"[a-f0-9]{64}", dataset_checksum), "invalid_dataset_checksum")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    batch_checksum = sha256(serialized).hexdigest()
    source_id = uuid5(NAMESPACE_URL, f"{PUBLIC_REFERENCE}#archive-{dataset_checksum}")
    # Serialize only the aggregate projection. No review identifiers, strings or spans reach SQL.
    encoded = serialized.hex()
    return f"""
with incoming as (
  select '{source_id}'::uuid as source_id, '{dataset_checksum}'::text as dataset_checksum,
         '{batch_checksum}'::text as batch_checksum,
         convert_from(decode('{encoded}', 'hex'), 'UTF8')::jsonb as stats
), new_source as (
  insert into private.data_sources
    (id, source_type, title, uri_or_local_ref, checksum, version, permission_scope, evidence_status)
  select source_id, 'student_review', 'YBIGTA archive aggregate evidence', '{PUBLIC_REFERENCE}',
         dataset_checksum, stats->>'dataset_version',
         '{{"local_aggregate_audit":true,"raw_storage":false,"training":false,"redistribution":false}}', 'pending'
  from incoming on conflict (id) do nothing returning id
), resolved as (
  select id from new_source
  union all
  select s.id from private.data_sources s join incoming i on s.id=i.source_id
  where s.checksum=i.dataset_checksum and s.source_type='student_review'
    and s.uri_or_local_ref='{PUBLIC_REFERENCE}'
    and s.permission_scope = '{{"local_aggregate_audit":true,"raw_storage":false,"training":false,"redistribution":false}}'
), new_batch as (
  insert into private.import_batches (source_id, importer_version, row_counts, checksum, report_ref, status)
  select r.id, '{IMPORTER_VERSION}', i.stats, i.batch_checksum, 'docs/REMEDIATION_03_DATA_FIX_REPORT.md', 'succeeded'
  from resolved r join incoming i on i.source_id=r.id
  on conflict (source_id, checksum, importer_version) do nothing returning id
)
select (select count(*) from new_source) as sources_inserted,
       (select count(*) from new_batch) as batches_inserted,
       exists (select 1 from new_batch) or exists (
         select 1 from private.import_batches b
         join resolved r on r.id=b.source_id join incoming i on i.source_id=r.id
         where b.checksum=i.batch_checksum and b.importer_version='{IMPORTER_VERSION}'
           and b.row_counts=i.stats and b.status='succeeded'
       ) as verified
"""


def apply_metadata(report):
    statement = render_metadata_sql(report)
    with NamedTemporaryFile(dir=DEV_DIR, prefix="archive-audit-", suffix=".sql", delete=False) as temp:
        path = Path(temp.name)
        temp.write(statement.encode())
    try:
        (result,) = json.loads(cli(DEV_DIR, DEV_ID, "db", "query", "--file", str(path)))["rows"]
        require(result["verified"], "archive_metadata_conflict")
        return result
    finally:
        path.unlink()


def reclassify_audit(report, offerings, official_courses):
    group_sizes, counts, by_course = {}, Counter(), Counter()
    for group in report["mapping"]["groups"]:
        key = tuple(group[field] for field in ("term", "course_code", "section", "lab"))
        term, *code = key
        size = group["review_count"]
        require(re.fullmatch(r"[0-9]{4}-(?:[12]|summer|winter)", term)
                and SECTION.fullmatch("-".join(code)) and key not in group_sizes
                and type(size) is int and size > 0, "invalid_cached_review_group")
        group_sizes[key] = size
        counts[group["status"]] += size
        by_course[key[1]] += size
    expected_courses = {row["course_code"]: row["review_count"] for row in report["coverage"]}
    require(counts == report["mapping"]["counts"] and by_course == expected_courses
            and sum(group_sizes.values()) == report["counts"]["reviews"], "cached_review_count_mismatch")
    return {**report, "mapping": catalogue_group_evidence(group_sizes, offerings, official_courses)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-metadata", action="store_true", help="Store aggregate evidence only.")
    parser.add_argument("--reuse-audit", type=Path, help="Reclassify section matches from a prior private audit.")
    args = parser.parse_args()
    try:
        root = source_root(None, ROOT / ".env")
        offerings = catalogue_offerings(read_catalogue_rows())
        official_courses = official_course_codes(root)
        if args.reuse_audit:
            path = args.reuse_audit.resolve(strict=True)
            require(path.is_relative_to(ROOT / "artifacts/private"), "invalid_cached_audit_path")
            report = reclassify_audit(json.loads(path.read_bytes()), offerings, official_courses)
        else:
            with corpus_directory(root) as directory:
                report = audit(directory, offerings, official_courses)
                report["reproduction"] = reproduce(directory, report)
        if args.apply_metadata:
            report["metadata_db"] = apply_metadata(report)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    except (BadZipFile, KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.TimeoutExpired) as error:
        reason = str(error) if type(error) is ValueError and re.fullmatch(
            r"[a-z0-9_:.-]{1,100}", str(error)
        ) else type(error).__name__
        parser.exit(2, f"Archive audit failed ({reason}).\n")


if __name__ == "__main__":
    main()
