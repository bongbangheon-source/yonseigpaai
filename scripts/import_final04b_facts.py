"""Build normalized academic facts from protected paths and public attachments."""

import argparse
import json
import re
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import file_digest
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pymupdf
from openpyxl import load_workbook

from scripts.build_liberal_catalog import build, title_key
from scripts.local_supabase import DEV_DIR, DEV_ID, status
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source

CODE = re.compile(r"[A-Z]{3}[0-9]{4}")
AREAS = ("문학과예술", "인간과역사", "언어와표현", "가치와윤리", "국가와사회", "지역과세계", "논리와수리",
         "자연과우주", "생명과환경", "정보와기술", "체육과건강")
EDITIONS = {2023: ("A04", 398, 399), 2024: ("A05", 403, 404), 2025: ("A06", 412, 413), 2026: ("A07", 196, 197)}
CAMPUS = {"신촌": "sinchon", "국제": "international"}
BASIC = {"기독교와세계문화": "기독교의이해", "기독교와현대사회": "기독교의이해", "성서와기독교": "기독교의이해",
         "글쓰기": "글쓰기", "글쓰기(심화)": "글쓰기", "사회참여": "사회참여", "yonseirc101": "RC101"}


def checksum(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def workbook_facts(path, source):
    with path.open("rb") as handle:
        book = load_workbook(handle, read_only=True, data_only=True, keep_links=False)
        try:
            sheet, = book.worksheets
            rows = sheet.iter_rows(values_only=True)
            header = next((row for row in rows if "학정번호" in row and "분반" in row), None)
            if header is None:
                raise ValueError("exchange_header_unknown")
            columns = {re.sub(r"\s+", "", value): i for i, value in enumerate(header) if isinstance(value, str)}
            for canonical, previous in (("개설학과", "개설전공"), ("과목종별", "종별")):
                if canonical not in columns and previous in columns:
                    columns[canonical] = columns[previous]
            names = ("개설학과", "과목종별", "학정번호", "분반", "실습분반", "교과목명", "학점")
            if not all(name in columns for name in names):
                raise ValueError(f"exchange_columns_unknown:{sorted(columns)}")
            for index, values in enumerate(rows, 6):
                if not any(value is not None for value in values):
                    continue
                campus = str(values[columns["수업캠퍼스구분"]] or "").strip() if "수업캠퍼스구분" in columns else None
                department, category, code, section, lab, title, units = (
                    str(values[columns[name]] or "").strip() for name in names
                )
                if not CODE.fullmatch(code) or not re.fullmatch(r"\d{1,2}", section):
                    continue
                if not re.fullmatch(r"\d{1,2}", lab) or not title or not department:
                    continue
                try:
                    credits = Decimal(units or ("0" if values[columns["학점"]] == 0 else ""))
                except InvalidOperation:
                    continue
                if not credits.is_finite() or not 0 <= credits <= 20:
                    continue
                yield {"term": source["name"][9:15], "campus": CAMPUS.get(campus), "department": department,
                       "category": category, "course_code": code, "section": section.zfill(2), "lab": lab.zfill(2),
                       "name": title, "credits": str(credits), "status": "open", "is_archive": True,
                       "evidence": "verified", "eligible_for_selection": True,
                       "source": {"kind": "yonsei_exchange_publication", "url": source["url"],
                                  "sha256": source["sha256"], "locator": f"{sheet.title} {index}행"}}
        finally:
            book.close()


def liberal_facts(path, source):
    with path.open("rb") as handle:
        book = load_workbook(handle, read_only=True, data_only=True, keep_links=False)
        try:
            sheet, = book.worksheets
            rows = enumerate(sheet.values, 1)
            position, header = next((n, row) for n, row in rows if "학정번호" in row and "분반" in row)
            columns = {"".join(value.split()): i for i, value in enumerate(header) if isinstance(value, str)}
            code_col = columns["학정번호"]
            for index, values in rows:
                code = str(values[code_col] or "").strip()
                if not CODE.fullmatch(code):
                    continue
                raw_group, raw_area = values[code_col - 2:code_col]
                group, area = [re.sub(r"^\d+\.", "", "".join(str(value or "").split())) for value in (raw_group, raw_area)]
                lab_column = columns.get("실습분반", columns.get("실습"))
                lab, division = (str(values[i]).strip() for i in (lab_column, columns["분반"]))
                campus = CAMPUS.get(str(values[columns["캠퍼스"]]).strip())
                title_index = columns.get("과목명", columns.get("교과목명"))
                title = str(values[title_index] or "").strip()
                if campus != source["campus"] or not title or not all(re.fullmatch(r"\d{1,2}", part) for part in (lab, division)):
                    continue
                credits = Decimal(str(values[columns["학점"]]))
                if not credits.is_finite() or not 0 <= credits <= 20:
                    raise ValueError(("invalid_liberal_credits", position, index))
                area = area if group == "대학교양" and area in AREAS else None
                category = (group if group == "대학교양" else
                            "기독교의이해" if "기독교의이해" in str(raw_area) else
                            "글쓰기" if "글쓰기" in str(raw_area) else
                            "사회참여" if "사회참여" in str(raw_area) or re.fullmatch(r"\d+\.SE", str(raw_area)) else
                            "RC101" if "RC101" in str(raw_area) else group)
                yield {"term": source["term"], "campus": campus, "department": "학부대학",
                       "category": category, "area": area, "course_code": code, "section": division.zfill(2),
                       "lab": lab.zfill(2), "name": title, "credits": str(credits), "status": "open",
                       "is_archive": True, "evidence": "verified", "eligible_for_selection": True,
                       "source": {"kind": "yonsei_liberal_publication", "url": source["url"],
                                  "sha256": source["sha256"], "locator": f"{sheet.title} {index}행"}}
        finally:
            book.close()


def chapel_facts(root):
    for source_id, term in (("G01", "2026-2"), ("G02", "2026-1")):
        path = unique_source(root, source_id)
        digest = checksum(path)
        with pymupdf.open(path) as doc:
            for page_no in (67, 68):
                campus = None
                for table in doc[page_no - 1].find_tables().tables:
                    for row in table.extract():
                        if len(row) != 6:
                            continue
                        campus = CAMPUS.get(row[0], campus)
                        match = re.fullmatch(r"(YCA100[5-8])-(\d{2})", row[1] or "")
                        if not match or not campus or not (row[2] or "").startswith("채플("):
                            continue
                        yield {"term": term, "campus": campus, "department": "교목실", "category": "채플",
                               "course_code": match[1], "section": match[2], "lab": "00", "name": row[2],
                               "credits": "0.5", "status": "open", "is_archive": True, "evidence": "verified",
                               "eligible_for_selection": True, "source": {"kind": "yonsei_chapel_guide",
                                   "source_id": source_id, "sha256": digest, "locator": f"PDF {page_no}쪽"}}


def official_equivalences(directory, sources):
    relations = []
    for source in sources:
        if source["term"] != "2026-2" or source["campus"] != "sinchon":
            continue
        notice = source["notice_url"]
        aid = parse_qs(urlsplit(notice).query)["articleNo"][0]
        path = directory / f"liberal-notice-{aid}.html"
        if checksum(path) != source["notice_sha256"]:
            raise ValueError("liberal_notice_digest_mismatch")
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", path.read_text(encoding="utf-8"))).split())
        statement = re.search(r"아래 과목은 학정번호가 상이하나 동일과목이므로 재수강시 참고하시기 바랍니다[.。](.*?)(?:※|$)", text)
        if not statement:
            raise ValueError("official_equivalence_statement_missing")
        pairs = re.findall(r"(YCD\d{4})\s*노벨문학상수상작가들\s*\(U00267\)", statement[1])
        if set(pairs) != {"YCD1102", "YCD1105"}:
            raise ValueError("official_equivalence_pair_changed")
        for original, replacement in (pairs, pairs[::-1]):
            relations.append({"original": original, "replacement": replacement, "from_term": source["term"],
                              "through_term": source["term"], "retake": True, "status": "VERIFIED",
                              "source": notice, "source_sha256": source["notice_sha256"]})
    return relations


def title_areas(path, first, last):
    result = defaultdict(set)
    cross = defaultdict(set)
    previous = None
    with pymupdf.open(path) as doc:
        for page_no in range(first, min(last + 2, len(doc)) + 1):
            for table in doc[page_no - 1].find_tables().tables:
                rows = table.extract()
                if not rows:
                    continue
                if page_no <= last and rows[0] == ["구분", None, "교과목명"]:
                    for _, area, names in rows[1:]:
                        if area in AREAS or area == "" and previous:
                            previous = area or previous
                            for name in (names or "").split(","):
                                if key := title_key(name):
                                    result[key].add((previous, page_no))
                if rows[0][:3] == ["대학교양영역", "학정번호", "학점"]:
                    for area, code, *_ in rows[1:]:
                        if area in AREAS and CODE.fullmatch(code or ""):
                            cross[code].add((area, page_no))
    return result, cross


def recover(root, archive):
    identity_path = unique_source(root, "A06")
    identity = build(identity_path, include_titles=True)
    codes_by_title = defaultdict(set)
    for code, item in identity["courses"].items():
        if item.get("title"):
            codes_by_title[item["title"]].add(code)
    for item in archive:
        codes_by_title[title_key(item["name"])].add(item["course_code"])
    documents = {}
    facts = []
    for year, (source, first, last) in EDITIONS.items():
        path = unique_source(root, source)
        digest = checksum(path)
        titles, cross = title_areas(path, first, last)
        documents[source] = {"sha256": digest, "year": year, "area_titles": len(titles),
                             "explicit_cross_codes": len(cross), "pages": [first, last]}
        for key, evidence in sorted(titles.items()):
            codes = codes_by_title[key]
            areas = {area for area, _ in evidence}
            if len(codes) == len(areas) == 1:
                code, = codes
                area, = areas
                facts.append({"year": year, "code": code, "title": key, "area": area,
                              "category": "대학교양", "source_id": source, "sha256": digest,
                              "page": min(page for _, page in evidence)})
    for source in ("A08", "A09", "A11", "A12", "A13", *(f"C{n:02d}" for n in range(1, 12))):
        path = unique_source(root, source)
        entry = {"sha256": checksum(path)}
        if path.suffix.lower() == ".pdf":
            with pymupdf.open(path) as doc:
                entry["page_count"] = len(doc)
        else:
            book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
            try:
                entry["sheets"] = len(book.worksheets)
            finally:
                book.close()
        documents[source] = entry
    groups = defaultdict(list)
    for row in facts:
        groups[row["year"], row["code"]].append(row)
    return [items[0] for items in groups.values() if len(items) == 1], documents


def run(directory):
    sources = json.loads((directory / "public-acquisition.json").read_bytes())
    observed, counts = defaultdict(list), Counter()
    for source in sources:
        if source["status"] != 200 or not source["name"].startswith("exchange-"):
            continue
        path = directory / (source["name"] + ".xlsx")
        if checksum(path) != source["sha256"]:
            raise ValueError("exchange_source_digest_mismatch")
        for row in workbook_facts(path, source):
            key = tuple(row[field] for field in ("term", "campus", "course_code", "section", "lab"))
            observed[key].append(row)
            counts[source["name"]] += 1
    root = source_root(None, Path(".env"))
    liberal_sources = json.loads((directory / "public-liberal-acquisition.json").read_bytes())
    for source in liberal_sources:
        path = directory / (source["name"] + ".xlsx")
        if checksum(path) != source["sha256"]:
            raise ValueError("liberal_source_digest_mismatch")
        for row in liberal_facts(path, source):
            key = tuple(row[field] for field in ("term", "campus", "course_code", "section", "lab"))
            observed[key].append(row)
            counts[source["name"]] += 1
    for row in chapel_facts(root):
        key = tuple(row[field] for field in ("term", "campus", "course_code", "section", "lab"))
        observed[key].append(row)
        counts[row["source"]["source_id"]] += 1
    relations = official_equivalences(directory, liberal_sources)
    conflicts = []
    archive = []
    for key, alternatives in sorted(observed.items(), key=lambda item: tuple(part or "" for part in item[0])):
        direct = [row for row in alternatives if row["source"]["kind"] != "yonsei_exchange_publication"]
        applicable = direct or alternatives
        if len({(Decimal(row["credits"]), row["category"], title_key(row["name"]), row.get("area"))
                for row in applicable}) > 1:
            conflicts.append(key)
        else:
            archive.append(applicable[0])
    facts, documents = recover(root, archive)
    by_key = {(row["year"], row["code"]): row for row in facts}
    direct_classification = defaultdict(list)
    basic_categories = {"글쓰기", "기독교의이해", "사회참여", "RC101"}
    for row in archive:
        if ((row.get("area") or row["category"] in basic_categories)
                and row["source"]["kind"] == "yonsei_liberal_publication"):
            direct_classification[int(row["term"][:4]), row["course_code"]].append(row)
    for (year, code), rows in direct_classification.items():
        options = {(title_key(row["name"]), row.get("area"), row["category"]) for row in rows}
        categories = {(area, category) for _, area, category in options}
        basic = len(categories) == 1 and rows[0]["category"] in basic_categories
        if len(options) != 1 and not basic:
            by_key.pop((year, code), None)
            continue
        title, area, category = min(options)
        source = rows[0]["source"]
        by_key[year, code] = {"year": year, "code": code, "title": title, "area": area,
                              "category": category, "source_id": "학부대학 개설 공지",
                              "url": source["url"], "sha256": source["sha256"], "locator": source["locator"]}
        if basic:
            names = defaultdict(set)
            for row in rows:
                names[row["term"]].add(title_key(row["name"]))
            by_key[year, code]["terms"] = sorted(names)
            by_key[year, code]["titles_by_term"] = {term: sorted(titles) for term, titles in sorted(names.items())}
    facts = list(by_key.values())
    without_campus = sum(row["campus"] is None for row in archive)
    archive = [row for row in archive if row["campus"] is not None]
    for row in archive:
        if title_key(row["name"]) in BASIC:
            row["category"] = BASIC[title_key(row["name"])]
    totals = {"public_workbook_rows": counts, "unique_sections": len(archive), "campus_unverified": without_campus, "conflicts": len(conflicts),
              "edition_rows": dict(Counter(row["year"] for row in facts if row.get("area"))),
              "official_basic_requirements": Counter(row["category"] for row in facts if row.get("terms")),
              "public_observations_by_term": Counter(row["term"] for row in archive),
              "public_liberal_categories": Counter(row["category"] for row in archive), "local_documents": documents}
    (directory / "data-coverage.json").write_text(json.dumps(totals, ensure_ascii=True, indent=2), encoding="utf-8")
    totals["verified_equivalence_directions"] = len(relations)
    return archive, facts, relations, totals


def load_development(archive, curriculum, relations, *, reconcile_curriculum=False):
    status(DEV_DIR, DEV_ID)
    if reconcile_curriculum and {row["year"] for row in curriculum} != set(EDITIONS):
        raise ValueError("curriculum_reconciliation_requires_all_editions")
    docs = (json.dumps(value, ensure_ascii=False).encode().hex() for value in (archive, curriculum, relations))
    offerings, facts, identities = docs
    retire_missing = f"""
update private.yonsei_curriculum_observations as old
set verified=false
where old.verified
  and old.observation->>'source_id' in ('A04','A05','A06','A07','학부대학 개설 공지')
  and not exists (
    select 1 from jsonb_array_elements(convert_from(decode('{facts}','hex'),'UTF8')::jsonb) item
    where old.academic_year=(item->>'year')::integer and old.course_code=item->>'code'
  );
""" if reconcile_curriculum else ""
    sql = f"""
begin;
{retire_missing}
insert into private.yonsei_exchange_offerings
select e->>'term',e->>'campus',e->>'course_code',e->>'section',e->>'lab',e
from jsonb_array_elements(convert_from(decode('{offerings}','hex'),'UTF8')::jsonb) e
on conflict (term,campus,course_code,division,lab) do update
set observation=excluded.observation where private.yonsei_exchange_offerings.observation is distinct from excluded.observation;
insert into private.yonsei_curriculum_observations (academic_year,course_code,observation)
select (e->>'year')::integer,e->>'code',e
from jsonb_array_elements(convert_from(decode('{facts}','hex'),'UTF8')::jsonb) e
on conflict (academic_year,course_code) do update
set observation=excluded.observation, verified=true
where not private.yonsei_curriculum_observations.verified
   or private.yonsei_curriculum_observations.observation is distinct from excluded.observation;
insert into private.yonsei_course_equivalences
select e->>'original',e->>'replacement',e->>'from_term',e->>'through_term',(e->>'retake')::boolean,
       e->>'status',e->>'source',e->>'source_sha256'
from jsonb_array_elements(convert_from(decode('{identities}','hex'),'UTF8')::jsonb) e
on conflict do nothing;
commit;
select public.yonsei_roadmap_manifest();
"""
    return subprocess.check_output(["docker", "exec", "-i", f"supabase_db_{DEV_ID}", "psql", "-U", "postgres",
                                    "-v", "ON_ERROR_STOP=1", "-XqAt"], input=sql, encoding="utf-8", timeout=45)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--apply-local", action="store_true")
    parser.add_argument("--reconcile-curriculum", action="store_true",
                        help="Retire superseded observations from a complete, reviewed four-edition run.")
    args = parser.parse_args()
    archive, curriculum, relations, totals = run(args.directory)
    for name, rows in (("offering-facts", archive), ("equivalence-facts", relations)):
        (args.directory / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.directory / "curriculum-facts.json").write_text(json.dumps(curriculum, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in totals.items() if key != "local_documents"}, ensure_ascii=True))
    if args.apply_local:
        print(load_development(archive, curriculum, relations, reconcile_curriculum=args.reconcile_curriculum).strip())
