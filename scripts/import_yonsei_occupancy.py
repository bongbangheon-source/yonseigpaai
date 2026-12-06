"""Import the historical, published post-UIC First occupancy report into the local snapshot store."""

import argparse
import json
import re
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from openpyxl import load_workbook

from scripts.verify_review_recommendations import sql

URL = (
    "https://economics.yonsei.ac.kr/economics/community/under_notice.do?"
    "articleNo=476149&attachNo=215960&mode=download"
)
SOURCE_SHA256 = "940e479527c0781935ac10b51b2c3c22f893aaa63e57ac78e20e04d1e0f9a523"
TERM = "2026-2"
PUBLISHED = "2026-08-06"
SOURCE = "yonsei_econ_post_uic_first_476149"


def read_report(path):
    if sha256(path.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("unexpected_occupancy_source_version")
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if len(workbook.sheetnames) != 1:
            raise ValueError("unexpected_occupancy_sheet_count")
        rows = iter(workbook.active.values)
        header, labels = next(rows), next(rows)
        if tuple(header[:6]) != ("학정번호", "분반", "교과목명", "기본정원", None, "MAX\nMileage") or (
            tuple(labels[3:5]) != ("정원", "현인원")
        ):
            raise ValueError("unexpected_occupancy_columns")
        seen = set()
        for number, row in enumerate(rows, 3):
            code, division, _, quota, current, max_mileage = row[:6]
            if code is None and division is None:
                continue
            identifier = (code, str(division).zfill(2))
            if (not re.fullmatch(r"ECO\d{4}", str(code)) or not re.fullmatch(r"\d{2}", identifier[1])
                    or identifier in seen or any(not re.fullmatch(r"[0-9]+", str(value))
                                                 for value in (quota, current, max_mileage))):
                raise ValueError(f"unexpected_occupancy_row:{number}")
            seen.add(identifier)
            yield identifier, {"row": number, "base_quota": int(quota), "posted_headcount": int(current),
                               "posted_max_mileage": int(max_mileage)}
    finally:
        workbook.close()


def report(path, *, apply=False):
    official = sql("""select split_part(section_key,'-',1) as code, section_code, lab_code, campus, status
        from private.yonsei_integrated_sections where term='2026-2' and department='ECON' and is_current""")
    catalog = defaultdict(list)
    for row in official:
        catalog[(row["code"], row["section_code"])].append(row)
    prepared, unresolved = [], []
    for (code, division), sheet in read_report(path):
        matches = catalog[code, division]
        if len(matches) != 1 or matches[0]["lab_code"] != "00" or matches[0]["status"] != "open":
            unresolved.append({"code": code, "section": division, "row": sheet["row"]})
            continue
        campus = matches[0]["campus"]
        section = f"{code}-{division}-00"
        key = f"archive:yonsei:post-uic-first:{TERM}|{campus}|{section}"
        prepared.append({"resource_key": key, "source": SOURCE, "source_url": URL, "published": PUBLISHED,
                         "term": TERM, "campus": campus, "section": section, "original_sha256": SOURCE_SHA256,
                         **sheet})
    before = stored()
    if apply and prepared:
        encoded = json.dumps(prepared, ensure_ascii=False).replace("'", "''")
        sql(f"""with changes as (
          insert into private.portal_collection_snapshots(resource_key,content_sha256,payload)
          select row->>'resource_key',row->>'original_sha256',row from jsonb_array_elements('{encoded}'::jsonb) row
          on conflict do nothing returning 1
        ) select count(*) as inserted from changes""", write=True)
    after = stored() if apply else before
    return {"rows": prepared, "unresolved": unresolved, "before": before, "after": after,
            "inserted": after - before, "source_sha256": SOURCE_SHA256}


def stored():
    return sql("select count(*) as count from private.portal_collection_snapshots "
               "where resource_key like 'archive:yonsei:post-uic-first:2026-2|%'")[0]["count"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    data = report(args.workbook, apply=args.apply)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"matched={len(data['rows'])} unresolved={len(data['unresolved'])} "
          f"inserted={data['inserted']} stored={data['after']}")


if __name__ == "__main__":
    main()
