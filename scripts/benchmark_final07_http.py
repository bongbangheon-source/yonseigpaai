"""Run a fixed synthetic workload against a loopback Uvicorn worker and dedicated Supabase."""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from decimal import Decimal
from math import ceil
from pathlib import Path
from secrets import token_urlsafe
from threading import Barrier, Event
from time import monotonic, perf_counter
from uuid import uuid4

import httpx2 as httpx
import psutil

from scripts.check_phase03_http import LocalApi
from scripts.evaluate_final04b_counseling import setup_student
from scripts.final065_supabase import environment, settings
from scripts.local_supabase import ROOT

LEVELS = (1, 5, 10, 20, 50)
MIX = ("academic", "roadmap", "audit", "catalog", "timetable", "gpa", "refine", "rules", "academic", "roadmap",
       "audit", "catalog", "workspace", "gpa", "refine", "timetable", "audit", "rules", "academic", "roadmap")
SIMPLE_READS = {"academic", "audit", "catalog", "gpa", "rules", "workspace"}
ROADMAP = {"terms": [{"term": term, "cap": 18} for term in ("2026-2", "2027-1", "2027-2")],
           "required": ["ECO1003"], "target_term": "2027-2"}


@dataclass
class Student:
    client: httpx.Client
    profile: str
    roadmap: str
    base: dict
    active_revision: int
    save_payload: dict
    refresh_token: str

    @property
    def prefix(self):
        return f"/v1/student/profiles/{self.profile}"


def decoded(response, expected):
    payload = response.json()
    assert response.status_code == expected, (response.status_code, payload.get("code"))
    return payload["data"]


def new_student(stack, api, admin, origin):
    credentials = {"email": f"f07load-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    user = api.request("POST", "/auth/v1/admin/users", (200, 201), data={**credentials, "email_confirm": True}, bearer=admin)
    stack.callback(api.request, "DELETE", f"/auth/v1/admin/users/{user['id']}", (200, 204), bearer=admin)
    session = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=credentials)
    client = stack.enter_context(httpx.Client(base_url=origin, timeout=40,
                                            headers={"Authorization": f"Bearer {session['access_token']}"}))
    profile = setup_student(client)
    base = f"/v1/student/profiles/{profile}/roadmaps"
    preview = decoded(client.post(base + "/preview", json=ROADMAP), 200)
    picked = preview["alternatives"][0]
    assert preview["validation_result"]["status"] == "PASSED"
    save = {"confirmation": True, "settings": preview["settings"], "plan_id": picked["id"],
            "selection": picked["selection"], "request_id": str(uuid4())}
    saved = decoded(client.post(base, json=save), 201)
    active = decoded(client.post(f"{base}/{saved['id']}/activate", json={
        "confirmation": True, "expected_revision": 0, "allow_partial": True,
    }), 200)
    return Student(client, profile, saved["id"], preview["settings"], active["revision"], save, session["refresh_token"])


def renew(api, student):
    session = api.request("POST", "/auth/v1/token?grant_type=refresh_token", (200,),
                          data={"refresh_token": student.refresh_token})
    student.client.headers["Authorization"] = f"Bearer {session['access_token']}"
    student.refresh_token = session["refresh_token"]


def invoke(student, operation):
    client, prefix = student.client, student.prefix
    roadmap = f"{prefix}/roadmaps"
    if operation == "academic":
        return client.get("/v1/student/snapshot", params={"profile_id": student.profile})
    if operation == "gpa":
        return client.post("/v1/credits/goal", json={"profile_id": student.profile, "target_gpa": 4, "additional_credits": 12})
    if operation == "audit":
        return client.get(roadmap + "/current")
    if operation == "catalog":
        return client.get("/v1/catalog/sections", params={"term": "2026-2", "q": "ECO", "limit": 40})
    if operation == "rules":
        return client.post("/v1/agent/chat", json={"profile_id": student.profile,
                           "message": "2025학번 경제학 부전공 필요 학점", "request_id": str(uuid4())})
    if operation == "roadmap":
        return client.post(roadmap + "/preview", json=student.base)
    if operation == "refine":
        return client.post(f"{roadmap}/{student.roadmap}/refine", json={
            "changes": {"credits": {"desired": "15"}}, "request_id": str(uuid4()),
        })
    if operation == "timetable":
        return client.post(f"{prefix}/timetables/preview", json={"term": "2026-2", "required": ["ECO1101"],
                                                                   "target": 3, "maximum": 3})
    if operation == "save":
        return client.post(roadmap, json=student.save_payload)
    return client.get(roadmap + "/workspace")


