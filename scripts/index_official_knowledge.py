"""Index verified common academic evidence in the dedicated local development database."""

import argparse
import json
import re
from collections import Counter, defaultdict
from hashlib import sha256
from time import perf_counter

from apps.api.a13_adopted import MINOR_CREDIT_NOTICE, ROUTE_TYPES, adopted_audit, bundle
from apps.api.academic_knowledge import MODEL, MODEL_PATH, LocalEmbedding
from apps.api.review_catalog import syllabus_facts
from apps.api.section_eligibility import section_prerequisites
from apps.api.yonsei_timing import exam_observations
from ml.review_training_data import sha_file
from scripts.local_supabase import ROOT
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source
from scripts.verify_review_recommendations import sql

A13_NOTICE = "https://bce.yonsei.ac.kr/economics/community/under_notice.do?articleNo=444578&mode=view"
PORTAL = "https://underwood1.yonsei.ac.kr/com/lgin/SsoCtr/initExtPageWork.do?link=handbList&locale=ko"
REG_URLS = {"G01": "https://yonsei.ac.kr/bbs/sc/58/943624/artclView.do"}
TIE = ("마일리지 점수, 특수교육대상자, 개설학과 지정 전공자, 총 신청 과목 수"
       "(최대 6개, 허용학점 예외 과목 제외), 기간 종료 시점 졸업·수료 신청자, 초수강자, "
       "총이수/졸업이수 학점 비율, 직전학기 이수/수강가능 학점 비율, 난수 순서입니다. "
       "학점 비율은 각각 최대 1.00이며 편입·교환 학생의 총이수학점 산식에 별도 조건이 있습니다.")
ROUTES = {"regular_single": "일반입학 단일전공", "general_transfer": "일반편입",
          "degree_transfer": "학사편입", "minor": "부전공", "economics_primary_double": "이중전공 제1전공",
          "economics_secondary_double": "이중전공 제2전공", "expected_graduate_double": "졸업예정자 복수전공",
          "commerce_undecided": "상경계열 경제학 응용통계", "global_basic_education": "글로벌기초교육학부",
          "advanced_major": "AI 융합 심화전공", "micro_major": "마이크로전공"}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def evidence(key, source, kind, title, locator, fact, source_hash, metadata, *, url=None, status="VERIFIED"):
    if len(fact) > 1000 or re.search(r"ignore.{0,40}instructions|system\s*prompt|이전.{0,20}지시.{0,10}무시", fact, re.IGNORECASE):
        raise ValueError("unsafe_official_excerpt")
    row = {"evidence_key": key, "source_code": source, "source_kind": kind, "source_url": url,
           "title": title, "locator": locator, "fact": fact, "source_sha256": source_hash,
           "text_sha256": digest([title, fact]), "metadata": metadata | {"rights": "local_official_facts"}, "status": status, "model": MODEL}
    return {"id": digest(row), **row}


