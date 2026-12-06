"""Import verified economics UIC First rows from the public 2026-2 workbook."""

import argparse
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from openpyxl import load_workbook

from collectors.yonsei.room_capacity import room_key
from scripts.import_ybigta_archive import file_hash
from scripts.import_yonsei_live import apply_snapshots
from scripts.verify_review_recommendations import sql

TERM = "2026-2"
PUBLISHED = "2026-08-06"
WORKBOOK_SHA256 = "940e479527c0781935ac10b51b2c3c22f893aaa63e57ac78e20e04d1e0f9a523"
URL = "https://devcms.yonsei.ac.kr/economics/community/under_notice.do?articleNo=476149&mode=view"
EXPECTED = ("학정번호", "분반", "교과목명", "기본정원", None, "MAX\nMileage", "담당교수", "강의시간")


def notice_rows(path):
    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if len(workbook.worksheets) != 1:
            raise ValueError("unexpected_notice_sheet_count")
        sheet = workbook.active
        cells = sheet.iter_rows(max_col=8)
        if tuple(cell.value for cell in next(cells)) != EXPECTED:
            raise ValueError("unexpected_notice_headers")
        if tuple(cell.value for cell in next(cells))[3:5] != ("정원", "현인원"):
            raise ValueError("unexpected_notice_subheaders")
        for index, row in enumerate(cells, start=3):
            if index > 300 or any(cell.data_type == "f" for cell in row):
                raise ValueError("unexpected_notice_row")
            code, division, title, quota, registered, max_mileage, instructor, _ = (cell.value for cell in row)
            if code is None:
                continue
            if (not isinstance(code, str) or not re.fullmatch(r"ECO\d{4}", code) or
                    not re.fullmatch(r"\d{2}", str(division)) or not isinstance(quota, int) or
                    not 0 <= quota <= 1000 or not str(registered).isdigit() or not isinstance(max_mileage, int)):
                raise ValueError("invalid_notice_row")
            yield index, code, division, title, quota, int(registered), max_mileage, instructor
    finally:
        workbook.close()


def import_notice(path, *, apply=False):
    fingerprint = file_hash(path)
    if fingerprint != WORKBOOK_SHA256:
        raise ValueError("unverified_official_workbook_hash")
    rows = list(notice_rows(path))
    if len({(row[1], row[2]) for row in rows}) != len(rows):
        raise ValueError("duplicate_notice_section")
    identities = defaultdict(list)
    for row in sql("""select c.course_code,s.campus,s.section_code,s.lab_code,s.section_key,
        s.item->>'name' as name,s.item->>'instructors' as instructors
      from private.yonsei_integrated_sections s join public.courses c on c.id=s.course_id
      where s.term='2026-2' and s.status='open' and s.is_current"""):
        identities[row["course_code"], row["section_code"]].append(row)
    captured = datetime.now(UTC).isoformat()
    values, unmatched = [], []
    for index, code, division, title, quota, registered, cap, teacher in rows:
        candidates = identities[code, division]
        matches = [row for row in candidates if room_key(row["name"]) == room_key(str(title).strip("* "))
                   and teacher and room_key(row["instructors"] or "") == room_key(str(teacher))]
        if len(matches) != 1:
            unmatched.append(f"{code}-{division}")
            continue
        match = matches[0]
        key = f"{TERM}|{match['campus']}|{match['section_key']}"
        payload = {"source": "yonsei_official_uic_first_quota", "source_url": URL, "source_sha256": fingerprint,
                   "observed_at": captured, "published_on": PUBLISHED, "locator": f"R{index}D:E",
                   "scope": {"term": TERM, "campus": match["campus"], "section": match["section_key"]},
                   "normalized": {"total_quota": quota, "registered": registered, "per_course_cap": cap}}
        stable = {k: v for k, v in payload.items() if k != "observed_at"}
        digest = sha256(json.dumps(stable, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        values.append({"resource_key": "official:yonsei:uic-first:" + key, "content_sha256": digest, "payload": payload})
    return {"source_sha256": fingerprint, "observed_at": captured, "rows": len(rows), "matched": len(values),
            "unmatched": unmatched, "stored": apply_snapshots(values) if apply and values else 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(import_notice(args.workbook, apply=args.apply), ensure_ascii=True))