def evaluate(student, operation, response):
    content = response.json()
    code = content.get("code")
    if response.status_code in {429, 503} and code in {"rate_limited", "roadmap_search_busy"}:
        return "policy_rejection", code
    if response.status_code not in {200, 201}:
        return "http_error", code
    data = content["data"]
    if operation == "academic":
        valid = len(data["courses"]) == 1 and data["courses"][0]["course_code"] == "ECO1103"
    elif operation == "gpa":
        valid = Decimal(data["current_gpa"]) == 4 and Decimal(data["required_average"]) == 4
    elif operation == "audit":
        valid = data["profile_id"] == student.profile and Decimal(data["credits"]["earned"]) == 3 and data["audit"]["status"] != "met"
    elif operation == "roadmap":
        valid = data.get("validation_result", {}).get("status") == "PASSED" and data["profile_id"] == student.profile
    elif operation == "refine":
        valid = (data["active_roadmap_id"] == student.roadmap and bool(data.get("preview"))
                 and all(Decimal(row["desired"]) == 15 for row in data["preview"]["settings"]["terms"]))
    elif operation == "timetable":
        valid = bool(data["sections"]) and not data["violations"]
    elif operation == "rules":
        valid = bool(data["citations"]) and not data["llm_called"] and not data["provider"].get("external_calls", 0)
    elif operation == "catalog":
        valid = bool(data["items"]) and all(row["status"] == "open" for row in data["items"])
    elif operation == "save":
        valid = data["id"] == student.roadmap
    else:
        valid = data["active_roadmap_id"] == student.roadmap and data["revision"] == student.active_revision
    return ("ok" if valid else "contract_error"), code


def quantiles(values):
    values = sorted(values)
    return {f"p{p}_ms": round(values[ceil(len(values) * p / 100) - 1], 2)
            for p in (50, 95, 99)} if values else {}


def db_container(project):
    completed = subprocess.run(["docker", "ps", "--filter", f"name=supabase-{project}-database-", "--format", "{{.Names}}"],
                               text=True, capture_output=True, check=True, timeout=15)
    names = [name for name in completed.stdout.splitlines()
             if re.fullmatch(rf"supabase-{re.escape(project)}-database-[a-f0-9]+", name)]
    container, = names
    return container


def database_sample(container):
    query = ("select count(*), count(*) filter (where state='active'), "
             "count(*) filter (where wait_event_type in ('Lock','LWLock')) from pg_stat_activity")
    completed = subprocess.run(["docker", "exec", container, "psql", "-X", "-U", "postgres", "-Atc",
                               query],
                               text=True, capture_output=True, check=True, timeout=8)
    return list(map(int, completed.stdout.strip().split("|")))


def sample_resources(process, container, stopped):
    output = []
    observed = {}
    began = monotonic()
    while not stopped.wait(5):
        active = [process, *process.children(recursive=True)]
        now = monotonic()
        cpu, rss, threads = 0, 0, 0
        for child in active:
            try:
                times = child.cpu_times()
                total = times.user + times.system
                cpu += total - observed.get(child.pid, total)
                observed[child.pid] = total
                rss += child.memory_info().rss
                threads += child.num_threads()
            except psutil.NoSuchProcess:
                continue
        output.append({"cpu_pct": round(cpu * 100 / (now - began), 2), "rss_bytes": rss,
                       "python_processes": len(active), "api_threads": threads,
                       "db_connections_active_locked": database_sample(container)})
        began = now
    return output


def trial(students, duration, repeat, process, container):
    deadline = monotonic() + duration
    barrier = Barrier(len(students), timeout=20)
    done = Event()

    def worker(index, student):
        barrier.wait()
        observations = []
        offset = (index + repeat) % len(MIX)
        count = 0
        while monotonic() < deadline or count < len(MIX):
            choice = MIX[(count + offset) % len(MIX)]
            operation = "save" if choice == "workspace" and count >= len(MIX) and count // len(MIX) % 2 else choice
            began = perf_counter()
            queue_ms = None
            try:
                response = invoke(student, operation)
                elapsed_ms = (perf_counter() - began) * 1000
                outcome, code = evaluate(student, operation, response)
                if outcome == "ok" and operation in {"roadmap", "refine"}:
                    queue_ms = response.json()["data"].get("request_metrics_ms", {}).get("solver_wait")
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
                outcome, code = ("timeout" if isinstance(error, httpx.TimeoutException) else "client_error"), type(error).__name__
                elapsed_ms = (perf_counter() - began) * 1000
            observations.append((operation, elapsed_ms, outcome, code, queue_ms))
            count += 1
        return observations

    began = monotonic()
    with ThreadPoolExecutor(max_workers=len(students) + 1) as pool:
        telemetry = pool.submit(sample_resources, process, container, done)
        waiting = [pool.submit(worker, index, student) for index, student in enumerate(students)]
        try:
            samples = [item for future in waiting for item in future.result()]
        finally:
            done.set()
        resources = telemetry.result()
    elapsed = monotonic() - began
    counts = Counter(outcome for _, _, outcome, _, _ in samples)
    recovery = {}
    if len(students) == 50:
        for operation in ("academic", "roadmap", "workspace"):
            began = perf_counter()
            try:
                outcome, _ = evaluate(students[0], operation, invoke(students[0], operation))
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                outcome = "request_unavailable"
            recovery[operation] = {"outcome": outcome, "elapsed_ms": round((perf_counter() - began) * 1000, 2)}
    peer_errors = 0
    for index, student in enumerate(students):
        current = student.client.get(student.prefix + "/roadmaps/workspace")
        if evaluate(student, "workspace", current)[0] != "ok":
            peer_errors += 1
        if len(students) > 1:
            peer = students[(index + 1) % len(students)]
            if student.client.get(peer.prefix + "/roadmaps/current").status_code != 404:
                peer_errors += 1
    return {"users": len(students), "repeat": repeat, "seconds": round(elapsed, 2), "requests": len(samples),
            "requests_per_second": round(len(samples) / elapsed, 2), "outcomes": dict(counts), "isolation_or_state_errors": peer_errors,
            "codes": dict(Counter(f"{outcome}:{code}" for _, _, outcome, code, _ in samples if outcome != "ok")),
            "http": quantiles([ms for _, ms, _, _, _ in samples]),
            "simple_reads": quantiles([ms for name, ms, _, _, _ in samples if name in SIMPLE_READS]),
            "overload_recovery": recovery,
            "solver_wait": quantiles([ms for _, _, _, _, ms in samples if ms is not None]),
            "by_operation": {operation: quantiles([ms for name, ms, _, _, _ in samples if name == operation])
                             for operation in sorted({name for name, _, _, _, _ in samples})},
            "outcomes_by_operation": {
                operation: dict(Counter(outcome for name, _, outcome, _, _ in samples if name == operation))
                for operation in sorted({name for name, _, _, _, _ in samples})
            }, "resources": resources}


