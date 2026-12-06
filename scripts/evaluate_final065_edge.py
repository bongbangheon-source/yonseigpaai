"""Record forty distinct local Edge journeys and compare responses to rendered values."""

import argparse
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from scripts.evaluate_final04b_counseling import setup_student
from scripts.evaluate_final065_api import account, activate
from scripts.final065_supabase import environment, settings

ROOT = Path(__file__).resolve().parents[1]


def sign_in(page, origin, credentials):
    page.goto(origin + "/study", wait_until="domcontentloaded")
    page.get_by_label("이메일", exact=True).fill(credentials["email"])
    page.get_by_label("비밀번호", exact=True).fill(credentials["password"])
    page.get_by_role("button", name="로그인", exact=True).click()
    expect(page.get_by_role("button", name="로그아웃", exact=True)).to_be_visible(
        timeout=12000
    )


def chat(page, text):
    form = page.get_by_role("form", name="학사 도우미")
    form.get_by_label("질문").fill(text)
    with page.expect_response(
        lambda r: r.url.endswith("/agent/chat"), timeout=30000
    ) as exchange:
        form.get_by_role("button", name="질문하기").click()
    response = exchange.value
    assert response.status == 200, response.status
    data = response.json()["data"]
    article = form.get_by_role("article").last
    expect(article.get_by_text(text, exact=True)).to_be_visible()
    return data, article


def browser_cases():
    corpus = {
        "credits": [
            ("내 확정 GPA를 알려 줘", "credit"),
            ("학기별 GPA를 보여 줘", "term_credit"),
            ("내 졸업까지 남은 학점", "graduation"),
            ("내 GPA와 졸업까지 남은 학점", "graduation"),
            ("현재 수강 내역만 보여 줄래", "student_records"),
        ],
        "evidence": [
            ("2025학번 경제학부 부전공 공식 이수학점 기준", "rules"),
            ("2026학번 경제학부 부전공 공식 이수 기준 학점", "rules"),
            ("2025학번 경제학부 부전공 공식 학사 규정 학점 알려줘", "rules"),
            ("2026-2 ECO1101 개설과목 검색", "course"),
            ("2026-2 경제학 전공선택 금융 과목 추천해 줘", "recommendation"),
        ],
        "roadmap": [
            ("2026-2부터 2027-2까지 졸업 로드맵. ECO1101 필수.", "roadmap"),
            ("2026-2부터 2027-1까지 졸업 로드맵. ECO1104 포함.", "roadmap"),
            ("2026-2부터 2028-1까지 졸업 로드맵. ECO2101 필수.", "roadmap"),
            ("2026-2부터 2028-2까지 졸업 로드맵. ECO3104 필수.", "roadmap"),
            ("2026-2부터 2027-2까지 졸업 로드맵. ECO4104 필수.", "roadmap"),
        ],
        "dialogue": [
            ("2026-2 12학점 시간표 정리. ECO1101 필수.", "timetable"),
            ("금요일 공강으로 시간표를 다시 짜 줘.", "timetable"),
            ("금요일 공강을 목요일 공강으로 바꿔. 시간표.", "timetable"),
            ("목요일 공강 해제 후 시간표를 다시.", "timetable"),
            ("2026-2 6학점 시간표, ECO1104만 필수.", "timetable"),
            ("2026-2 최대 9학점 시간표, 금요일 공강.", "timetable"),
            ("현재 로드맵 조건을 보여 줘.", "roadmap_conditions"),
            ("활성 로드맵 수정. 화요일 공강.", "roadmap_refine"),
        ],
        "saved": [
            ("현재 활성 로드맵을 보여 줘.", "roadmap_current"),
            ("기존 로드맵의 현재 조건 알려줘.", "roadmap_conditions"),
            ("기존 로드맵과 대안을 비교해 줘.", "roadmap_compare"),
            ("활성 로드맵에서 목요일 공강으로 수정.", "roadmap_refine"),
            ("이전 로드맵을 선택하고 싶어.", "roadmap_choose"),
        ],
        "enrollment": [
            ("2026-1 6학점 시간표. ECO1101을 꼭 넣어.", "timetable"),
            (
                "2026-2 활성 로드맵에서 시간표와 수강신청 전략을 짜 줘.",
                "mileage_strategy",
            ),
            ("2026-2 마일리지 배분. ECO1101 8점 고정.", "mileage_strategy"),
            ("2027-2 9학점 시간표. ECO2101을 꼭 포함.", "timetable"),
        ],
        "recovery": [
            ("2026-2 금요일 공강을 원하지 않아. 시간표 짜 줘.", "timetable"),
            ("2026-2 시간표 최소 18학점으로, 최대 9학점.", "timetable"),
            ("2029-1 시간표를 만들어 줘.", "timetable"),
            ("2026-2 시간표에 ECO1101을 필수로 넣고 ECO1101을 제외해.", "timetable"),
        ],
    }
    return corpus