def rules(path):
    artifact = bundle()
    actual_hash = sha_file(path)
    for pack in artifact["packs"]:
        route, first, last = (pack[k] for k in ("route", "first", "last"))
        result = adopted_audit([], cohort=first, major_type=ROUTE_TYPES[route], route=route)
        if result["source_sha256"] != actual_hash:
            raise ValueError("a13_checksum_mismatch")
        scope = {"route": route, "first": first, "last": last, "sheet": pack["sheet"], "campus": "sinchon",
                 "major": "economics", "rule_version": result["rule_version"]}
        title = f"경제학부 {first}~{last}학번 {ROUTES.get(route, route)}"
        for node in result["assessment"]["children"]:
            ident, label = node["id"], node["label"]
            codes = node.get("needed_courses", [])
            metadata = scope | {"rule_id": ident, "target": node["target"], "unit": node["kind"], "codes": codes}
            if len(codes) == 1:
                metadata["course"] = codes[0]
            target = f"기준 {node['target']}" if node["kind"] != "review" else "개별 확인이 필요합니다."
            context = " · ".join([label, target, *codes])
            if ident == "advanced":
                context += " · 3000·4000단위 과목"
            if ident == "programming":
                context += " · R프로그래밍과데이터분석 분류는 전공기초 적용 기준을 확인"
            if route == "minor" and ident == "major":
                context += "학점 이상. A13 원본의 24학점 소계와 차이가 있으며 공식 학부 공지와 세부 합계의 21학점을 적용합니다."
            state = node.get("evidence_status", "UNVERIFIED")
            yield evidence(f"rule:{route}:{first}:{ident}", "A13", "rules", title + " " + label,
                           node["source_locator"], context, actual_hash, metadata,
                           url=MINOR_CREDIT_NOTICE if route == "minor" and ident == "major" else A13_NOTICE,
                           status=state if state in {"VERIFIED", "ADOPTED", "UNVERIFIED", "CONFLICT"} else "UNVERIFIED")
        for match in result["recognition_limits"]:
            fields = {k: match[k] for k in ("codes", "inbound_codes", "outbound_codes", "max_credits") if k in match}
            yield evidence(f"rule:{route}:{first}:recognition:{digest(match)}", "A13", "rules", title + " 교차인정",
                           match.get("source") or f"A13 시트 {pack['sheet']}",
                           "교차인정 또는 인정 한도 · " + " · ".join(f"{k} {v}" for k, v in fields.items()),
                           actual_hash, scope | {"rule_id": "recognition"}, url=A13_NOTICE, status="ADOPTED")


def registration(path, source):
    import pymupdf

    term = "2026-2" if source == "G01" else "2026-1"
    name = f"{term} 연세대학교 수강편람"
    url = REG_URLS.get(source)
    sha = sha_file(path)
    with pymupdf.open(path) as document:
        def page_text(page):
            return re.sub(r"\s+", "", document[page - 1].get_text())

        excerpt = page_text(6)
        if not all(word in excerpt for word in ("특수교육대상자", "초수강자", "최대6개", "난수")):
            raise ValueError("registration_tiebreak_anchors_missing")
        yield evidence(f"registration:{term}:tie", source, "registration", name + " 마일리지 동점자 우선순위",
                       "PDF 6쪽 · 신청내역배정 및 결과공개 ⓐ–ⓘ", TIE, sha,
                       {"term": term, "page": 6, "topic": "mileage_tiebreak"}, url=url)
        page = 6 if source == "G01" else 7
        if "대기순번" not in page_text(page):
            raise ValueError("registration_waitlist_missing")
        yield evidence(f"registration:{term}:wait", source, "registration", name + " 선착순 및 대기순번",
                       f"PDF {page}쪽 · 추가수강신청", "정원 초과 과목은 대기순번으로 처리합니다. 최초 미달 과목은 추가 신청 기간의 남은 정원 범위에서 선착순입니다. 신청 취소 후 재신청하면 대기순번이 뒤로 바뀔 수 있습니다.",
                       sha, {"term": term, "page": page, "topic": "waitlist"}, url=url)
        page = 5 if source == "G01" else 6
        if "36" in page_text(page):
            yield evidence(f"registration:{term}:mileage", source, "registration", name + " 마일리지 배분 한도",
                           f"PDF {page}쪽 · 마일리지선택제", "한 과목에 최대 36점을 쓸 수 있습니다. 36점을 두 과목 이상에 배분할 수 없습니다.",
                           sha, {"term": term, "page": page, "topic": "mileage_limit"}, url=url)


