"""Verify F0–F7 using dated local official schedules and synthetic scenarios."""

import json
import os
from secrets import token_urlsafe
from uuid import uuid4

from fastapi.testclient import TestClient

from apps.api.freshman_evaluation import simulate_orders
from apps.api.main import app
from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status


def run():
    settings = status(DEV_DIR, DEV_ID)
    os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"])
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    credentials = {"email": f"first-year-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=credentials | {"email_confirm": True})
    try:
        bearer = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=credentials)["access_token"]
        with TestClient(app, headers={"Authorization": f"Bearer {bearer}"}) as client:
            return verify(client)
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


def verify(client):
    path = "/v1/student/first-year-strategy/preview"
    output = {}
    for term, entry, required, targets in (("2026-1", "first_entry", ["ECO1103"], (12, 15, 18)),
                                           ("2026-2", "continuing", ["ECO1101"], (12, 15, 18))):
        for target in targets:
            query = {"settings": {"term": term, "minimum": 6, "target": target, "maximum": target,
                                   "required": required}, "progression_year": 1,
                     "admission_year": 2026, "admission_semester": 1, "entry": entry}
            response = client.post(path, json=query)
            response.raise_for_status()
            plan = response.json()["data"]
            assert plan["success_probability"] is None and not plan["advanced"]["available"]
            timetable = plan["primary_timetable"]
            assert timetable and not timetable["violations"]
            sections = timetable["sections"]
            ids = {row["id"] for row in sections}
            actions = plan["ordered_registration_actions"]
            action_ids = {row["section"]["id"] for row in actions}
            assert ids == action_ids
            assert all(state["status"] in {"VERIFIED", "CONDITIONAL"} for state in plan["eligibility"]
                       if state["id"] in ids)
            assert abs(sum(float(row["credits"]) for row in sections) - float(plan["planned_credits"])) < .001
            assert all(action["freshman_quota"] is None for action in actions)
            assert all(action["competition"]["section"] is None or action["competition"]["section"]["term"] < term
                       for action in actions)
            assert all(not {item["section"]["id"] for item in action["alternatives"]} & ids for action in actions)
            output[f"{term}/{target}"] = {
                "planned_credits": plan["planned_credits"], "candidate_count": len(ids),
                "distinct_orders": len({tuple(order) for order in plan["policy_order_comparison"].values()}),
                "milliseconds": plan["request_processing_ms"], "stages_ms": plan["performance"],
                "simulation": {count: simulate_orders(actions, plan["policy_order_comparison"], held_credits=0,
                                                       target=target, repetitions=count, seed=512)
                               for count in (100, 1000, 5000)},
            }
    return output


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
