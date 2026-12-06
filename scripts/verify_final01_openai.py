"""Run explicitly approved synthetic OpenAI calls through the persistent local ledger."""

import argparse
import json
import os
from secrets import token_urlsafe
from time import perf_counter
from uuid import UUID, uuid4

from apps.api.integrated_agent import hybrid_interpret, state_operations
from apps.api.openai_hybrid import INTENTS, MODELS, OpenAIProvider, permitted, signals
from scripts.check_phase03_http import LocalApi
from scripts.evaluate_final01_agent import analyze, cases, checks
from scripts.local_supabase import ASSIGNMENT, DEV_DIR, DEV_ID, ROOT, status


def compare_modes(owner):
    suite = list(cases())
    # Exercise simple, compound, and multi-turn plans plus three deterministic controls.
    indices = (4, 5, 21, 23, 30, 31, 11, 15, 45)
    rows = []
    for index in indices:
        case = suite[index]
        start = perf_counter()
        analysis = analyze(case)
        intents, before, after = analysis
        basic_ms = round((perf_counter() - start) * 1000, 3)
        eligible = not intents.needs and intents.primary in INTENTS - {"unknown"}
        model_first = None
        if eligible:
            operations = tuple(change["operation"] for change in state_operations(before, after))
            model_first = OpenAIProvider.run(owner, uuid4(), signals(case.text), intents.primary,
                                             operations or ("keep",))
        hybrid = hybrid_interpret((owner, uuid4()), case.text, intents, before, after)
        rows.append({"index": index, "group": case.group, "basic_ms": basic_ms,
                     "basic_exact": checks(case, analysis)["exact"],
                     "model_first": model_first, "hybrid": hybrid})
        if any(result and result.get("ledger") != "settled" for result in (model_first, hybrid)):
            break
    return {"state": "OBSERVED", "scope": "intent_state_and_provider_contract", "rows": rows}


def run(model, *, count, comparison=False):
    settings = status(DEV_DIR, DEV_ID)
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    env_file = ROOT / ".env"
    key = os.getenv("OPENAI_API_KEY") or next(
        (match[2].strip().strip("\"'") for line in env_file.read_text(encoding="utf-8-sig").splitlines()
         if (match := ASSIGNMENT.match(line)) and match[1] == "OPENAI_API_KEY"), "")
    if not key:
        return {"state": "KEY_MISSING", "outcomes": []}
    credentials = {"email": f"final01-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=credentials | {"email_confirm": True})
    try:
        owner = UUID(account["id"])
        os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                          STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"],
                          OPENAI_BUDGET_SCOPE="final01_test", OPENAI_MODEL=model, OPENAI_API_KEY=key,
                          OPENAI_SYNTHETIC_ACCOUNT=str(owner), ENABLE_EXTERNAL_AI_PROCESSING="true",
                          AI_LEDGER_SERVICE_KEY=admin)
        assert permitted("HYBRID_OPENAI", True, owner)
        if comparison:
            return compare_modes(owner)
        fixtures = (
            ("금요일 공강 유지하고 오전 제한만 해제, 학점 변경.", "timetable", ("keep", "remove", "replace")),
            ("졸업과 선수과목을 바탕으로 학기 부담이 적은 로드맵 비교.", "roadmap", ("keep",)),
            ("기존 학점은 유지하고 캠퍼스 제한만 변경.", "timetable", ("keep", "replace")),
        )
        outcomes = []
        for message, intent, operations in fixtures[:count]:
            result = OpenAIProvider.run(owner, uuid4(), signals(message), intent, operations)
            outcomes.append(result)
            if result.get("status") != "OPENAI_VALIDATED" or result.get("ledger") != "settled":
                break
        return {"state": "OBSERVED", "outcomes": outcomes}
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-synthetic", action="store_true", required=True)
    parser.add_argument("--model", choices=sorted(MODELS), default="gpt-6-luna")
    parser.add_argument("--count", choices=(1, 2, 3), type=int, default=1)
    parser.add_argument("--comparison", action="store_true", help="Run the nine-case mode comparison")
    args = parser.parse_args()
    print(json.dumps(run(args.model, count=args.count, comparison=args.comparison)))