def catalogue():
    course_rows = sql("""select course_code,name_ko,credits,level
        from public.courses where catalog_namespace='YONSEI' and validation_status='verified' order by course_code""")
    for course in course_rows:
        code = course["course_code"]
        yield evidence(f"course:{code}", "PORTAL", "course", f"{code} {course['name_ko']}", "공식 통합 카탈로그",
                       f"{code} {course['name_ko']} · {course['credits']}학점 · {course['level']}000단위.",
                       digest(course), {"course": code, "table": "course_catalogue"}, url=PORTAL)
    rows = sql("""select c.course_code,c.name_ko,s.id,s.term,s.campus,s.section_code,s.lab_code,s.item,s.credits,
      s.observed_at,s.status,s.is_current,l.content_sha256
      from private.yonsei_integrated_sections s join private.yonsei_section_sources l on l.section_id=s.id
      join public.courses c on c.id=s.course_id order by s.term,s.campus,c.course_code,s.section_code,s.lab_code""")
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in ("course_code", "term", "campus"))].append(row)
    for (code, term, campus), items in groups.items():
        active = [row for row in items if row["status"] == "open" and row["is_current"]]
        if not active:
            continue
        facts = [f"{row['section_code']}-{row['lab_code']} {row['item'].get('instructors') or '교수 미확인'} "
                 f"{row['credits']}학점" for row in active]
        for part in range(0, len(active), 8):
            key = f"offering:{code}:{term}:{campus}:{part // 8}"
            batch = active[part:part + 8]
            yield evidence(key, "PORTAL", "offering", f"{term} {code} {items[0]['name_ko']} 개설 분반",
                           f"연세포탈 {term} {campus}", "분반 · " + " / ".join(facts[part:part + 8]),
                           digest([row["content_sha256"] for row in batch]),
                           {"course": code, "term": term, "campus": campus, "availability": "open",
                            "observed_at": max(row["observed_at"] for row in batch),
                            "section_ids": [row["id"] for row in batch]}, url=PORTAL)


def syllabi(files):
    candidates = {sha_file(path): path.name[:3] for path in files}
    rows = sql("""select distinct on (s.id) c.course_code,c.name_ko,s.id,s.term,s.campus,s.section_code as section,
        s.lab_code as lab,y.source_sha256,y.revision,y.assessment_status,y.observed_at
      from public.syllabi y join private.yonsei_integrated_sections s on s.id=y.section_id
      join public.courses c on c.id=s.course_id where s.is_current and s.status='open' and y.validation_status not in ('rejected','stale')
      order by s.id,coalesce(y.modified_at,y.published_at,y.observed_at) desc,y.revision desc""")
    pages = {}
    for term in sorted({row["term"] for row in rows}):
        for offset in range(0, 2000, 200):
            page = sql("select public.query_yonsei_catalogue('sections',academic_term=>" + literal(term)
                       + f",page_size=>200,page_offset=>{offset}) as catalogue")[0]["catalogue"]["items"]
            pages.update((item["id"], item) for item in page)
            if len(page) < 200:
                break
    for row in rows:
        sha = row["source_sha256"]
        source = candidates.get(sha)
        if not source:
            continue
        code, rev = row["course_code"], row["revision"]
        title = f"{row['term']} {code} {row['name_ko']} {row['section']}-{row['lab']} 강의계획서"
        metadata = {"course": code, "term": row["term"], "campus": row["campus"], "section_id": row["id"],
                    "section": row["section"], "lab": row["lab"], "revision": rev,
                    "observed_at": row["observed_at"], "availability": "open"}
        state = "CONFLICT" if row["assessment_status"] == "conflict" else "VERIFIED"
        facts = ["보관 공식 강의계획서와 적용 분반을 확인했습니다."]
        locator = f"{source} 검수된 계획서 · 개정 {rev}"
        if state == "CONFLICT":
            facts.append("절대평가와 상대평가 표기가 서로 달라 평가방식 확인이 필요합니다.")
        required, basis = section_prerequisites(pages.get(row["id"], {}))
        if basis:
            facts.append("필수 선수과목 " + ", ".join(required) + ".")
            locator += " · " + basis
        ops = syllabus_facts(row | {"syllabus": {"revision": rev}})
        if ops["teamwork"] is True:
            facts.append("팀 프로젝트가 명시되어 있습니다.")
            locator += " · " + ops["teamwork_source"]
        for exam in exam_observations(row | {"syllabus": {"revision": rev}}):
            start, end = exam["start"], exam["end"]
            times = [f"{value // 60:02d}:{value % 60:02d}" for value in (start, end) if value is not None]
            timing = "?".join(times) if times else "?? ?? ??"
            facts.append(f"{exam['kind']} ?? {exam['date']} {timing}.")
            locator += " ? " + exam["source"]
        yield evidence(f"syllabus:{row['id']}", source, "syllabus", title, locator, " ".join(facts), sha, metadata,
                       status=state if len(facts) > 1 else "UNVERIFIED")


