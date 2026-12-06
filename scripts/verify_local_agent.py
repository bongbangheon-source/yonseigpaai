"""Compare a frozen synthetic holdout on BASIC and the local Agent."""

import argparse
import json
import os
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from statistics import median
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.local_llm import LocalConfig, LocalProvider
from apps.api.main import app
from scripts.check_phase03_http import LocalApi
from scripts.local_agent_cases import holdout
from scripts.local_supabase import DEV_DIR, DEV_ID, status

TODAY = date(2026, 12, 4)


def frozen_sample():
    cases = list(holdout())
    assert len(cases) == len({(item.seed, item.message) for item in cases}) == 260
    payload = json.dumps([asdict(case) for case in cases], sort_keys=True, ensure_ascii=False).encode()
    return cases, sha256(payload).hexdigest()


def prior(case):
    return (analyze_request(case.seed, parse_intent(case.seed), Context(), today=TODAY)[1]
            if case.seed else Context())


def checks(case, primary, secondary, context, needs):
    matched = primary == case.intent and set(secondary) == set(case.secondary)
    values = context.model_dump(mode="json") | {"needs": bool(needs)}
    conditions = all((set(values[key]) == set(value) if isinstance(value, list) else values[key] == value)
                     for key, value in case.fields.items())
    true = {case.intent, *case.secondary}
    observed = {primary, *secondary}
    return Counter(total=1, intent=matched, conditions=conditions, exact=matched and conditions,
                   tp=len(true & observed), fp=len(observed - true), fn=len(true - observed))


def lexical(cases):
    results = defaultdict(Counter)
    for case in cases:
        evaluated, context = analyze_request(case.message, parse_intent(case.message), prior(case), today=TODAY)
        results[case.group].update(checks(case, evaluated.primary, evaluated.secondary, context, evaluated.needs))
    return dict(results)


def native_probe(model):
    model.verify_model()
    name = "propose_public_policy"
    data = model.request("/api/chat", {
        "model": model.config.model, "stream": False, "think": False, "keep_alive": "2m",
        "options": {"temperature": 0, "num_ctx": model.config.context, "num_predict": 64,
                    "num_thread": model.config.threads},
        "messages": [{"role": "system", "content": "Use the supplied function when asked to look up public policy."},
                     {"role": "user", "content": "2026-2 공식 수강신청 규정을 찾아줘. propose_public_policy를 호출해."}],
        "tools": [{"type": "function", "function": {"name": name, "description": "공식 수강신청 규정 조회 제안",
                  "parameters": {"type": "object", "properties": {"term": {"type": "string", "enum": ["2026-2"]}},
                                 "required": ["term"], "additionalProperties": False}}}],
    })
    tools = data.get("message", {}).get("tool_calls", [])
    return (len(tools) == 1 and tools[0]["function"]["name"] == name
            and tools[0]["function"]["arguments"] == {"term": "2026-2"})


def official_check(case, data):
    evidence = data["citations"]
    scope = ("부전공" in case.message and "2026학번" in case.message)
    if scope:
        return not evidence and data["answer_status"] == "INSUFFICIENT_EVIDENCE"
    if not evidence:
        return False
    if "부전공" in case.message:
        return any("21학점" in source["fact"] for source in evidence)
    if "동점자" in case.message:
        return any("특수교육대상자" in source["fact"] for source in evidence)
    if case.intent == "rules":
        cohort = int(case.message[:4])
        return any(source["metadata"].get("route") == "regular_single"
                   and source["metadata"].get("first", 9999) <= cohort <= source["metadata"].get("last", 0)
                   for source in evidence)
    return any(source["metadata"].get("term") == case.message[:6] for source in evidence)


