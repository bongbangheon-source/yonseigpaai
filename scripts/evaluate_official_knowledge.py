"""Measure three retrieval modes on a fixed set of locally verified official questions."""

import argparse
import json
from collections import defaultdict
from math import log2
from secrets import token_urlsafe
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from apps.api.academic_knowledge import MODEL, MODEL_PATH, LocalEmbedding, lexical_terms
from apps.api.student_store import StudentStore
from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status

COURSES = (
    "ECO1003", "ECO1101", "ECO1103", "ECO1104", "ECO1105", "ECO2101", "ECO2102", "ECO2103",
    "ECO3101", "ECO3104", "ECO3106", "ECO3130", "ECO3134", "ECO3200", "ECO4126", "STA1002",
)
RULES = (
    ("졸업에 필요한 전체 학점", "total"), ("전공 이수 총학점", "major"), ("전공선택 학점", "major_electives"),
    ("교양 이수 학점", "liberal"), ("3000단위 4000단위 고학년 이수 학점", "advanced"),
    ("채플 횟수", "chapel"), ("글쓰기 이수", "writing"), ("정보와기술 교양", "information_technology"),
)
SYLLABI = {
    "ECO1003": "C02", "ECO2101": "C03", "ECO2102": "C04", "ECO3101": "C05", "ECO3104": "C06",
    "ECO3106": "C07", "ECO3130": "C08", "ECO3134": "C09", "ECO4126": "C10", "STA1002": "C11",
}


def questions():
    for i, code in enumerate(COURSES):
        split = "development" if i % 4 == 0 else "test"
        yield split, f"{code} 과목 공식 교과목 명칭", {"requested_kind": "course"}, f"course:{code}"
        filters = {"requested_kind": "offering", "academic_term": "2026-2"}
        absent = code in {"ECO2103", "ECO3200"}
        if absent:
            filters["course"] = code
        yield split, f"2026-2 {code} 공식 개설 담당 교수 분반", filters, None if absent else f"offering:{code}:2026-2:"
    for cohort in range(2023, 2027):
        for i, (question, rule) in enumerate(RULES):
            first = 2023 if cohort <= 2024 else 2025
            yield ("development" if i < 2 else "test"), f"{cohort}학번 경제학 {question}", {
                "requested_kind": "rules", "cohort": cohort, "route": "regular_single"}, f"rule:regular_single:{first}:{rule}"
        for question, rule in (("경제학 부전공 전체 학점", "major"), ("경제학 부전공 전공선택 학점", "major_electives")):
            yield "test", f"{cohort}학번 {question}", {"requested_kind": "rules", "cohort": cohort, "route": "minor"}, (
                f"rule:minor:2023:{rule}" if cohort <= 2025 else None)
    for code, source in SYLLABI.items():
        yield "test", f"2026-2 {code} 강의계획서", {"requested_kind": "syllabus", "academic_term": "2026-2",
                                                 "course": code}, f"source={source}"
    for term in ("2026-1", "2026-2"):
        for label, key in (("마일리지 동점자 배정 우선순위", "tie"), ("최대 마일리지 배분 제한", "mileage"),
                           ("정원 초과 추가신청 대기순번", "wait")):
            yield "test", f"{term} {label}", {"requested_kind": "registration", "academic_term": term}, (
                f"registration:{term}:{key}")
    for term, mode in (("2027-1", "offering"), ("2025-2", "registration")):
        yield "test", f"{term} 해당 학기 공식 자료", {"requested_kind": mode, "academic_term": term}, None


