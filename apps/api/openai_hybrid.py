"""Consent-gated OpenAI interpretation of a closed academic vocabulary."""

import json
import os
import re
from hashlib import sha256
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

from openai import APIError

from apps.api.student_store import StoreError, StudentStore

MODEL = "gpt-6-luna"
MODELS = {MODEL}
PRICE_VERSION = "2026-12-04"
MAX_INPUT = 2048
MAX_OUTPUT = 128
INTENTS = {"timetable", "roadmap", "mileage_strategy", "freshman", "first_year", "recommendation", "unknown"}
OPERATIONS = {"add", "remove", "replace", "keep", "reset", "confirm", "cancel"}
VOCABULARY = {
    "day": r"[월화수목금토일]요일|[월화수목금토일]공\b", "free_day": r"공강|비워",
    "credits": r"학점", "time": r"오전|오후|야간|교시", "campus": r"신촌|국제캠|송도|캠퍼스",
    "course": r"과목|[A-Z]{3}\d{4}|경제수학|미시|거시|통계",
    "term": r"학기|20\d{2}-[12]", "required": r"필수|꼭|반드시|무조건",
    "preference": r"가급적|가능하면|되도록|선호|부담|균형|널널|여유",
    "keep": r"유지|그대로|두고", "change": r"변경|바꿔|말고|교체",
    "remove": r"해제|취소|없애|풀고|빼 줘|제외", "add": r"추가|포함|넣어|늘려",
    "reference": r"기존|아까|직전|처음|그 과목|그 조건|그 분반",
    "schedule": r"시간표|수업", "mileage": r"마일리지|재배분",
    "degree": r"졸업|로드맵|선수과목", "check": r"확인|검토",
    "comparison": r"비교|대안|장단점|여러\s*계획",
    "distribute_terms": r"여러\s*학기|학기.{0,8}(?:나눠|분산)|나눠.{0,8}(?:담|배치)",
}
PATTERNS = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in VOCABULARY.items()}


def signals(message):
    matches = [(match.start(), key) for key, pattern in PATTERNS.items() for match in pattern.finditer(message)]
    return tuple(key for _, key in sorted(matches)[:36])


def configured_mode():
    return ("HYBRID_OPENAI" if os.getenv("LLM_MODE") == "HYBRID_OPENAI"
            and os.getenv("ENABLE_EXTERNAL_AI_PROCESSING") == "true"
            and os.getenv("OPENAI_BUDGET_SCOPE") in {"production", "final01_test"}
            and os.getenv("OPENAI_MODEL", "gpt-6-luna") in MODELS
            and os.getenv("OPENAI_API_KEY") and os.getenv("AI_LEDGER_SERVICE_KEY") else "BASIC")


def permitted(mode, consent, account, environment=None):
    env = os.environ if environment is None else environment
    if mode != "HYBRID_OPENAI" or not consent or env.get("ENABLE_EXTERNAL_AI_PROCESSING") != "true" or not account:
        return False
    scope = env.get("OPENAI_BUDGET_SCOPE", "")
    if scope == "production":
        return env.get("APP_ENV") == "production"
    origin = urlsplit(env.get("STUDENT_SUPABASE_URL", ""))
    return (scope == "final01_test" and origin.scheme == "http" and origin.hostname == "127.0.0.1"
            and str(account) == env.get("OPENAI_SYNTHETIC_ACCOUNT"))


class CostLedger:
    def __init__(self, scope, key):
        self.scope = scope
        self.store = StudentStore()
        self.store.key = key
        self.authorization = f"Bearer {key}" if key.startswith("eyJ") else None

    def call(self, operation, data):
        return self.store.request("POST", f"/rest/v1/rpc/openai_{operation}", bearer=self.authorization,
                                  data={"budget_scope": self.scope, **data})


