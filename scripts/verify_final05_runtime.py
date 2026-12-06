"""Exercise the actual owned roadmap API against the loopback development catalogue."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from sys import argv
from time import perf_counter
from uuid import uuid4

from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_final04b_counseling import setup_student


def run():
    steps, timings = {}, {}
    with synthetic_student(False) as (client, _), synthetic_student(False) as (peer, _):
        path = f"/v1/student/profiles/{setup_student(client)}/roadmaps"
        peer_path = f"/v1/student/profiles/{setup_student(peer)}/roadmaps"

        def step(label, method, endpoint, status=200, *, actor=client, data=None):
            started = perf_counter()
            reply = actor.request(method, endpoint, json=data)
            timings[label] = round((perf_counter() - started) * 1000, 1)
            assert reply.status_code == status, (label, reply.status_code)
            steps[label] = status
            return reply.json().get("data")

        def selection(snapshot, **lineage):
            choice = snapshot["best_available_plan"]
            assert choice and snapshot["validation_result"]["status"] == "PASSED"
            return {"confirmation": True, "settings": snapshot["settings"],
                    "plan_id": choice["id"], "selection": choice["selection"], **lineage}

        def active(row, prior, revision, label, status=200):
            return step(label, "POST", f"{path}/{row['id']}/activate", status, data={
                "confirmation": True, "allow_partial": True, "expected_revision": revision,
                "expected_plan": prior["id"] if prior else None,
            })

        initial = step("initial", "POST", path + "/preview", data={
            "target_term": "2027-2", "terms": [{"term": "2027-1", "cap": "18"}, {"term": "2027-2", "cap": "18"}],
            "required": ["ECO1003"],
        })
        assert initial["execution_mode"] == "INITIAL_PLAN" and len(initial["alternatives"]) == 1
        assert all(not job["stage"].startswith("alternative") for job in initial["metrics"]["search_attempts"])
        body = selection(initial, request_id=str(uuid4()))
        v1 = step("save_base", "POST", path, 201, data=body)
        assert v1["version_number"] == 1
        retry = step("deduplicate_save", "POST", path, 201, data=body)
        assert retry["id"] == v1["id"]
        assert step("save_not_activation", "GET", path + "/workspace")["active"] is None
        assert active(v1, None, 0, "choose_base")["revision"] == 1

        location = next(term["term"] for term in initial["best_available_plan"]["terms"]
                        if any(course["code"] == "ECO1003" for course in term["courses"]))
        turns = [{"message": "매 학기 15학점 정도"}, {"message": "마지막 학기 부담 줄이기"},
                 {"message": "계절학기 제외"}, {"changes": {"fixed_terms": {"ECO1003": location}}}]
        proposal = step("accumulate", "POST", path + f"/{v1['id']}/refine", data={
            **turns[-1], "prior_turns": turns[:-1], "request_id": str(uuid4()),
        })
        assert proposal["active_roadmap_id"] == v1["id"] and proposal["comparison"] is not None
        preview = proposal["preview"]
        assert preview["settings"]["fixed_terms"] == {"ECO1003": location}
        assert preview["settings"]["light_final_term"] and preview["settings"]["seasonal_policy"] == "exclude"
        assert all(row["desired"] == "15" for row in preview["settings"]["terms"])
        assert preview["settings"]["required"] == ["ECO1003"]
        v2 = step("save_alternative", "POST", path, 201,
                  data=selection(preview, parent_id=v1["id"], request_id=proposal["request_id"]))
        assert v2["version_number"] == 2 and v2["parent_id"] == v1["id"]
        assert step("keep_base_after_save", "GET", path + "/workspace")["active"]["id"] == v1["id"]
        step("compare", "GET", path + f"/{v1['id']}/compare/{v2['id']}")
        active(v2, None, 0, "reject_stale_choice", 409)
        assert active(v2, v1, 1, "choose_alternative")["revision"] == 2
        assert active(v1, v2, 2, "restore_base")["revision"] == 3

        failed = step("conflicting_request", "POST", path + f"/{v1['id']}/refine",
                      data={"message": "ECO1003 제외"})
        assert failed["status"] == "INPUT_CONFLICT" and failed["preview"] is None
        assert step("preserve_after_failure", "GET", path + "/workspace")["active"]["id"] == v1["id"]
        step("peer_read_denied", "GET", path + "/workspace", 404, actor=peer)
        step("peer_select_denied", "POST", peer_path + f"/{v1['id']}/activate", 404, actor=peer,
             data={"confirmation": True, "expected_revision": 0})
        owner_profile = path.split("/")[-2]
        session = step("BASIC_session", "POST", "/v1/agent/sessions", 201, data={"profile_id": owner_profile})
        chat = step("BASIC_refine", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "session_id": session["id"], "request_id": str(uuid4()),
            "message": "로드맵을 매 학기 15학점 정도로 변경",
        })
        assert chat["provider"]["external_calls"] == 0 and "refine_roadmap" in chat["tool_calls"]
        followup = step("BASIC_followup", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "session_id": session["id"], "request_id": str(uuid4()),
            "message": "마지막 학기는 부담 줄이기",
        })
        assert followup["provider"]["external_calls"] == 0
        chat_preview = followup["result"]["preview"]
        assert chat_preview["best_available_plan"] and chat_preview["settings"]["light_final_term"]
        assert all(row["desired"] == "15" for row in chat_preview["settings"]["terms"])
        summary = step("BASIC_compare", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "message": "로드맵 V1과 V2 비교",
        })
        assert summary["provider"]["external_calls"] == 0 and "compare_roadmaps" in summary["tool_calls"]
        settings = step("BASIC_conditions", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "session_id": session["id"], "request_id": str(uuid4()),
            "message": "현재 로드맵 조건을 보여 줘",
        })
        assert "get_roadmap_conditions" in settings["tool_calls"]
        assert all(row.get("desired") is None for row in settings["result"]["conditions"]["terms"])
        more = step("BASIC_seasonal_negative", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "session_id": session["id"], "request_id": str(uuid4()),
            "message": "계절학기 안듣고 싶다",
        })
        assert more["result"]["preview"]["settings"]["seasonal_policy"] == "exclude"
        undone = step("BASIC_undo", "POST", "/v1/agent/chat", data={
            "profile_id": owner_profile, "session_id": session["id"], "request_id": str(uuid4()),
            "message": "방금 추가한 조건만 취소해 줘",
        })
        assert undone["result"]["preview"]["settings"].get("seasonal_policy") is None
        assert all(row["desired"] == "15" for row in undone["result"]["preview"]["settings"]["terms"])
        assert step("BASIC_read_only", "GET", path + "/workspace")["active"]["id"] == v1["id"]
        conditions_added = {"message": "금요일 공강, 금융 과목 선호, 최대 16학점"}
        expanded = step("add_conditions", "POST", path + f"/{v1['id']}/refine", data=conditions_added)
        expanded_settings = expanded["preview"]["settings"]
        assert expanded_settings["excluded_weekdays"] == [4] and expanded_settings["interests"] == ["finance"]
        assert all(row["cap"] == "16" for row in expanded_settings["terms"])
        reduced = step("release_and_replace", "POST", path + f"/{v1['id']}/refine", data={
            "prior_turns": [conditions_added],
            "message": "금요일 공강 해제, 금융 선호 취소, 최대 18학점",
        })
        reduced_settings = reduced["preview"]["settings"]
        assert reduced_settings.get("excluded_weekdays", []) == [] and reduced_settings.get("interests", []) == []
        assert all(row["cap"] == "18" for row in reduced_settings["terms"])
        assert reduced_settings["required"] == ["ECO1003"] and reduced["active_roadmap_id"] == v1["id"]

        def choose_from_revision(row):
            outcome = client.post(f"{path}/{row['id']}/activate", json={
                "confirmation": True, "allow_partial": True, "expected_revision": 3, "expected_plan": v1["id"],
            })
            return outcome.status_code, outcome.json().get("code")

        with ThreadPoolExecutor(max_workers=2) as executor:
            diagnostics = list(executor.map(choose_from_revision, (v1, v2)))
        outcomes = sorted(status for status, _ in diagnostics)
        assert outcomes == [200, 409], diagnostics
        steps["simultaneous_owner_choices"] = outcomes
        assert step("one_revision_advanced", "GET", path + "/workspace")["revision"] == 4
    return {"source": "synthetic_local_supabase", "steps": steps, "elapsed_ms": timings, "external_calls": 0}


if __name__ == "__main__":
    Path(argv[1]).write_text(json.dumps(run(), indent=2), encoding="utf-8")