def remediation16_questions():
    for cohort, first in ((2024, 2023), (2025, 2025), (2026, 2025)):
        yield "new", f"{cohort} 입학 경제학 단일전공에서 총 졸업 하한은 몇 학점인가요", {
            "requested_kind": "rules", "cohort": cohort, "route": "regular_single",
        }, f"rule:regular_single:{first}:total"
    for cohort in (2023, 2024, 2025):
        yield "new", f"{cohort} 입학자의 경제학 부전공 이수학점 최소 21학점 근거", {
            "requested_kind": "rules", "cohort": cohort, "route": "minor",
        }, "rule:minor:2023:major"
    for course in ("ECO2101", "STA1002", "ECO3134"):
        yield "new", f"{course} 강의계획서 원본에서 수업과 평가 방식 확인", {
            "requested_kind": "syllabus", "academic_term": "2026-2", "course": course,
        }, f"source={SYLLABI[course]}"
    for term in ("2026-1", "2026-2"):
        yield "new", f"{term} 수강변경에서 배정받지 못하면 대기순번이 언제 초기화되는지", {
            "requested_kind": "registration", "academic_term": term,
        }, f"registration:{term}:wait"
    for term, kind, course in (("2027-1", "syllabus", "STA1002"), ("2028-1", "offering", "ECO1101")):
        yield "new", f"{term} {course} 공식 자료가 등록되었나요", {
            "requested_kind": kind, "academic_term": term, "course": course,
        }, None
    yield "new", "2026 입학 경제학 부전공 학점 하한이 출처에 확인되는가", {
        "requested_kind": "rules", "cohort": 2026, "route": "minor",
    }, None


def matching(row, label):
    if label.startswith("source="):
        return row["source_code"] == label.removeprefix("source=")
    if label.endswith(":"):
        return row["evidence_key"].startswith(label)
    return row["evidence_key"] == label


def evaluate(store, bearer, verbose=False, *, cases=None):
    start = perf_counter()
    model = LocalEmbedding(MODEL_PATH)
    load_seconds = perf_counter() - start
    cases = list(questions() if cases is None else cases)
    elapsed, results, empty, missing = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    dims = set()
    embed_times = []
    for split, question, filters, expected in cases:
        start = perf_counter()
        vector, = model.encode([question], query=True)
        embed_times.append((perf_counter() - start) * 1000)
        dims.add(len(vector))
        for mode in ("lexical", "vector", "hybrid"):
            start = perf_counter()
            rows = store.request("POST", "/rest/v1/rpc/search_academic_knowledge", bearer=bearer,
                                 data={"words": lexical_terms(question), "method": mode, "input_model": MODEL,
                                       "query_vector": vector if mode != "lexical" else None, "result_limit": 10, **filters})
            elapsed[mode].append((perf_counter() - start) * 1000)
            if expected is None:
                empty[mode].append(not rows)
                continue
            ordered = [index for index, row in enumerate(rows, 1) if matching(row, expected)]
            results[split, mode].append(ordered)
            if not ordered:
                missing[mode].append(expected)
    output = {}
    for (split, mode), ranks in results.items():
        n = len(ranks)
        row = {"n": n, "mrr": sum(1 / matches[0] if matches else 0 for matches in ranks) / n}
        for k in (3, 5, 10):
            within = [[rank for rank in indexes if rank <= k] for indexes in ranks]
            row[f"recall@{k}"] = sum(bool(items) for items in within) / n
            row[f"precision@{k}"] = sum(len(items) / k for items in within) / n
            row[f"ndcg@{k}"] = sum(1 / log2(1 + items[0]) if items else 0 for items in within) / n
        output[f"{split}/{mode}"] = row

    def timing(samples):
        return {"p50_ms": round(median(samples), 2), "p95_ms": round(sorted(samples)[int(len(samples) * .95) - 1], 2),
                "max_ms": round(max(samples), 2)}

    return {"questions": len(cases), "dimensions": sorted(dims), "model_load_seconds": load_seconds,
            "query_embedding": timing(embed_times), "search": output,
            "http": {mode: timing(data) for mode, data in elapsed.items()},
            "negative_pass": {mode: sum(items) for mode, items in empty.items()},
            "miss_count": {mode: len(items) for mode, items in missing.items()},
            **({"missing": missing} if verbose else {})}


def run(*, remediation16=False):
    settings = status(DEV_DIR, DEV_ID)
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    credentials = {"email": f"rag-benchmark-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=credentials | {"email_confirm": True})
    try:
        token = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=credentials)["access_token"]
        with patch.dict("os.environ", {"STUDENT_SUPABASE_URL": settings["API_URL"],
                                       "STUDENT_SUPABASE_PUBLISHABLE_KEY": settings["PUBLISHABLE_KEY"]}):
            return evaluate(StudentStore(), f"Bearer {token}", verbose=True,
                            cases=remediation16_questions() if remediation16 else None)
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remediation16", action="store_true")
    print(json.dumps(run(remediation16=parser.parse_args().remediation16), ensure_ascii=True))
