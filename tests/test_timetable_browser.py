"""Verify the actual timetable through the browser and isolated synthetic accounts."""

import os
import re
import sys
from secrets import token_urlsafe
from time import perf_counter
from uuid import uuid4

import pytest
from test_study_browser import build_browser_web, isolated_web, server, unused_port

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status


@pytest.mark.skipif(not os.getenv("TIMETABLE_BROWSER"), reason="requires the populated loopback development catalogue")
def test_official_timetable_browser():
    from playwright.sync_api import expect, sync_playwright

    env = app_environment()
    dev = status(DEV_DIR, DEV_ID)
    assert env["STUDENT_SUPABASE_URL"] == dev["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == dev["PUBLISHABLE_KEY"]
    api, admin = LocalApi(dev), dev["SERVICE_ROLE_KEY"]
    (institution,) = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    accounts = []
    try:
        for _ in range(2):
            login = {"email": f"timetable-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
            user = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                               data={**login, "email_confirm": True})
            accounts.append(user["id"])
            token = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=login)["access_token"]
            api.request("POST", PROFILES, (201,), bearer=token,
                        data={"user_id": user["id"], "university_id": institution["id"],
                              "admission_year": 2025, "major_type": "single"})
            (profile,) = api.request("GET", f"{PROFILES}?select=id", (200,), bearer=token)
            if len(accounts) == 1:
                owner, owner_token, credentials = profile["id"], token, login
        peer, peer_token = profile["id"], token
        backend, web = unused_port(), unused_port()
        while backend == web:
            web = unused_port()
        api_origin, origin = f"http://127.0.0.1:{backend}", f"http://127.0.0.1:{web}"
        web_root = isolated_web()
        web_env = {**os.environ, "STUDENT_API_ORIGIN": api_origin, "NEXT_TELEMETRY_DISABLED": "1"}
        next_app = ["node", "node_modules/next/dist/bin/next"]
        build_browser_web(next_app, directory=web_root, environment=web_env)
        with (
            server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", str(backend)],
                   cwd=ROOT, url=f"{api_origin}/health", env=env),
            server([*next_app, "start", "--hostname", "127.0.0.1", "--port", str(web)],
                   cwd=web_root, url=f"{origin}/health", env=web_env),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(channel=os.environ["TIMETABLE_BROWSER"], headless=True)
            try:
                page = browser.new_page()
                page.goto(f"{origin}/study")
                page.get_by_label("이메일").fill(credentials["email"])
                page.get_by_label("비밀번호").fill(credentials["password"])
                page.get_by_role("button", name="로그인", exact=True).click()
                panel = page.locator("#personal-timetable")
                expect(panel.get_by_role("heading", name="개인 시간표")).to_be_visible()
                with page.expect_response(lambda result: "/timetables/candidates?term=2026-2" in result.url) as candidates:
                    panel.get_by_role("button", name="공식 분반 조회").click()
                assert candidates.value.status == 200, candidates.value.json().get("code")
                assert candidates.value.json()["data"]["sections"]
                panel.get_by_label("과목·교수 검색").fill("ECO1101")
                division = panel.get_by_role("button", name=re.compile(r"^ECO1101-\d\d-\d\d "))
                expect(division.first).to_be_visible()
                assert division.count() > 1
                division.first.click()
                panel.get_by_label("고정", exact=True).check()
                panel.get_by_label("필수 과목").fill("ECO1101")
                panel.get_by_label("희망 학점").fill("3")
                panel.get_by_label("최대 학점").fill("3")

                with page.expect_response(lambda result: result.url.endswith("/timetables/preview")) as initial:
                    panel.get_by_role("button", name="재최적화").click()
                assert initial.value.status == 200
                rendered_start = perf_counter()
                generated = initial.value.json()["data"]
                assert not generated["violations"] and generated["status"] == "CONDITIONAL_TIMETABLE"
                expect(panel.get_by_text("조건부 시간표", exact=True)).to_be_visible()
                grid = panel.get_by_label("주간 시간표")
                expect(grid).to_be_visible()
                (picked,) = generated["sections"]
                section_label = f"ECO1101-{picked['section']}"
                expect(grid.get_by_text(section_label, exact=False).first).to_be_visible()
                if picked["rooms"]:
                    expect(grid.get_by_text(", ".join(picked["rooms"]), exact=False).first).to_be_visible()
                print(f"timetable_http_ms={generated['request_processing_ms']} "
                      f"response_to_render_ms={1000 * (perf_counter() - rendered_start):.1f}")

                panel.get_by_label("고정", exact=True).uncheck()
                division.filter(has_not_text=section_label).first.click()
                with page.expect_response(lambda result: result.url.endswith("/timetables/validate")) as edited:
                    panel.get_by_role("button", name="선택 분반 검증").click()
                assert edited.value.status == 200
                checked = edited.value.json()["data"]
                assert checked["selected_ids"] != generated["selected_ids"] and not checked["violations"]
                panel.get_by_label("고정", exact=True).check()
                with page.expect_response(lambda result: result.url.endswith("/timetables/preview")) as revised:
                    panel.get_by_role("button", name="재최적화").click()
                assert revised.value.json()["data"]["selected_ids"] == checked["selected_ids"]
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="선택 시간표 저장").click()
                expect(panel.get_by_text("시간표를 저장했습니다.")).to_be_visible()

                (saved,) = api.request("GET", "/rest/v1/student_timetables?select=id", (200,), bearer=owner_token)
                assert api.request("GET", "/rest/v1/student_timetables?select=id", (200,), bearer=peer_token) == []
                paths = f"{api_origin}/v1/student/profiles"
                external = page.request.post(f"{paths}/{peer}/timetables/{saved['id']}/revalidate",
                                             headers={"Authorization": f"Bearer {peer_token}"})
                assert external.status == 404
                assert page.request.get(f"{paths}/{owner}/timetables").status == 401
                bad = page.request.post(f"{paths}/{owner}/timetables/preview",
                                        headers={"Authorization": f"Bearer {owner_token}"},
                                        data={"term": "2026-2", "required": [f"ECO{index:04}" for index in range(25)]})
                assert bad.status == 422
                api.request("PATCH", f"{PROFILES}?id=eq.{owner}", (200, 204), bearer=owner_token,
                            data={"admission_type": "regular"})
                panel.get_by_role("button", name="저장 시간표 조회").click()
                expect(panel.get_by_text("재검증 필요", exact=False)).to_be_visible()
                panel.get_by_role("button", name="시간표 재검증").click()
                expect(grid).to_be_visible()
                expect(panel.get_by_label("최대 학점")).to_have_value("3")
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="시간표 삭제").click()
                expect(panel.get_by_role("button", name="시간표 삭제")).to_have_count(0)

                panel.get_by_label("시간표 학기").fill("2027-1")
                panel.get_by_role("button", name="공식 분반 조회").click()
                expect(panel.get_by_text("공식 개설자료 대기", exact=True)).to_be_visible()
                panel.get_by_role("button", name="시간표 생성").click()
                expect(panel.get_by_text("공식 개설자료 대기", exact=True)).to_have_count(2)
                expect(grid).to_have_count(0)

                strategy = page.locator("#freshman-strategy")
                strategy.get_by_text("신청 전략 만들기", exact=True).click()
                strategy.get_by_label("전략 최소 학점").fill("6")
                strategy.get_by_label("전략 희망 학점").fill("6")
                strategy.get_by_label("전략 최대 학점").fill("6")
                strategy.get_by_label("전략 필수 학정번호").fill("ECO1101 STA1002")
                with page.expect_response(lambda result: result.url.endswith("/first-year-strategy/preview")) as planned:
                    strategy.get_by_role("button", name="신청 순서 계산", exact=True).click()
                assert planned.value.status == 200
                render_started = perf_counter()
                first = planned.value.json()["data"]
                expect(strategy.get_by_role("list", name="권장 신청 순서")).to_be_visible()
                print(f"freshman_request_ms={first['request_processing_ms']} "
                      f"response_to_render_ms={1000 * (perf_counter() - render_started):.1f}")
                assert first["validation_status"] == "CONDITIONAL_STRATEGY"
                assert first["success_probability"] is None and first["advanced"]["available"] is False
                assert first["planned_credits"] == "6.0"
                ids = set(first["primary_timetable"]["selected_ids"])
                assert set(first["policy_order_comparison"]) == {f"F{i}" for i in range(8)}
                assert all(set(order) == ids for order in first["policy_order_comparison"].values())
                strategy.get_by_text("전략별 순서 비교", exact=True).click()
                expect(strategy.get_by_role("listitem").filter(has_text="경쟁 불확실성 우선형")).to_be_visible()
                strategy.get_by_label("신청 계획 이름").fill("합성 신입생 계획")
                page.once("dialog", lambda dialog: dialog.accept())
                strategy.get_by_role("button", name="신입생 계획 저장").click()
                expect(strategy.get_by_text("신입생 신청 계획을 저장했습니다.")).to_be_visible()
                freshman_path = f"{paths}/{owner}/first-year-strategy"
                auth = {"Authorization": f"Bearer {owner_token}"}
                other = {"Authorization": f"Bearer {peer_token}"}
                listed = page.request.get(freshman_path, headers=auth)
                item, = listed.json()["data"]
                item_path = f"{freshman_path}/{item['id']}"
                assert page.request.get(item_path).status == 401
                assert page.request.get(item_path, headers=other).status == 404
                assert page.request.delete(item_path, headers=other).status == 404
                rename = {"name": "수정한 합성 계획", "revision": item["updated_at"]}
                assert page.request.patch(item_path, headers=other, data=rename).status == 404
                assert page.request.patch(item_path, headers=auth, data=rename).status == 200
                assert page.request.patch(item_path, headers=auth, data=rename).status == 409
                assert page.request.post(f"{item_path}/revalidate", headers=auth).status == 200
                assert page.request.delete(item_path, headers=auth).status == 200
                hold = next(item for item in first["ordered_registration_actions"] if item["section"]["course_code"] == "ECO1101")
                fail = next(item for item in first["ordered_registration_actions"] if item["section"]["course_code"] == "STA1002")
                assert fail["alternatives"]
                strategy.get_by_label(f"신청 상태 {hold['order']}번").select_option("SUCCESS")
                strategy.get_by_label(f"신청 상태 {fail['order']}번").select_option("FAILED")
                strategy.locator('select[name="strategy"]').select_option("F11")
                with page.expect_response(lambda result: result.url.endswith("/first-year-strategy/preview")) as recovery:
                    strategy.get_by_role("button", name="신청 순서 다시 계산").click()
                second = recovery.value.json()["data"]
                assert second["strategy_type"] == "F11" and second["dynamic_search"]["version"]
                expect(strategy.get_by_text("목표까지 3", exact=False)).to_be_visible()

                print(f"freshman_recovery_ms={second['request_processing_ms']}")
                assert hold["section"]["id"] in second["primary_timetable"]["selected_ids"]
                assert fail["section"]["id"] not in second["primary_timetable"]["selected_ids"]
                assert not second["primary_timetable"]["violations"] and second["stored"] is False
                expect(strategy.get_by_role("list", name="권장 신청 순서")).to_be_visible()

                args = {"settings": {"term": "2026-2", "maximum": "18", "target": "6"}, "progression_year": 1}
                endpoint = f"{paths}/{owner}/first-year-strategy/preview"
                assert page.request.post(endpoint, data=args).status == 401
                assert page.request.post(endpoint, data=args, headers={"Authorization": f"Bearer {peer_token}"}).status == 404
                initial = page.request.post(f"{api_origin}/v1/student/first-year-strategy/preview", data={
                    **args, "admission_year": 2026, "entry": "continuing"}, headers={"Authorization": f"Bearer {owner_token}"})
                assert initial.status == 200 and initial.json()["data"]["profile_source"] == "declared_initial_profile"
                verified_flows = {tuple(second["primary_timetable"]["selected_ids"])}
                profile_settings = {"term": "2026-2", "minimum": "6", "maximum": "12", "target": "6",
                                    "required": ["ECO1101", "STA1002"]}
                alternatives = [item["section"]["id"] for item in fail["alternatives"]]
                for index, mode in enumerate(("F6", "F7", "F8", "F9", "F10", "F11", "F9", "F10", "F11", "F8")):
                    unavailable = [fail["section"]["id"]] if index < 6 else alternatives[:1]
                    payload = {"settings": profile_settings | {"previous_sections": sorted(ids)},
                               "progression_year": 1, "entry": "continuing", "strategy": mode,
                               "successful_sections": [hold["section"]["id"]], "failed_sections": unavailable}
                    observed = page.request.post(endpoint, data=payload, headers=auth)
                    assert observed.status == 200
                    regenerated = observed.json()["data"]
                    checked = regenerated["primary_timetable"]
                    assert checked and not checked["violations"] and float(checked["credits"]) <= 12
                    assert hold["section"]["id"] in checked["selected_ids"]
                    assert not set(unavailable).intersection(checked["selected_ids"])
                    assert regenerated["strategy_type"] == mode
                    verified_flows.add((mode, tuple(unavailable), tuple(checked["selected_ids"])))
                reported = page.request.post(endpoint, headers=auth, data={
                    "settings": profile_settings, "progression_year": 1, "entry": "continuing", "strategy": "F11",
                    "successful_sections": [hold["section"]["id"]], "closed_sections": [fail["section"]["id"]],
                })
                assert reported.status == 200
                reported_data = reported.json()["data"]
                assert reported_data["reported_closed_sections"] == [fail["section"]["id"]]
                assert reported_data["failed_sections"] == []
                assert fail["section"]["id"] not in reported_data["primary_timetable"]["selected_ids"]
                assert hold["section"]["id"] in reported_data["primary_timetable"]["selected_ids"]

                strategy.get_by_label("신청 계획 이름").fill("합성 F11 신청 계획")
                page.once("dialog", lambda dialog: dialog.accept())
                strategy.get_by_role("button", name="신입생 계획 저장").click()
                expect(strategy.get_by_text("신입생 신청 계획을 저장했습니다.")).to_be_visible()
                selected_plan, = page.request.get(freshman_path, headers=auth).json()["data"]
                assert selected_plan["settings"]["strategy"] == "F11"
                assert page.request.post(f"{freshman_path}/{selected_plan['id']}/revalidate", headers=auth).status == 200
                assert page.request.get(f"{freshman_path}/{selected_plan['id']}", headers=other).status == 404

                assert len(verified_flows) >= 10
                print(f"freshman_verified_recovery_flows={len(verified_flows)}")


                mileage = page.get_by_role("region", name="재학생 마일리지 배분")
                mileage.get_by_text("마일리지 배분 계획 만들기").click()
                mileage.get_by_label("마일리지 신청 학년").select_option("2")
                mileage.get_by_label("소속 미등록 시 상경대학으로 적용").check()
                for bounds in ("목표", "최소", "최대"):
                    mileage.get_by_label(f"마일리지 {bounds} 학점").fill("6")
                mileage.get_by_label("배분 필수 학정번호").fill("ECO1101 STA1002")
                with page.expect_response(lambda result: result.url.endswith("/mileage-strategy/preview")) as planned:
                    mileage.get_by_role("button", name="마일리지 전략 비교").click()
                assert planned.value.status == 200
                render_started = perf_counter()
                result = planned.value.json()["data"]
                assert result["validation_status"] == "CONDITIONAL"
                assert result["mileage_budget"] == 72 and result["expected_credits"] is None
                assert len(result["strategy_comparison"]) == 6
                assert result["mileage_usage_policy"] == "maximize_under_user_goals"
                assert result["allocated_mileage"] == result["maximum_feasible_usage"] == 24
                assert result["unavoidable_remaining_mileage"] == 48
                assert result["avoidable_remaining_mileage"] == 0
                expect(mileage.get_by_text("공식 총량 72점", exact=False)).to_be_visible()
                print(f"mileage_http_ms={result['request_processing_ms']} "
                      f"response_to_render_ms={1000 * (perf_counter() - render_started):.1f}")
                math = next(item for item in result["allocation_details"] if item["course"] == "ECO1101")
                mileage.get_by_label("ECO1101 배분점", exact=True).fill(str(math["cap"] + 1))
                mileage.get_by_role("button", name="배분 검증", exact=True).click()
                expect(mileage.get_by_text("공식 분반 상한을 초과했습니다.", exact=False)).to_be_visible()
                mileage.get_by_label("ECO1101 배분점", exact=True).fill("7")
                mileage.get_by_label("ECO1101 배분점 고정").check()
                with page.expect_response(lambda result: result.url.endswith("/mileage-strategy/preview")) as locked:
                    mileage.get_by_role("button", name="고정 조건으로 재배분").click()
                selected = locked.value.json()["data"]
                assert selected["allocations"][math["id"]] == 7
                assert selected["allocated_mileage"] == 19 and selected["maximum_feasible_usage"] == 19
                mileage.get_by_role("button", name="배분 검증", exact=True).click()
                expect(mileage.get_by_text("공식 한도 및 시간표 검증 통과", exact=False)).to_be_visible()
                mileage.get_by_role("button", name="검증한 배분 저장").click()
                expect(mileage.get_by_text("마일리지 배분을 저장했습니다.")).to_be_visible()
                mileage.get_by_role("button", name="저장 배분 재검증").click()
                expect(mileage.get_by_text("저장 배분 한도 검증 통과", exact=False)).to_be_visible()
                (strategy_saved,) = api.request("GET", "/rest/v1/student_mileage_strategies?select=id",
                                                  (200,), bearer=owner_token)
                assert api.request("GET", "/rest/v1/student_mileage_strategies?select=id",
                                   (200,), bearer=peer_token) == []
                assert page.request.post(f"{paths}/{owner}/mileage-strategy/{strategy_saved['id']}/revalidate",
                                         headers={"Authorization": f"Bearer {peer_token}"}).status == 404
                assert page.request.get(f"{paths}/{owner}/mileage-strategy").status == 401
                mileage.get_by_role("button", name="저장 배분 삭제").click()
                expect(mileage.get_by_role("button", name="저장 배분 삭제")).to_have_count(0)
                mileage.get_by_label("신청 결과").nth(0).select_option("held")
                mileage.get_by_label("신청 결과").nth(1).select_option("failed")
                with page.expect_response(lambda result: result.url.endswith("/mileage-strategy/recover")) as recovered:
                    mileage.get_by_role("button", name="실패 후 시간표 복구").click()
                revised = recovered.value.json()["data"]
                expect(mileage.get_by_text("수강변경 대체 시간표 · 실제 잔여석 미확인")).to_be_visible()
                assert revised["primary_timetable"]["violations"] == []
                assert set(revised["preserved_sections"]) <= set(revised["primary_timetable"]["selected_ids"])
                assert not set(revised["failed_sections"]) & set(revised["primary_timetable"]["selected_ids"])

                mileage.get_by_role("button", name="고정·최소점 해제").click()
                mileage.get_by_label("배분 전략 유형").select_option("M11")
                with page.expect_response(lambda reply: reply.url.endswith("/mileage-strategy/preview")) as robust_view:
                    mileage.get_by_role("button", name="마일리지 전략 비교").click()
                robust_result = robust_view.value.json()["data"]
                assert robust_result["strategy_type"] == "M11" and robust_result["risk_model_version"]
                assert robust_result["maximum_feasible_usage"] == sum(robust_result["allocations"].values())
                expect(mileage.get_by_text("개인별 실제 배정 확률 미확인", exact=False)).to_be_visible()
                mileage.get_by_role("button", name="배분 검증", exact=True).click()
                expect(mileage.get_by_text("공식 한도 및 시간표 검증 통과", exact=False)).to_be_visible()
                mileage.get_by_role("button", name="검증한 배분 저장").click()
                expect(mileage.get_by_text("마일리지 배분을 저장했습니다.")).to_be_visible()
                path = f"{paths}/{owner}/mileage-strategy"
                saved_robust, = page.request.get(path, headers=auth).json()["data"]
                assert saved_robust["settings"]["strategy"] == "M11"
                assert page.request.post(f"{path}/{saved_robust['id']}/revalidate", headers=auth).status == 200
                assert page.request.post(f"{path}/{saved_robust['id']}/revalidate", headers=other).status == 404

                settings = {"term": "2026-2", "minimum": 6, "target": 6, "maximum": 6,
                            "free_days": [4], "required": ["ECO1101", "STA1002"]}
                request = {"settings": settings, "progression_year": 2, "college": "commerce_economics",
                           "entry": "regular"}
                observed = []
                for mode in ("balanced", "M8", "M9", "M10", "M11", "M12"):
                    for budget in (18, 72):
                        response = page.request.post(f"{path}/preview", headers=auth,
                            data={**request, "strategy": mode, "available_budget": budget})
                        assert response.status == 200
                        plan = response.json()["data"]
                        assert plan["strategy_type"] == mode and plan["mileage_budget"] == budget
                        assert plan["validation_status"] == "CONDITIONAL" and plan["predicted_success_probabilities"] is None
                        assert plan["primary_timetable"]["violations"] == [] and float(plan["planned_credits"]) == 6
                        assert set(plan["hard_constraints"]["free_days"]) == {4}
                        allocations = plan["allocations"]
                        assert sum(allocations.values()) == plan["maximum_feasible_usage"] <= budget
                        assert list(allocations.values()).count(36) <= 1
                        assert all(0 < points <= plan["sections"][key]["cap"] for key, points in allocations.items())
                        observed.append((mode, budget, plan["request_processing_ms"]))
                cap_locks = {key: 36 for key in robust_result["allocations"]}
                dual_full = page.request.post(f"{path}/preview", headers=auth,
                    data={**request, "strategy": "M11", "locks": cap_locks})
                assert dual_full.status == 200
                assert dual_full.json()["data"]["allocations"] == {}
                assert "full_cap_course_limit" in {entry["code"] for entry in dual_full.json()["data"]["violations"]}

                excluded = page.request.post(f"{path}/preview", headers=auth,
                    data={**request, "settings": {**settings, "required": ["ECO4999"]}})
                assert excluded.status == 200 and excluded.json()["data"]["allocations"] == {}
                assert excluded.json()["data"]["validation_status"] == "NO_FEASIBLE_BID"
                blocked = page.request.post(f"{path}/recover", headers=auth,
                    data={"request": request, "successful_sections": revised["preserved_sections"],
                          "closed_sections": revised["failed_sections"]})
                assert blocked.status == 200
                recovered_report = blocked.json()["data"]
                assert recovered_report["recovery_uses_mileage"] is False
                assert set(revised["preserved_sections"]) <= set(recovered_report["primary_timetable"]["selected_ids"])
                print(f"mileage_verified_flows={len(observed)} timings={observed}")

            finally:
                browser.close()
    finally:
        for user in accounts:
            api.request("DELETE", f"/auth/v1/admin/users/{user}", (200, 204), bearer=admin)