def write_result(path, result):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true", help="One bounded diagnostic, ineligible for the release gate")
    parser.add_argument("--diagnostic-users", type=int, choices=LEVELS, default=1)
    parser.add_argument("--stack-suffix", default="f07load")
    parser.add_argument("--resume-product-commit", help="Reuse a prior measurement commit with unchanged product and lock files")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import server, unused_port

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with environment("dev", suffix=args.stack_suffix) as (workdir, project):
        config = settings(workdir, project)
        admin = config["SERVICE_ROLE_KEY"]
        container = db_container(project)
        port = unused_port()
        origin = f"http://127.0.0.1:{port}"
        environ = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_"))}
        environ.update(STUDENT_SUPABASE_URL=config["API_URL"], STUDENT_SUPABASE_PUBLISHABLE_KEY=config["PUBLISHABLE_KEY"],
                       STUDENT_ROADMAP_SERVICE_KEY=admin, LLM_MODE="BASIC", ENABLE_EXTERNAL_AI_PROCESSING="false")
        manifest = ROOT / "MANIFEST.json"
        commit = (json.loads(manifest.read_bytes())["product_commit"] if manifest.is_file()
                  else subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10).strip())
        if args.resume_product_commit:
            original = args.resume_product_commit
            if (manifest.is_file() or args.smoke or not args.output.is_file()
                    or not re.fullmatch(r"[0-9a-f]{40}", original)):
                raise SystemExit("Resume requires an existing sustained result and its full measurement commit")
            unchanged = subprocess.run(
                ["git", "diff", "--quiet", original, "--", "apps", "supabase", "pyproject.toml", "uv.lock"],
                cwd=ROOT, check=False, timeout=20,
            )
            if unchanged.returncode:
                raise SystemExit("The product, DB setup or dependency locks differ from the measurement commit")
            commit = original
        result = {"mode": "smoke" if args.smoke else "full", "commit": commit, "complete": False, "runs": [],
            "hardware": {"logical_cpus": psutil.cpu_count(), "memory_bytes": psutil.virtual_memory().total},
            "contract": {"levels": LEVELS, "rounds": 3, "small_seconds": 30, "large_seconds": 600, "mix": MIX,
                         "simple_reads": sorted(SIMPLE_READS)}}
        if args.output.is_file():
            previous = json.loads(args.output.read_bytes())
            keys = ("mode", "commit", "hardware", "contract")
            if any(previous[key] != json.loads(json.dumps(result[key])) for key in keys) or args.smoke:
                raise SystemExit("Use a new path for a different measurement or diagnostic")
            if previous["complete"]:
                print("All workload rounds already recorded")
                return
            result = previous
        completed = {(entry["users"], entry["repeat"]) for entry in result["runs"]}
        write_result(args.output, result)
        with ExitStack() as stack:
            child = stack.enter_context(server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                                                "--port", str(port)], cwd=ROOT, url=origin + "/health", env=environ))
            api = LocalApi(config)
            process = psutil.Process(child.pid)
            students = [new_student(stack, api, admin, origin) for _ in range(args.diagnostic_users if args.smoke else max(LEVELS))]
            for level in ((args.diagnostic_users,) if args.smoke else LEVELS):
                for repeat in range(1, 2 if args.smoke else 4):
                    if (level, repeat) in completed:
                        continue
                    cohort = students[:level]
                    for student in cohort:
                        renew(api, student)
                    result["runs"].append(trial(cohort, 1 if args.smoke else 600 if level >= 20 else 30,
                                                repeat, process, container))
                    write_result(args.output, result)
                    print(f"HTTP load {level} users, run {repeat}, {result['runs'][-1]['outcomes']}", flush=True)
        result["complete"] = True
        write_result(args.output, result)


if __name__ == "__main__":
    main()