def check_reply(category, data, article, intent):
    assert data["primary_intent"] == intent, (data["primary_intent"], intent)
    result = data.get("result") or {}
    if isinstance(result, dict) and intent == "credit":
        assert Decimal(result["gpa"]) == 4 and Decimal(result["earned"]) == 3
        expect(article.get_by_text(re.compile(r"GPA 4(?:\.0+)?"))).to_be_visible()
    elif intent == "term_credit":
        amount = Decimal(result["by_term"]["2025-1"]["gpa"])
        assert amount == 4
        expect(article.get_by_role("rowheader", name="2025-1")).to_be_visible()
    elif intent == "graduation":
        assert Decimal(result["credits"]["earned"]) == 3
        expect(article.get_by_text(re.compile(r"\d{4}학번\s*·\s*취득\s+3(?:\.0+)?학점")).first).to_be_visible()
    elif intent == "rules":
        assert any("21" in citation["fact"] for citation in data["citations"])
        expect(article.get_by_text("21학점", exact=False).first).to_be_visible()
    elif (
        intent in {"roadmap", "roadmap_refine", "timetable", "mileage_strategy"}
        and category != "recovery"
    ):
        assert data.get("validation") is not None or data["workflow_status"] in {
            "PARTIAL",
            "AWAITING_OFFICIAL_CATALOGUE",
            "NEEDS_CLARIFICATION",
            "INFEASIBLE",
        }
        if isinstance(result, dict) and result.get("best_available_plan"):
            assert (
                len(result["alternatives"]) == 1
                and result["validation_result"]["status"] == "PASSED"
            )
        elif isinstance(result, dict) and result.get("term") and result.get("sections"):
            sections = result["sections"]
            rows = sections.values() if isinstance(sections, dict) else sections
            assert all(isinstance(row, dict) and row.get("status") != "cancelled" for row in rows)
    elif category == "recovery":
        assert data["workflow_status"] in {
            "NEEDS_CLARIFICATION",
            "AWAITING_OFFICIAL_CATALOGUE",
            "INFEASIBLE",
            "PARTIAL",
        }
        if data["workflow_status"] == "NEEDS_CLARIFICATION":
            assert not data["executed_tools"]
    if data.get("answer"):
        expect(article.get_by_text(data["answer"], exact=False).first).to_be_visible()


