"""Verify the locked FINAL 06.5 environment without external model access."""

import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from fastapi.testclient import TestClient
from openai import APIError
from ortools.sat.python import cp_model
from PIL import Image
from playwright.sync_api import sync_playwright
from pydantic import BaseModel

from apps.api.academic_context import credit_for
from apps.api.agent_intents import analyze_request
from apps.api.integrated_agent import plan_workflow
from apps.api.main import app
from apps.api.mileage_strategy_routes import preview as mileage_preview
from apps.api.personal_roadmap import personal_roadmap
from apps.api.personal_timetable_routes import preview as timetable_preview


def diagnose():
    expected = Path(os.environ["UV_PROJECT_ENVIRONMENT"]).resolve()
    if Path(sys.prefix).resolve() != expected or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use the dedicated FINAL 06.5 Python 3.12 environment")
    imports = [
        APIError,
        Image.open,
        sync_playwright,
        BaseModel,
        credit_for,
        analyze_request,
        plan_workflow,
        personal_roadmap,
        timetable_preview,
        mileage_preview,
    ]
    assert all(callable(item) for item in imports)
    picture = Image.new("RGB", (2, 2))
    assert len(picture.tobytes()) == 12
    check = cp_model.CpModel()
    a = check.new_bool_var("a")
    b = check.new_bool_var("b")
    check.add(a + b == 1)
    solver = cp_model.CpSolver()
    assert (
        solver.solve(check) == cp_model.OPTIMAL
        and solver.value(a) + solver.value(b) == 1
    )
    optimize = cp_model.CpModel()
    x = optimize.new_int_var(0, 10, "x")
    optimize.add(2 * x <= 20)
    optimize.maximize(x)
    assert solver.solve(optimize) == cp_model.OPTIMAL and solver.value(x) == 10
    optimize.add(x >= 11)
    assert solver.solve(optimize) == cp_model.INFEASIBLE
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert (
        client.post("/v1/agent/chat", json={"message": "내 GPA 알려줘"}).status_code
        == 401
    )
    packages = (
        "openai",
        "ortools",
        "pillow",
        "fastapi",
        "pydantic",
        "uvicorn",
        "pytest",
        "playwright",
    )
    return {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "uv": subprocess.check_output(["uv", "--version"], text=True).strip(),
        "imports": {name: version(name) for name in packages},
        "cp_sat": {
            "feasible": "OPTIMAL",
            "objective": 10,
            "contradiction": "INFEASIBLE",
        },
        "api_health": 200,
        "anonymous_agent": 401,
        "external_calls": 0,
    }


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2))