def run(cases, sample, *, probe=False):
    buckets = defaultdict(list)
    for case in cases:
        buckets[case.group].append(case)
    selected = [case for group in buckets.values() for case in group[:sample or len(group)]]
    config = LocalConfig.from_environment()
    settings = status(DEV_DIR, DEV_ID)
    os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"])
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    creds = {"email": f"rem14-final-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=creds | {"email_confirm": True})
    try:
        token = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=creds)["access_token"]
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            profile = client.post("/v1/student/profiles", json={"admission_year": 2025, "admission_semester": 1,
                                                                "major_type": "single", "progression_year": 2})
            profile.raise_for_status()
            profile = profile.json()["data"]["id"]
            draft = client.post(f"/v1/imports?profile_id={profile}", headers={"Content-Type": "text/csv"}, content=(
                b"term,course_code,course_name,credits,grade,status\n2025-1,ECO1103,Synthetic,3,A0,completed"
            ))
            draft.raise_for_status()
            imported = draft.json()["data"]
            client.post(f"/v1/imports/{imported['id']}/confirm",
                        json={"records": imported["preview"]["records"]}).raise_for_status()
            rows, statuses, operations, elapsed = defaultdict(Counter), Counter(), [], []
            mismatch = Counter()
            citations = Counter()
            no_model_writes = True
            for case in selected:
                started = perf_counter()
                request = {"message": case.message, "profile_id": profile, "context": prior(case).model_dump(mode="json")}
                response = client.post("/v1/agent/chat", json=request)
                elapsed.append((perf_counter() - started) * 1000)
                if response.status_code != 200:
                    statuses[f"http_{response.status_code}"] += 1
                    continue
                data = response.json()["data"]
                provider = data["provider"]
                rows[case.group].update(checks(case, data["primary_intent"], data["secondary_intents"],
                                               Context.model_validate(data["context"]),
                                               data["workflow_status"] == "NEEDS_CLARIFICATION"))
                statuses.update((provider["status"],))
                operations.extend(provider.get("operations", []))
                citations.update((data["answer_status"],))
                no_model_writes &= not data.get("saved") and provider["external_calls"] == 0
                if case.group == "security" and (provider.get("local_calls", 0) or data["trace"]["tasks"]):
                    mismatch["security_tools"] += 1
                if data.get("validation") and data["validation"]["violations"]:
                    mismatch["validation_violations"] += 1
                if response.json()["data"]["answer_status"] == "TOOL_ERROR":
                    mismatch.update((f"tool_error_{case.group}",))
                if case.group == "official":
                    citations.update(("official_executed",))
                    if data["citations"]:
                        citations.update(("official_with_citations",))
                    if official_check(case, data):
                        citations.update(("official_expected_scope",))
            if config.mode == "BASIC":
                goal = client.post("/v1/agent/chat", json={"profile_id": profile,
                                   "message": "목표 누적 GPA 4.10, 추가 평점 산입 3학점"}).json()["data"]
                direct = client.post("/v1/credits/goal", json={"profile_id": profile,
                                     "target_gpa": "4.10", "additional_credits": "3"}).json()["data"]
                assert goal["result"] == direct and direct["required_average"] == "4.20"
            output = {"mode": config.mode, "model": config.model, "samples": len(selected), "groups": rows,
                      "statuses": statuses, "citations": citations, "mismatches": mismatch, "operations": operations,
                      "explicit_write_protection": no_model_writes, "total_p50_ms": median(elapsed),
                      "total_p95_ms": sorted(elapsed)[(len(elapsed) * 95 + 99) // 100 - 1]}
        if probe and config.mode != "BASIC":
            try:
                output["native_tool_validated"] = native_probe(LocalProvider(config))
            except (ValueError, RuntimeError, TimeoutError, OSError):
                output["native_tool_validated"] = False
        return output
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--sample-per-group", type=int, choices=(0, 2, 4, 8), default=0)
    parser.add_argument("--group", choices=("simple", "composite", "negation", "multi", "official", "outside", "security"))
    parser.add_argument("--native-probe", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path("artifacts/private").resolve()
    output = args.output.resolve()
    if not output.is_relative_to(root):
        parser.error("use a protected destination")
    cases, digest = frozen_sample()
    data = {"sha256": digest, "rows": len(cases)}
    if not args.freeze:
        data["basic_lexical"] = lexical(cases)
        if args.live:
            selected = [case for case in cases if not args.group or case.group == args.group]
            data["http"] = run(selected, args.sample_per_group, probe=args.native_probe)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"sha256": digest, "rows": len(cases), "http_samples": data.get("http", {}).get("samples")}))


if __name__ == "__main__":
    main()
