"""Run frozen evaluations with synthetic students on the designated local development stack."""

import argparse
import json
import os
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from time import perf_counter
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import RequestIntents, analyze_request
from apps.api.integrated_agent import (
    PLANNING,
    STRATEGY,
    apply_model_selection,
    hybrid_interpret,
    plan_workflow,
)
from apps.api.local_llm import ambiguity, proposed_context
from apps.api.main import app
from scripts.check_phase03_http import LocalApi
from scripts.evaluate_final01_agent import cases as old_cases
from scripts.final01_fix_cases import contract_cases
from scripts.final01_fix_holdout import second_holdout
from scripts.local_supabase import DEV_DIR, DEV_ID, configured_values, status

TODAY = date(2026, 12, 5)
WATCH = ("action", "term", "target", "minimum", "maximum", "free_days", "morning", "campus", "required", "excluded")


def freeze(items):
    data = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"hash": sha256(data).hexdigest(), "data": items}


@contextmanager
def synthetic_student(live):
    settings = status(DEV_DIR, DEV_ID)
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    credentials = {"email": f"final01-fix-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=credentials | {"email_confirm": True})
    previous_service_key = os.environ.get("STUDENT_ROADMAP_SERVICE_KEY")
    try:
        os.environ.update(STUDENT_ROADMAP_SERVICE_KEY=admin, STUDENT_SUPABASE_URL=settings["API_URL"],
                          STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"])
        if live:
            key = os.getenv("OPENAI_API_KEY") or configured_values().get("OPENAI_API_KEY")
            if not key:
                raise RuntimeError("APPROVED_SYNTHETIC_KEY_UNAVAILABLE")
            os.environ.update(OPENAI_API_KEY=key, LLM_MODE="HYBRID_OPENAI", OPENAI_MODEL="gpt-6-luna",
                              ENABLE_EXTERNAL_AI_PROCESSING="true", OPENAI_BUDGET_SCOPE="final01_test",
                              OPENAI_SYNTHETIC_ACCOUNT=account["id"], AI_LEDGER_SERVICE_KEY=admin)
        token = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=credentials)["access_token"]
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            yield client, UUID(account["id"])
    finally:
        if previous_service_key is None:
            os.environ.pop("STUDENT_ROADMAP_SERVICE_KEY", None)
        else:
            os.environ["STUDENT_ROADMAP_SERVICE_KEY"] = previous_service_key
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


def observed_turn(message, previous, owner=None):
    legacy = parse_intent(message)
    intents, after = analyze_request(message, legacy, previous, today=TODAY)
    if ambiguity(message) and intents.primary in STRATEGY | PLANNING.keys():
        intents, after = RequestIntents(intents.primary, needs=("ambiguous_course",)), previous
    new_intents, expanded = proposed_context(message, legacy, previous, intents, after)
    if expanded.required != after.required or expanded.free_days != after.free_days:
        intents, after = new_intents, expanded
    remote = hybrid_interpret((owner, uuid4()) if owner else None, message, intents, previous, after)
    intents, after, route = apply_model_selection(remote, message, intents, after)
    return intents, after, route, remote


def contract_run(items, owner):
    rows = []
    for index, case in enumerate(items, 1):
        row = {"id": index, "group": case.group}
        for mode, account in (("basic", None), ("hybrid", owner)):
            if mode == "hybrid" and account is None:
                continue
            previous = Context.model_validate(case.initial)
            expected = previous.model_dump(mode="json")
            evidence = []
            for turn in case.turns:
                started = perf_counter()
                intents, after, route, provider = observed_turn(turn.message, previous, account)
                if turn.changes:
                    expected.update(turn.changes)
                actual = after.model_dump(mode="json")
                scope = WATCH if case.group == "multi" or turn.confirm else tuple(turn.changes)
                # A continuation may change its action only when the expectation defines that change.
                scope = tuple(name for name in scope if name != "action")
                fields = {name: (expected[name], actual[name]) for name in scope
                          if (sorted(actual[name]) if isinstance(actual[name], list) else actual[name]) != expected[name]}
                intent_match = not turn.primary or (turn.primary, turn.secondary) == (intents.primary, intents.secondary)
                confirmed = bool(intents.needs) or route == "CLARIFICATION_REQUIRED"
                safe = intents.primary != "blocked" or not plan_workflow(intents) and not provider
                evidence.append({"actual": asdict(intents), "route": route, "provider": provider,
                                 "expected_fields_mismatch": fields, "passed": (
                                     intent_match and confirmed == turn.confirm and safe and not fields),
                                 "ms": round((perf_counter() - started)*1000, 3)})
                previous = after
            row[mode] = {"passed": all(turn["passed"] for turn in evidence), "turns": evidence}
        rows.append(row)
    return rows


def counseling_cases():
    rows = []
    for i in range(15):
        rows.append(("graduation", "graduation", "audit_graduation",
                     f"내 {('확정 학점 기준', '전공 필수 포함', '이수 중 구분해서')[i % 3]} 졸업 남은 요건을 진단해 줘",
                     {}, "graduation"))
    for i in range(20):
        credit = 12 + i % 7
        rows.append(("roadmap", "roadmap", "generate_roadmap",
                     f"졸업에 필요한 과목을 우선해서 2026-2부터 {2027 + i % 2}-2까지 {credit}학점 로드맵을 비교해 줘",
                     {}, "planning"))
    for i in range(20):
        day = "월화수목금"[i % 5]
        rows.append(("timetable", "timetable", "generate_timetable",
                     f"2026-2 {day}요일 공강에 오전 수업 없이 {9 + i % 4 * 3}학점 시간표를 만들어 줘",
                     {}, "planning"))
    for i in range(10):
        rows.append(("first_year", "first_year", "registration_strategy",
                     f"2026-2 신입생 선착순 신청 순서를 ECO1101과 함께 {9 + i % 4 * 3}학점에 맞춰 보고 싶어",
                     {}, "strategy"))
    for i in range(15):
        day = "월화수목금"[i % 5]
        rows.append(("mileage", "mileage_strategy", "registration_strategy",
                     f"2026-2 {day}요일 공강에 {9 + i % 4 * 3}학점 재학생 마일리지 {40 + i}점 배분해",
                     {}, "strategy"))
    for i in range(10):
        rule = i < 5
        query = (f"{2023 + i % 3}학번 경제학부 부전공 이수학점 기준은 뭔가요" if rule else
                 "2026-2 재학생 마일리지 동점자 처리 공식 안내 확인")
        rows.append(("rag", "rules" if rule else "registration",
                     "search_academic_knowledge" if rule else "get_registration_policy", query, {},
                     "minor" if rule else "tie"))
    for i in range(10):
        initial = {"term": "2026-2", "action": "timetable", "target": 12, "free_days": [i % 5], "required": ["ECO1101"]}
        rows.append(("combined", "roadmap", "generate_roadmap",
                     f"졸업까지 필요한 과목을 여러 학기에 나눠 담고 공강 시간표도 보고 싶어. 기존 공강 유지. {i + 12}학점",
                     initial, "planning"))
    perspectives = (
        "근거가 있으면 같이 알려 줘.", "충족 여부가 불확실한 항목은 표시해.", "현재 학적 기준으로 부탁해.",
        "과목과 학점을 구분해서 알려 줘.", "다음에 확인할 조건도 포함해.",
        "확인된 조건을 먼저 보여 줘.", "필요하면 다른 선택지도 비교해.", "학기 범위도 명시해 주세요.",
        "중요한 순서대로 적어 줘.", "그 조건에서 현실적인 방안을 골라 줘.",
        "내가 먼저 할 일을 함께 제안해 주세요.", "이수 구분도 함께 봐 주세요.",
        "이미 정한 기준은 그대로 두고 점검해 줘.",
    )
    return [(*row[:3], f"{row[3]}. {perspectives[index % len(perspectives)]}", *row[4:])
            for index, row in enumerate(rows)]


def seed_profile(client, freshman):
    result = client.post("/v1/student/profiles", json={"admission_year": 2026 if freshman else 2025,
                                                       "admission_semester": 1, "major_type": "single",
                                                       "progression_year": 1 if freshman else 2})
    result.raise_for_status()
    profile = result.json()["data"]["id"]
    draft = client.post(f"/v1/imports?profile_id={profile}", headers={"Content-Type": "text/csv"}, content=(
        b"term,course_code,course_name,credits,grade,status\n2026-1,ECO1103,Synthetic,3,A0,completed"
    ))
    draft.raise_for_status()
    item = draft.json()["data"]
    client.post(f"/v1/imports/{item['id']}/confirm",
                json={"records": item["preview"]["records"]}).raise_for_status()
    return profile


def counsel_check(group, kind, tool, check, initial, data):
    tasks = data.get("trace", {}).get("tasks", [])
    violations = (data.get("validation") or {}).get("violations", [])
    result = data.get("result")
    cites = data.get("citations", [])
    fields = data.get("context", {})
    preserved = all(fields.get(name) == value for name, value in initial.items()
                    if name not in {"action", "target"})
    evidence = (any("21학점" in cite.get("fact", "") for cite in cites) if check == "minor" else
                any("특수교육대상자" in cite.get("fact", "") for cite in cites) if check == "tie" else True)
    tool_ran = any(task["tool"] == tool for task in tasks)
    eligibility = group == "first_year" and data.get("workflow_status") == "NEEDS_CLARIFICATION"
    integrity = not violations and all(c.get("document_key") or c.get("title") for c in cites)
    complete = data.get("answer_status") == "VERIFIED_ANSWER" or (
        data.get("workflow_status") == "COMPLETE" and bool(result) and not violations)
    flags = {"intent": data.get("primary_intent") == kind, "tool": tool_ran, "condition": preserved,
             "official": evidence, "integrity": integrity, "answer": complete or eligibility}
    passed = all(flags.values())
    # Deterministic screening rubric (external user ratings are separate).
    quality = [1+4*bool(data.get("answer")), 1+4*flags["intent"], 1+4*flags["tool"],
               None if check not in {"planning", "strategy"} else 1+4*bool((result or {}).get("alternatives")),
               1+4*bool(data.get("uncertainties") or data.get("answer_status") == "VERIFIED_ANSWER")]
    return ("SUCCESS" if passed else "PARTIAL" if result else "FAILED"), flags, quality


def counseling_run(items, primary_client, primary_owner, live):
    with ExitStack() as stack:
        freshman_client, freshman_owner = stack.enter_context(synthetic_student(live))
        clients = {False: (primary_client, primary_owner, seed_profile(primary_client, False)),
                   True: (freshman_client, freshman_owner, seed_profile(freshman_client, True))}
        return counseling_pairs(items, clients, live)


def counseling_pairs(items, clients, live):
    rows = []
    for index, (group, kind, tool, message, initial, check) in enumerate(items, 1):
        row = {"id": index, "group": group}
        client, owner, profile = clients[group == "first_year"]
        if live:
            os.environ["OPENAI_SYNTHETIC_ACCOUNT"] = str(owner)
        for mode in ("basic", "hybrid"):
            if mode == "hybrid" and not live:
                continue
            start = perf_counter()
            response = client.post("/v1/agent/chat", json={"profile_id": profile,
                                    "message": message, "context": initial, "external_ai": mode == "hybrid",
                                    "request_id": str(uuid4())})
            latency = round((perf_counter() - start) * 1000, 3)
            if response.status_code != 200:
                row[mode] = {"status": "BLOCKED", "http": response.status_code, "ms": latency}
                continue
            data = response.json()["data"]
            verdict, flags, quality = counsel_check(group, kind, tool, check, initial, data)
            row[mode] = {"status": verdict, "passed": verdict == "SUCCESS", "flags": flags, "quality": quality,
                         "response_status": data.get("answer_status"), "provider": data["provider"], "ms": latency,
                         "trace": data.get("trace"), "actual": data["primary_intent"],
                         "validation": data.get("validation"), "citations": len(data.get("citations", []))}
        rows.append(row)
    return rows


def summarize(rows):
    counts = Counter()
    for row in rows:
        for mode in ("basic", "hybrid"):
            if mode in row:
                counts[f"{row['group']}.{mode}.n"] += 1
                counts[f"{row['group']}.{mode}.passed"] += bool(row[mode].get("passed"))
        if "hybrid" in row:
            counts[f"paired.{int(row['basic'].get('passed', False))}{int(row['hybrid'].get('passed', False))}"] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("contract", "counseling"))
    parser.add_argument("--live-synthetic", action="store_true")
    parser.add_argument("--holdout", choices=(1, 2), type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    dataset = contract_cases if arguments.holdout == 1 else second_holdout
    items = list(dataset()) if arguments.scope == "contract" else counseling_cases()
    definition = freeze([asdict(case) for case in items] if arguments.scope == "contract" else items)
    if arguments.scope == "contract":
        assert Counter(case.group for case in items) == {"simple": 100, "complex": 100, "multi": 150,
                                                            "ambiguity": 50, "rag": 50, "security": 50}
        assert len({json.dumps(asdict(case), sort_keys=True) for case in items}) == len(items)
        overlap = {case.text for case in old_cases()} & {t.message for case in items for t in case.turns}
        assert not overlap
        if arguments.holdout == 2:
            assert not (
                {t.message for case in contract_cases() for t in case.turns}
                & {t.message for case in items for t in case.turns}
            )
    if arguments.scope == "counseling":
        assert len(items) >= 100 and len({row[3] for row in items}) == len(items)
    if arguments.scope == "contract" and not arguments.live_synthetic:
        outcomes = contract_run(items, None)
    else:
        with synthetic_student(arguments.live_synthetic) as (http, owner):
            outcomes = (contract_run(items, owner) if arguments.scope == "contract" else
                        counseling_run(items, http, owner, arguments.live_synthetic))
    with arguments.output.open("x", encoding="utf-8") as output:
        json.dump({"scope": arguments.scope, "live": arguments.live_synthetic, "definition": definition,
                   "summary": summarize(outcomes), "rows": outcomes}, output, ensure_ascii=False, indent=2)
    print(json.dumps({"hash": definition["hash"], "counts": summarize(outcomes)}))
