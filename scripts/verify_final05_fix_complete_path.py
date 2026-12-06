"""Verify conditional full graduation from a synthetic import through saved choices."""

import argparse
import csv
import io
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from scripts.evaluate_final01_fix import synthetic_student

FIELDS = ["term", "course_code", "course_name", "credits", "grade", "status", "category", "area"]


def checked(reply, expected):
    document = reply.json()
    assert reply.status_code == expected, (reply.status_code, document.get("code"))
    return document["data"]


def save(client, endpoint, preview, **lineage):
    plan = preview["best_available_plan"]
    assert plan["status"] == "CONDITIONAL_PLAN" and preview["validation_result"]["status"] == "PASSED"
    return checked(client.post(endpoint, json={
        "confirmation": True, "settings": preview["settings"], "plan_id": plan["id"],
        "selection": plan["selection"], **lineage,
    }), 201)


def choose(client, endpoint, saved, revision, before=None):
    return checked(client.post(f"{endpoint}/{saved['id']}/activate", json={
        "confirmation": True, "expected_revision": revision, "expected_plan": before,
    }), 200)


def verify(case):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(case["profile"]["courses"])
    with synthetic_student(False) as (client, _):
        profile = checked(client.post("/v1/student/profiles", json={
            "admission_year": case["profile"]["cohort"], "admission_semester": 1,
            "major_type": "single", "progression_year": 2,
        }), 201)
        profile_id = profile["id"]
        draft = checked(client.post(f"/v1/imports?profile_id={profile_id}",
                                    headers={"Content-Type": "text/csv"},
                                    content=stream.getvalue().encode("utf-8")), 200)
        imported = draft["preview"]["records"]
        assert len(imported) == len(case["profile"]["courses"])
        checked(client.post(f"/v1/imports/{draft['id']}/confirm", json={"records": imported}), 200)
        endpoint = f"/v1/student/profiles/{profile_id}/roadmaps"
        preview = checked(client.post(endpoint + "/preview", json=case["settings"]), 200)
        base = save(client, endpoint, preview)
        first = choose(client, endpoint, base, 0)
        result = checked(client.post(f"{endpoint}/{base['id']}/refine", json={
            "message": "계절학기 안 듣고 싶어, 기존 계획 최대한 유지",
        }), 200)
        assert result["active_roadmap_id"] == base["id"]
        next_plan = save(client, endpoint, result["preview"], parent_id=base["id"], request_id=str(uuid4()))
        choose(client, endpoint, next_plan, 1, base["id"])
        active = checked(client.get(endpoint + "/workspace"), 200)
        assert active["active"]["id"] == next_plan["id"] and active["revision"] == 2

        with patch.dict("os.environ", {"STUDENT_ROADMAP_SERVICE_KEY": ""}):
            paused = client.post(f"{endpoint}/{base['id']}/activate", json={
                "confirmation": True, "expected_revision": 2, "expected_plan": next_plan["id"],
            })
            assert paused.status_code == 503 and paused.json()["code"] == "roadmap_server_write_unconfigured"
            preserved = checked(client.get(endpoint + "/workspace"), 200)
            assert preserved["revision"] == 2 and preserved["active"]["id"] == next_plan["id"]
        restored = choose(client, endpoint, base, 2, next_plan["id"])
        assert restored["revision"] == 3
    return {"scenario": "synthetic conditional full requirements", "base_state": base["validation_state"],
            "refined_state": next_plan["validation_state"], "independent_validation": "PASSED",
            "revisions": [first["revision"], active["revision"], restored["revision"]],
            "write_pause_preserved_history": True, "external_calls": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path, help="Existing synthetic roadmap evaluation JSONL")
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    cases = map(json.loads, args.fixtures.read_text(encoding="utf-8").splitlines())
    case = next(item for item in cases if item["id"] == "2025-2-completed")
    assert case["profile"]["cohort"] == 2025 and case["status"] == "CONDITIONAL_PLAN"
    args.report.write_text(json.dumps(verify(case), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