def run(config, output, channel):
    # Existing test helper manages child processes and leaves local listeners used by the user intact.
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import server, unused_port

    results = []
    with account(config) as (owner, _token, credentials):
        profile = setup_student(owner)
        base = activate(owner, profile)
        back, front = (
            f"http://127.0.0.1:{unused_port()}",
            f"http://127.0.0.1:{unused_port()}",
        )
        web = Path(os.getenv("FINAL065_WEB_DIR", str(ROOT / "apps/web"))).resolve()
        web_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("OPENAI_", "STUDENT_SUPABASE_"))
            and k
            not in {"AI_LEDGER_SERVICE_KEY", "STUDENT_ROADMAP_SERVICE_KEY", "APP_ENV"}
        }
        web_env.update(
            STUDENT_API_ORIGIN=back, NEXT_TELEMETRY_DISABLED="1", LLM_MODE="BASIC"
        )
        env = web_env | {
            "STUDENT_SUPABASE_URL": config["API_URL"],
            "STUDENT_SUPABASE_PUBLISHABLE_KEY": config["PUBLISHABLE_KEY"],
            "STUDENT_ROADMAP_SERVICE_KEY": config["SERVICE_ROLE_KEY"],
            "ENABLE_EXTERNAL_AI_PROCESSING": "false",
        }
        node = ["node", "node_modules/next/dist/bin/next"]
        subprocess.run([*node, "build"], cwd=web, env=web_env, check=True, timeout=180)
        with (
            server(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "apps.api.main:app",
                    "--port",
                    back.rsplit(":", 1)[1],
                ],
                cwd=ROOT,
                url=back + "/health",
                env=env,
            ),
            server(
                [
                    *node,
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    front.rsplit(":", 1)[1],
                ],
                cwd=web,
                url=front + "/health",
                env=web_env,
            ),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(channel=channel)
            for name, grade in (
                ("pass", "P"),
                ("graded", "A0"),
                ("in_progress", ""),
                ("low_credit", "B0"),
            ):
                context = browser.new_context()
                try:
                    page = context.new_page()
                    sign_in(page, front, credentials)
                    upload = page.get_by_role("region", name="학사자료 업로드")
                    status = "in_progress" if not grade else "completed"
                    credits = 1 if name == "low_credit" else 3
                    raw = f"term,course_code,course_name,credits,grade,status\n2026-1,SYN1001,Synthetic,{credits},{grade},{status}\n"
                    upload.get_by_label("파일").set_input_files(
                        {
                            "name": f"{name}.csv",
                            "mimeType": "text/csv",
                            "buffer": raw.encode(),
                        }
                    )
                    with page.expect_response(
                        lambda r: "/v1/imports" in r.url and r.request.method == "POST"
                    ) as draft:
                        upload.get_by_role("button", name="검토본 만들기").click()
                    data = draft.value.json()["data"]
                    original = data["preview"]["records"][0]
                    assert (
                        original["course_code"] == "SYN1001"
                        and Decimal(original["credits"]) == credits
                    )
                    result = {
                        "id": f"F065-EDGE-login-{name}",
                        "passed": True,
                        "http": draft.value.status,
                    }
                except (
                    AssertionError,
                    KeyError,
                    RuntimeError,
                    PlaywrightError,
                ) as error:
                    result = {
                        "id": f"F065-EDGE-login-{name}",
                        "passed": False,
                        "reason": type(error).__name__,
                    }
                finally:
                    context.close()
                results.append(result)
                print(result, flush=True)
            for category, cases in browser_cases().items():
                context = browser.new_context()
                try:
                    page = context.new_page()
                    sign_in(page, front, credentials)
                    for i, (question, intent) in enumerate(cases, 1):
                        result = {"id": f"F065-EDGE-{category}-{i:02}"}
                        try:
                            data, article = chat(page, question)
                            result.update(
                                intent=data.get("primary_intent"),
                                workflow=data.get("workflow_status"),
                            )
                            check_reply(category, data, article, intent)
                            result["passed"] = True
                            if category == "credits" and i == 2:
                                article.screenshot(
                                    path=output.parent / "edge-synthetic-gpa.png",
                                    timeout=5000,
                                )
                        except (
                            AssertionError,
                            KeyError,
                            RuntimeError,
                            PlaywrightError,
                        ) as error:
                            result.update(passed=False, reason=type(error).__name__)
                        results.append(result)
                        print(result, flush=True)
                finally:
                    context.close()
            browser.close()
        assert owner.get(base + "/workspace").json()["data"]["revision"] == 1
    assert len(results) == 40
    output.write_text(
        json.dumps(
            {
                "evidence": "Edge+Next+loopback HTTP+isolated Supabase",
                "scenarios": results,
                "passed": sum(r["passed"] for r in results),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with environment("dev") as (workdir, project):
        run(settings(workdir, project), args.output, args.channel)


if __name__ == "__main__":
    main()
