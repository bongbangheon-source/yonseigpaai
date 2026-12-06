"""Verify the connected academic workflow on one authenticated synthetic account."""

import json
from decimal import Decimal
from pathlib import Path
from sys import argv

from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_final04b_counseling import setup_student


def run():
    steps = {}
    with synthetic_student(False) as (client, _):
        profile = setup_student(client)
        prefix = f"/v1/student/profiles/{profile}"

        def call(label, method, route, **options):
            response = client.request(method, route, **options)
            if not response.is_success:
                raise RuntimeError((label, response.status_code, response.json().get("error")))
            steps[label] = response.status_code
            return response.json()["data"]

        before = call("graduation_and_gpa", "GET", prefix + "/roadmaps/current")
        assert Decimal(before["credits"]["earned"]) == 3
        assert Decimal(before["credits"]["gpa"]) == 4
        settings = {"target_term": "2027-1", "terms": [{"term": "2026-2", "cap": "6"}, {"term": "2027-1", "cap": "6"}]}
        plan = call("roadmap", "POST", prefix + "/roadmaps/preview", json=settings)
        assert plan["alternatives"] and plan["alternatives"][0]["independent_audit"]["status"] == "unmet"
        selected = plan["alternatives"][0]
        saved = call("save", "POST", prefix + "/roadmaps", json={
            "confirmation": True, "plan_id": selected["id"], "settings": plan["settings"],
            "selection": selected.get("selection"),
        })
        saved_id = saved["id"]
        fixed = call("linked_timetable", "POST", prefix + "/timetables/preview", json={
            "term": "2026-2", "roadmap_id": saved_id, "maximum": "6",
        })
        assert fixed["roadmap_linked"] and fixed["roadmap_id"] == saved_id
        outcome = call("mileage_counseling", "POST", "/v1/agent/chat", json={
            "profile_id": profile, "message": "2026-2 재학생 마일리지 수강신청 전략. ECO1104 필수, 금요일 공강으로 최대 6학점",
        })
        assert "generate_mileage_strategy" in outcome["tool_calls"] and outcome["provider"]["external_calls"] == 0
        call("registration_change", "PUT", prefix + "/registration-facts",
             json={"term": "2026-2", "academic_status": "leave"})
        stored = call("stale_detection", "GET", prefix + "/roadmaps")
        assert stored[0]["needs_revalidation"]
        reviewed = call("revalidate", "POST", f"{prefix}/roadmaps/{saved_id}/revalidate")
        assert reviewed["needs_revalidation"]
        fresh = call("recalculate", "POST", prefix + "/roadmaps/preview", json=settings)
        assert fresh["term_limits"]["2026-2"]["effective"] == "0"
        assert fresh["profile_version"] != plan["profile_version"]
        return {"steps": steps, "saved_audit_after_change": reviewed["status"],
                "new_roadmap_status": fresh["status"], "external_calls": 0}


if __name__ == "__main__":
    Path(argv[1]).write_text(json.dumps(run(), indent=2), encoding="utf-8")
