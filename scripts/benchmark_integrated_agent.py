"""Time legacy, sequential and dependency-based BASIC on a local official-data stack."""

import json
import math
import os
from collections import defaultdict
from secrets import token_urlsafe
from statistics import median
from time import perf_counter
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from apps.api.academic_chat import Context, assist
from apps.api.agent import dispatch, parse_intent
from apps.api.agent_workflow import RequestReads
from apps.api.integrated_agent import integrated_reply
from apps.api.main import app
from apps.api.student_routes import snapshot_data
from apps.api.student_store import StudentStore
from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status

CASES = {
    "credit": "내 GPA",
    "graduation": "지금까지 몇 학점 들었고 졸업하려면 뭐가 부족한지 알려 줘.",
    "timetable": "2026-2 신촌 12학점 시간표. ECO1101 필수, 금요일 무조건 공강.",
    "joint": ("2026-2 경제학부 신촌 내 GPA와 졸업요건에 맞게 12학점 시간표와 마일리지 배분. "
              "ECO1101 필수, 금요일 무조건 공강."),
    "registration": "2026학년도 2학기 마일리지 동점자 처리",
}


def statistics(values):
    values = sorted(values)
    return {"n": len(values), "p50_ms": round(median(values), 2),
            "p95_ms": round(values[math.ceil(len(values) * .95) - 1], 2), "max_ms": round(values[-1], 2)}


def measure():
    settings = status(DEV_DIR, DEV_ID)
    os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"],
                      ACADEMIC_EMBEDDING_DIR="missing-for-benchmark-lexical-only")
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    credentials = {"email": f"agent-benchmark-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    user = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                       data=credentials | {"email_confirm": True})
    rows = {}
    try:
        bearer = api.request("POST", "/auth/v1/token?grant_type=password", (200,),
                             data=credentials)["access_token"]
        headers = {"Authorization": f"Bearer {bearer}"}
        authorization = headers["Authorization"]
        university, = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
        profile_row, = api.request("POST", "/rest/v1/student_profiles", (201,), bearer=admin,
                                   headers={"Prefer": "return=representation"},
                                   data={"user_id": user["id"], "university_id": university["id"],
                                         "admission_year": 2025, "major_type": "single", "progression_year": 2})
        profile = UUID(profile_row["id"])
        csv = b"term,course_code,course_name,credits,grade,status\n2025-1,ECO1103,Synthetic,3,A0,completed"
        with TestClient(app) as client:
            draft = client.post(f"/v1/imports?profile_id={profile}", content=csv,
                                headers=headers | {"Content-Type": "text/csv"}).json()["data"]
            confirm = client.post(f"/v1/imports/{draft['id']}/confirm", headers=headers,
                                  json={"records": draft["preview"]["records"]})
            confirm.raise_for_status()
            store = StudentStore()
            for label, question in CASES.items():
                legacy = parse_intent(question)
                samples, tools = defaultdict(list), defaultdict(list)
                shapes = {}
                for index in range(5):
                    # Rotate the order so each shape runs both before and after the other shapes.
                    modes = ("direct", "sequential", "parallel", "api")
                    for mode in modes[index % 4:] + modes[:index % 4]:
                        started = perf_counter()
                        if mode == "direct":
                            out, _ = assist(question, legacy, profile, Context(), set(), store, authorization, dispatch,
                                            lambda: snapshot_data(profile, authorization, store))
                        elif mode == "api":
                            reply = client.post("/v1/agent/chat", headers=headers,
                                                json={"message": question, "profile_id": str(profile)})
                            reply.raise_for_status()
                            out = reply.json()["data"]
                        else:
                            out, _ = integrated_reply(question, legacy, profile, Context(), set(),
                                                      RequestReads(store, authorization), authorization, dispatch,
                                                      parallel=mode == "parallel")
                        samples[mode].append((perf_counter() - started) * 1000)
                        shapes[mode] = {"intent": out["intent"]["intent"], "answer_status": out["answer_status"],
                                        "components": len(out.get("components", [])),
                                        "status": out.get("workflow_status")}
                        if mode == "api":
                            for task in out["trace"]["tasks"]:
                                tools[task["tool"]].append(task["duration_ms"])
                assert shapes["sequential"] == shapes["parallel"] == shapes["api"]
                rows[label] = {"latency": {mode: statistics(values) for mode, values in samples.items()},
                               "shapes": shapes, "tools": {name: statistics(values) for name, values in tools.items()}}
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{user['id']}", (200, 204), bearer=admin)
    return rows


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))
