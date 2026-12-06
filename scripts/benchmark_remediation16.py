"""Run bounded local BASIC API load with an ephemeral synthetic student."""

import argparse
import json
import math
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from statistics import mean, pstdev
from time import monotonic, process_time, sleep
from uuid import uuid4

import psutil
from fastapi.testclient import TestClient

from apps.api.main import app
from scripts.benchmark_integrated_agent import CASES
from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status
from scripts.verify_joint_mileage import public_rows


def distribution(latencies):
    ordered = sorted(latencies)
    return {
        "n": len(ordered), "mean_ms": round(mean(ordered), 2), "stdev_ms": round(pstdev(ordered), 2),
        **{f"p{level}_ms": round(ordered[math.ceil(level * len(ordered) / 100) - 1], 2)
           for level in (50, 90, 95, 99)},
        "max_ms": round(ordered[-1], 2),
    }


def measured(call, process):
    started = monotonic()
    try:
        response = call()
        code = response.status_code
        data = response.json().get("data") if code == 200 else None
        category = data.get("answer_status") if isinstance(data, dict) else None
    except (OSError, RuntimeError, ValueError):
        code, category = 0, None
    return (monotonic() - started) * 1000, code, category, process.memory_info().rss


def series(calls, workers, process):
    started, cpu_started = monotonic(), process_time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda call: measured(call, process), calls))
    elapsed = monotonic() - started
    times, codes, outcomes, rss = zip(*results, strict=True)
    return distribution(times) | {
        "requests_per_second": round(len(calls) / elapsed, 2), "http": dict(Counter(codes)),
        "answers": dict(Counter(item for item in outcomes if item is not None)),
        "error_count": sum(code != 200 or outcome == "TOOL_ERROR" for code, outcome in zip(codes, outcomes, strict=True)),
        "peak_worker_mib": round(max(rss) / 2**20, 1),
        "worker_cpu_pct_one_core": round(100 * (process_time() - cpu_started) / elapsed, 1),
    }


def official_projection():
    rows = public_rows()
    observations = [row["observation"] for row in rows if row["observation"]]
    suppressed = [row for row in observations if row["aggregate_suppressed"]]
    hidden = ("applicants", "application_min", "application_max", "application_mean")
    assert all(all(row[key] is None for key in hidden) for row in suppressed)
    return {"listed": len(rows), "observations": len(observations),
            "public_applicants": sum(row["applicants"] is not None for row in observations),
            "suppressed": len(suppressed), "masked_result_fields": len(hidden)}


def compound_checks(chat):
    output = {}
    for credits in (12, 15, 18):
        question = (f"2026-2 경제학부 신촌 내 평점과 졸업요건에 맞게 정확히 {credits}학점 시간표와 마일리지 배분. "
                    "ECO1101 반드시 포함. 금요일 무조건 공강.")
        started = monotonic()
        response = chat(question)
        response.raise_for_status()
        data = response.json()["data"]
        result = data["result"] or {}
        points = result.get("allocations") or {}
        validation = data.get("validation") or {}
        if points:
            assert sum(points.values()) == result["allocated_mileage"] and not validation["violations"]
        output[credits] = {
            "ms": round((monotonic() - started) * 1000, 2), "answer": data["answer_status"],
            "validation": validation.get("violations"), "section_count": len(points),
            "tools": {item["tool"]: item["status"] for item in data["trace"]["tasks"]},
            **{field: result.get(field) for field in (
                "mileage_budget", "maximum_feasible_usage", "allocated_mileage", "unavoidable_remaining_mileage",
                "avoidable_remaining_mileage", "validation_status", "solver_status",
            )},
        }
    return output


def sustained(operations, seconds, process):
    started = monotonic()
    samples, initial = [], process.memory_info().rss
    while monotonic() - started < seconds:
        call = operations[len(samples) % len(operations)]
        samples.append(measured(call, process))
        sleep(0.4)
    elapsed = monotonic() - started
    return distribution([row[0] for row in samples]) | {
        "seconds": round(elapsed, 1),
        "http_errors": sum(row[1] != 200 for row in samples),
        "tool_errors": sum(row[2] == "TOOL_ERROR" for row in samples),
        "rss_start_mib": round(initial / 2**20, 1),
        "rss_peak_mib": round(max(row[3] for row in samples) / 2**20, 1),
        "rss_final_mib": round(process.memory_info().rss / 2**20, 1),
    }


def run(duration, *, full_mix=False):
    settings = status(DEV_DIR, DEV_ID)
    os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"],
                      ACADEMIC_EMBEDDING_DIR="missing-for-benchmark-lexical-only")
    local = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    creds = {"email": f"rem16-benchmark-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    account = local.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                            data=creds | {"email_confirm": True})
    try:
        bearer = local.request("POST", "/auth/v1/token?grant_type=password", (200,), data=creds)["access_token"]
        projection = official_projection()
        process = psutil.Process()
        with TestClient(app, headers={"Authorization": f"Bearer {bearer}"}) as client:
            setup = client.post("/v1/student/profiles", json={"admission_year": 2025, "major_type": "single",
                                                             "progression_year": 2, "admission_semester": 1})
            setup.raise_for_status()
            profile = setup.json()["data"]["id"]
            payload = b"term,course_code,course_name,credits,grade,status\n2025-1,ECO1103,Synthetic,3,A0,completed"
            upload = client.post(f"/v1/imports?profile_id={profile}", content=payload,
                                 headers={"Content-Type": "text/csv"})
            upload.raise_for_status()
            draft = upload.json()["data"]
            client.post(f"/v1/imports/{draft['id']}/confirm",
                        json={"records": draft["preview"]["records"]}).raise_for_status()

            def chat(text):
                return client.post("/v1/agent/chat", json={"message": text, "profile_id": profile})

            calls = {label: (lambda question=question: chat(question)) for label, question in CASES.items()}
            def light():
                return client.get("/v1/catalog/courses/ECO1101")
            def freshman():
                return client.post("/v1/student/first-year-strategy/preview", json={
                    "settings": {"term": "2026-2", "minimum": 12, "target": 12, "maximum": 12,
                                 "required": ["ECO1101"]},
                    "admission_year": 2026, "admission_semester": 1, "progression_year": 1, "entry": "continuing",
                })
            for call in (light, *calls.values()):
                call().raise_for_status()
            single = {key: series([operation] * (20 if key in {"timetable", "joint"} else 50), 1, process)
                      for key, operation in (("catalogue", light), *calls.items())}
            concurrency = {f"light/{count}": series([light] * (count * 2), count, process)
                           for count in (1, 2, 5, 10, 20, 30, 50)}
            for workers in (1, 2, 5):
                concurrency[f"heavy/{workers}"] = series([calls["joint"]] * (workers * 2), workers, process)
                concurrency[f"mixed/{workers}"] = series([light, light, calls["joint"]] * workers, workers, process)
            composite = compound_checks(chat)
            workloads = [light, light, calls["credit"], calls["joint"]]
            if full_mix:
                workloads = [light, calls["credit"], calls["graduation"], calls["timetable"], freshman,
                             calls["joint"], calls["registration"]]
                single["freshman"] = series([freshman] * 12, 1, process)
            stable = sustained(workloads, duration, process) if duration else None
        return {"projection": projection, "single": single, "concurrency": concurrency,
                "composite": composite, "sustained": stable}
    finally:
        local.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sustained-seconds", type=int, choices=(0, 300), default=300)
    parser.add_argument("--full-mix", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.sustained_seconds, full_mix=args.full_mix), ensure_ascii=False, indent=2))