def yearbooks(root):
    import pymupdf

    pages = (("A04", 2023, 91), ("A05", 2024, 97), ("A06", 2025, 100), ("A07", 2026, 51))
    for code, year, page in pages:
        path, = root.glob(f"{code}*.pdf")
        fingerprint = sha_file(path)
        with pymupdf.open(path) as book:
            lines = book[page - 1].get_text()
        for course, name in (("ECO1103", "미시경제원론"), ("ECO1104", "거시경제원론")):
            if course not in lines or name not in lines:
                raise ValueError("yearbook_course_anchor_missing")
            yield evidence(f"yearbook:{year}:{course}", code, "course", f"{year} 대학요람 {course} {name}",
                           f"PDF {page}쪽 · 상경대학 경제학부 교과목표",
                           f"{year} 대학요람 교과목표에서 {course} {name}을 확인했습니다. 졸업 분류는 학번별 채택 규칙을 확인하세요.",
                           fingerprint, {"course": course, "publication_year": year, "page": page})


def facilities(files):
    candidates = {sha_file(path): path.name[:3] for path in files}
    rows = sql("""select r.room,r.kind,r.seats,r.lower_seats,r.upper_seats,r.locator,s.checksum
      from private.room_capacity_observations r join private.data_sources s on s.id=r.source_id
      order by r.room,r.locator""")
    for row in rows:
        source = candidates.get(row["checksum"])
        if not source:
            continue
        seats = f"{row['lower_seats']}~{row['upper_seats']}석" if row["kind"] == "range" else f"{row['seats']}석"
        campus = "international" if source == "H02" else "sinchon"
        term = "2026-1" if source == "H03" else "2026-2"
        yield evidence(f"facility:{source}:{row['locator']}", source, "facility", f"{row['room']} 강의실 물리 좌석",
                       row["locator"], f"{row['room']} 물리 수용 관측 {seats}. 공식 수강정원은 별도 자료입니다.",
                       row["checksum"], {"term": term, "campus": campus, "room": row["room"]},
                       status="CONFLICT" if row["kind"] == "range" else "VERIFIED")


def major_entry_notice(path):
    """Index the verified cohort policy. It is scoped to major assignment."""
    import pymupdf

    if not path.is_file():
        return
    fingerprint = sha_file(path)
    if fingerprint != "9ccf518cbf3a1c9419f7d02e157749f100171b1bc1512d3e098f27cbe45af880":
        raise ValueError("major_entry_notice_hash_changed")
    with pymupdf.open(path) as document:
        first_page = re.sub(r"\s+", "", document[0].get_text())
    if not all(anchor in first_page for anchor in ("전공미결정입학생", "상경계열", "경제학", "2026학번")):
        raise ValueError("major_entry_notice_source_mismatch")
    yield evidence("registration:2027-1:commerce-major-entry", "PORTAL", "registration",
                   "2027-1 상경계열 전공 신청 및 진입", "공식 PDF 1쪽 · 전공 배정 원칙 및 대상",
                   "2026학번 상경계열의 전공 진입에는 배정 확인 절차가 있다. 경제학 전공 배정은 별도 인원 제한이나 심사 기준이 없다. 분반 수강 제한은 해당 분반 자료를 확인한다.",
                   fingerprint, {"term":"2027-1","campus":"sinchon","topic":"major_assignment","cohort":2026},
                   url="https://uc.yonsei.ac.kr/uc/notice/student-notice.do?articleNo=15644&attachNo=15307&mode=download")


