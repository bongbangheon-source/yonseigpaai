"""Structured external-provider contracts verified with an injected mock transport."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock

OPERATIONS = {"schedule", "graduation", "roadmap", "credit", "credit_goal", "mileage_strategy", "freshman",
              "recommendation", "rules", "registration", "course", "capacity"}


@dataclass(frozen=True)
class Limits:
    input_tokens: int
    output_tokens: int
    daily_calls: int
    concurrency: int
    monthly_micros: int
    input_micros_per_token: int
    output_micros_per_token: int

    def __post_init__(self):
        if (not 1 <= self.input_tokens <= 4096 or not 16 <= self.output_tokens <= 512
                or min(self.daily_calls, self.concurrency, self.monthly_micros,
                       self.input_micros_per_token, self.output_micros_per_token) < 1):
            raise ValueError("explicit_positive_limits_required")

    def price(self, inputs, outputs):
        return inputs * self.input_micros_per_token + outputs * self.output_micros_per_token


class MockExternalProvider:
    """Contract adapter with a process-local ledger and no built-in network transport."""

    def __init__(self, service, model, key, limits, *, transport, timeout):
        if (service not in {"openai", "gemini"} or not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", model)
                or not key or not 1 <= timeout <= 30):
            raise ValueError("invalid_provider_settings")
        self.service, self.model, self.key = service, model, key
        self.limits, self.transport, self.timeout = limits, transport, timeout
        self._lock = Lock()
        self._daily, self._monthly, self._active = Counter(), Counter(), set()

    def _request(self, text, schema):
        if self.service == "openai":
            return ("https://api.openai.com/v1/responses", {"Authorization": f"Bearer {self.key}"},
                    {"model": self.model, "store": False, "input": text, "max_output_tokens": self.limits.output_tokens,
                     "text": {"format": {"type": "json_schema", "name": "choice", "schema": schema, "strict": True}}})
        return (f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                {"x-goog-api-key": self.key},
                {"contents": [{"parts": [{"text": text}]}], "generationConfig": {"responseMimeType": "application/json",
                  "responseJsonSchema": schema, "maxOutputTokens": self.limits.output_tokens}})

    def _decode(self, result):
        if self.service == "openai":
            if result["status"] != "completed":
                raise ValueError("provider_incomplete")
            parts = [item for row in result["output"] if row["type"] == "message" for item in row["content"]]
            [part] = [row["text"] for row in parts if row["type"] == "output_text"]
            usage = result["usage"]
            return part, usage["input_tokens"], usage["output_tokens"]
        [candidate] = result["candidates"]
        if candidate["finishReason"] != "STOP":
            raise ValueError("provider_incomplete")
        [part] = candidate["content"]["parts"]
        usage = result["usageMetadata"]
        return part["text"], usage["promptTokenCount"], usage["totalTokenCount"] - usage["promptTokenCount"]

    def choose(self, owner, options):
        if len(options) < 2 or not set(options) <= OPERATIONS or len(options) != len(set(options)):
            return None
        choices = {str(i): name for i, name in enumerate(options)}
        text = "Choose a supported academic operation from " + json.dumps(choices, separators=(",", ":"))
        schema = {"type": "object", "properties": {"choice": {"type": "string", "enum": list(choices)}},
                  "required": ["choice"], "additionalProperties": False}
        request = self._request(text, schema)
        if len(json.dumps(request[2], separators=(",", ":")).encode()) > self.limits.input_tokens:
            return None
        today = datetime.now(UTC).date()
        day, month = (owner, today), (today.year, today.month)
        maximum = self.limits.price(self.limits.input_tokens, self.limits.output_tokens)
        pending = (owner, options)
        with self._lock:
            if (pending in self._active or len(self._active) >= self.limits.concurrency
                    or self._daily[day] >= self.limits.daily_calls
                    or self._monthly[month] + maximum > self.limits.monthly_micros):
                return None
            self._daily[day] += 1
            self._monthly[month] += maximum
            self._active.add(pending)
        charged = maximum
        try:
            raw, inputs, outputs = self._decode(self.transport(*request, self.timeout))
            if type(inputs) is not int or type(outputs) is not int or min(inputs, outputs) < 0:
                return None
            charged = self.limits.price(inputs, outputs)
            if inputs > self.limits.input_tokens or outputs > self.limits.output_tokens:
                return None
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"choice"} or data["choice"] not in choices:
                return None
            return choices[data["choice"]], inputs, outputs
        except (OSError, RuntimeError, ValueError, TypeError, KeyError):
            return None
        finally:
            with self._lock:
                self._active.remove(pending)
                self._monthly[month] += charged - maximum