class OpenAIProvider:
    def __init__(self, model, ledger, send):
        if model not in MODELS:
            raise ValueError("unpriced_model")
        self.model, self.ledger, self.send = model, ledger, send

    @classmethod
    def run(cls, account, request, projection, intent, operations, *, alternative=None):
        if not permitted("HYBRID_OPENAI", True, account):
            return {"status": "OPENAI_SCOPE_DISABLED", "decision": None, "external_calls": 0}
        key = os.getenv("OPENAI_API_KEY")
        ledger_key = os.getenv("AI_LEDGER_SERVICE_KEY")
        model = os.getenv("OPENAI_MODEL") or "gpt-6-luna"
        if model not in MODELS or not key or not ledger_key or not ledger_key.startswith(("eyJ", "sb_secret_")):
            return {"status": "OPENAI_NOT_CONFIGURED", "decision": None, "external_calls": 0}
        from openai import DefaultHttpxClient, OpenAI

        try:
            ledger = CostLedger(os.environ["OPENAI_BUDGET_SCOPE"], ledger_key)
            with OpenAI(api_key=key, base_url="https://api.openai.com/v1/", max_retries=0, timeout=12,
                        http_client=DefaultHttpxClient(trust_env=False, follow_redirects=False)) as client:
                return cls(model, ledger, client.responses.create).interpret(
                    account, request, projection, intent, operations, alternative=alternative
                )
        except (StoreError, OSError, ValueError):
            return {"status": "OPENAI_CONFIGURATION_UNAVAILABLE", "decision": None, "external_calls": 0}

    def interpret(self, account: UUID, request: UUID, projection, intent, operations, *, alternative=None):
        started = perf_counter()
        meta = {"status": "OPENAI_INPUT_REJECTED", "model": self.model, "decision": None, "external_calls": 0}
        if (not projection or len(projection) > 36 or not set(projection) <= VOCABULARY.keys()
                or intent not in INTENTS or not set(operations) <= OPERATIONS):
            return meta
        data = {"signals": projection, "basic_intent": intent, "edits": operations}
        if alternative == "roadmap" and intent == "timetable":
            data["alternative_intent"] = alternative
            decisions = ["basic", "alternative"]
        elif alternative is not None:
            return meta
        else:
            decisions = ["clarify"] if intent == "unknown" else ["apply", "compare"]
        intent_data = json.dumps(data, separators=(",", ":"))
        schema = {"type": "object", "properties": {
            "decision": {"type": "string", "enum": decisions}},
            "required": ["decision"], "additionalProperties": False}
        instruction = ("Interpret ordered academic signals only. Edit names are verified against local state. "
                       "For a known plan and a verified edit of credits, day, time, campus or course, choose apply. "
                       "Exact values are intentionally hidden and are not a reason to ask. Choose compare for "
                       "stated comparison or degree-planning preference. Clarify only an unnamed target. "
                       "You cannot change conditions or run tools.")
        if alternative:
            instruction = ("Choose between the two validated academic workflows. Choose alternative when "
                           "the overall graduation plan distributes courses over multiple terms, even if "
                           "a timetable is also mentioned. Choose basic for a timetable in a single term. "
                           "Never change constraints or call tools.")
        if len((intent_data + instruction + json.dumps(schema)).encode()) + 512 > MAX_INPUT:
            return meta
        request_data = {"request_key": str(request), "account": str(account)}
        try:
            held = self.ledger.call("reserve", {**request_data,
                "digest": sha256(intent_data.encode()).hexdigest(), "model_id": self.model,
                "price_date": PRICE_VERSION, "max_input": MAX_INPUT, "max_output": MAX_OUTPUT})
        except (StoreError, OSError, ValueError):
            return meta | {"status": "OPENAI_LEDGER_UNAVAILABLE"}
        if held.get("state") != "reserved":
            return meta | {"status": "OPENAI_LEDGER_" + held.get("state", "unavailable").upper()}
        meta.update(status="OPENAI_ERROR", external_calls=1)
        counts = dict.fromkeys(("input_count", "cached_count", "written_count", "output_count", "reasoning_count"))
        try:
            result = self.send(model=self.model, input=intent_data, instructions=instruction,
                               store=False, service_tier="default", reasoning={"effort": "none"},
                               max_output_tokens=MAX_OUTPUT, text={"format": {
                                   "type": "json_schema", "name": "academic_interpretation", "strict": True, "schema": schema}})
            if result.model != self.model:
                raise ValueError("unexpected_billed_model")
            usage = result.usage
            if usage:
                counts.update(input_count=usage.input_tokens, output_count=usage.output_tokens,
                              cached_count=getattr(usage.input_tokens_details, "cached_tokens", 0),
                              written_count=getattr(usage.input_tokens_details, "cache_write_tokens", 0),
                              reasoning_count=getattr(usage.output_tokens_details, "reasoning_tokens", 0))
            if result.status == "completed" and result.output_text:
                try:
                    output = json.loads(result.output_text)
                except ValueError:
                    output = None
                if isinstance(output, dict) and set(output) == {"decision"} and output["decision"] in decisions:
                    meta.update(decision=output["decision"], status="OPENAI_VALIDATED")
                else:
                    meta["status"] = "OPENAI_SCHEMA_REJECTED"
            elif result.status == "incomplete":
                meta["status"] = "OPENAI_INCOMPLETE"
            else:
                meta["status"] = "OPENAI_REFUSAL_OR_EMPTY"
        except (OSError, ValueError, AttributeError, TypeError, RuntimeError):
            meta["status"] = "OPENAI_INVALID_OR_OFFLINE"
        except APIError as exc:  # SDK errors include response and headers, which must stay out of logs.
            code = getattr(exc, "status_code", None)
            if code in {400, 401, 403, 404, 429}:
                error_code = getattr(exc, "code", None)
                meta["status"] = "OPENAI_QUOTA" if error_code == "insufficient_quota" else f"OPENAI_HTTP_{code}"
            elif type(exc).__name__ in {"APIConnectionError", "APITimeoutError"}:
                meta["status"] = "OPENAI_TRANSPORT_UNAVAILABLE"
            else:
                meta["status"] = "OPENAI_ERROR"
        try:
            settlement = self.ledger.call("settle", {**request_data, **counts})
        except (StoreError, OSError, ValueError):
            settlement = {"state": "unavailable"}
        meta["duration_ms"] = round((perf_counter() - started) * 1000, 2)
        if settlement.get("state") != "settled":
            return meta | {"decision": None, "ledger": settlement.get("state"),
                           "cost_nanos": settlement.get("cost_nanos", held.get("reserved_nanos"))}
        return meta | {"cost_nanos": settlement["cost_nanos"], "ledger": "settled", **counts}