def documents():
    start = perf_counter()
    root = source_root(None, ROOT / ".env")
    official = list(rules(unique_source(root, "A13")))
    for source in ("G01", "G02"):
        official.extend(registration(unique_source(root, source), source))
    official.extend(major_entry_notice(ROOT / "artifacts/private/final04a-fix/official-uc-15644.pdf"))
    official.extend(yearbooks(root / "A"))
    official.extend(catalogue())
    official.extend(facilities([unique_source(root, f"H{i:02d}") for i in range(1, 4)]))
    official.extend(syllabi([unique_source(root, f"C{i:02d}") for i in range(2, 12)]))
    if len({row["evidence_key"] for row in official}) != len(official):
        raise ValueError("duplicate_evidence_identity")
    return official, perf_counter() - start


def literal(value):
    return "'" + value.replace("'", "''") + "'"


def index_batch(rows, vectors):
    payload = [{**row, "embedding": vector} for row, vector in zip(rows, vectors, strict=True)]
    body = literal(json.dumps(payload, ensure_ascii=False))
    statement = f"""
    with incoming as materialized (
      select * from jsonb_populate_recordset(null::private.academic_knowledge, {body}::jsonb)
    ), retire as (
      update private.academic_knowledge d set current=false from incoming i
      where d.evidence_key=i.evidence_key and d.model=i.model and d.current and d.id<>i.id returning d.id
    ), saved as (
      insert into private.academic_knowledge(id,evidence_key,source_code,source_kind,source_url,title,locator,fact,
        source_sha256,text_sha256,metadata,status,model,embedding)
      select i.id,i.evidence_key,i.source_code,i.source_kind,i.source_url,i.title,i.locator,i.fact,
        i.source_sha256,i.text_sha256,i.metadata,i.status,i.model,i.embedding
      from incoming i cross join (select count(*) from retire) r
      on conflict (id,model) do update set current=true where not academic_knowledge.current
      returning id
    ) select count(*) as saved from saved;
    """
    return sql(statement, write=True)[0]["saved"]


def index():
    import psutil

    rows, source_seconds = documents()
    old = sql("select id,evidence_key from private.academic_knowledge where current")
    seen = {row["id"] for row in old}
    missing = [row for row in rows if row["id"] not in seen]
    count = 0
    load_seconds = embed_seconds = db_seconds = 0
    if missing:
        start = perf_counter()
        model = LocalEmbedding(MODEL_PATH)
        load_seconds = perf_counter() - start
        for offset in range(0, len(missing), 32):
            batch = missing[offset:offset + 32]
            start = perf_counter()
            vectors = model.encode([row["title"] + " · " + row["fact"] for row in batch])
            embed_seconds += perf_counter() - start
            start = perf_counter()
            count += index_batch(batch, vectors)
            db_seconds += perf_counter() - start
    removed = sorted({row["evidence_key"] for row in old} - {row["evidence_key"] for row in rows})
    if removed:
        values = ",".join(map(literal, removed))
        sql(f"update private.academic_knowledge set current=false where evidence_key in ({values})", write=True)
    return {"indexed": count, "reused": len(rows) - len(missing), "retired": len(removed),
            "kind_counts": dict(Counter(row["source_kind"] for row in rows)),
            "document_count": len({(row["source_code"], row["source_kind"] if row["source_code"] == "PORTAL" else None)
                                   for row in rows}),
            "source_seconds": source_seconds, "model_load_seconds": load_seconds, "embed_seconds": embed_seconds,
            "database_seconds": db_seconds, "peak_ram_bytes": getattr(psutil.Process().memory_info(), "peak_wset", None)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(index(), ensure_ascii=True))
