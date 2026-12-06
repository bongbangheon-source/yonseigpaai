"""A bounded dependency graph for local academic tools and independent checks."""

import json
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from threading import Lock
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.academic_chat import Context
from apps.api.student_store import StoreError

MAX_TASKS = 16
WORKFLOW_SECONDS = 24
FAILED_PREREQUISITES = {"TOOL_ERROR", "TOOL_UNAVAILABLE", "RECORD_UNAVAILABLE", "AUTH_REQUIRED",
                        "PROFILE_REQUIRED", "TERM_REQUIRED", "INPUT_REJECTED", "OUTPUT_INVALID",
                        "RATE_LIMITED", "DEADLINE_REACHED", "CANCELLED", "INCONSISTENT_RESULT"}
READ_RPC = {"/rest/v1/rpc/query_yonsei_catalogue", "/rest/v1/rpc/query_yonsei_mileage",
            "/rest/v1/rpc/query_yonsei_mileage_batch", "/rest/v1/rpc/query_yonsei_capacity",
            "/rest/v1/rpc/search_academic_knowledge", "/rest/v1/rpc/approved_review_evidence",
            "/rest/v1/rpc/yonsei_course_equivalences", "/rest/v1/rpc/yonsei_curriculum_for_codes"}


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Annotated[str, Field(pattern=r"^[a-z][a-z_]{0,49}$")]
    tool: Annotated[str, Field(pattern=r"^[a-z][a-z_]{0,69}$")]
    dependencies: tuple[str, ...] = Field(default=(), max_length=8)


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str = Field(pattern=r"^[a-z_]{1,32}$")
    term: str | None = Field(None, pattern=r"^20\d{2}-[12]$")


class ToolOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern=r"^[A-Za-z_]{1,80}$")
    response: dict | None = None
    value: dict | None = None
    context: Context | None = None


@dataclass(frozen=True)
class Tool:
    handler: object
    description: str
    scope: Literal["session", "public", "profile", "declared_or_profile"]
    effect: Literal["read", "preview", "validate"] = "read"
    parallel: bool = False
    version: str = "1"
    requires_term: bool = False

    def metadata(self, name):
        return {"name": name, "description": self.description, "scope": self.scope, "authentication": True,
                "effect": self.effect, "parallel_read": self.parallel, "version": self.version,
                "requires_term": self.requires_term, "input_schema": ToolInput.model_json_schema(),
                "output_schema": ToolOutput.model_json_schema(), "deadline_policy": "stop_new_tasks_on_deadline",
                "errors": ["INPUT_INVALID", "RECORD_UNAVAILABLE", "TOOL_ERROR", "DEPENDENCY_FAILED", "CANCELLED"],
                "state_change": False, "confirmation_required": False,
                "prerequisites": "validated_dependency_graph",
                "freshness": "request_scoped_inputs_and_source_versions",
                "verification": "typed_output_and_existing_academic_engine",
                "sources": "existing_authenticated_engine_and_official_evidence"}


class RequestReads:
    """Coalesce identical reads for this authenticated turn, never across users or turns."""

    def __init__(self, store, bearer):
        self.store, self.bearer = store, bearer
        self.lock = Lock()
        self.entries = {}
        self.requests = self.hits = 0

    def request(self, method, path, *, bearer=None, data=None):
        cacheable = (method == "GET" or method == "POST" and path in READ_RPC) and bearer in {None, self.bearer}
        if not cacheable:
            return self.store.request(method, path, bearer=bearer, data=data)
        key = method, path, bearer is not None, json.dumps(data, sort_keys=True, ensure_ascii=True)
        with self.lock:
            hit = key in self.entries
            entry = self.entries.setdefault(key, Future())
            if hit:
                self.hits += 1
            else:
                self.requests += 1
        if not hit:
            try:
                entry.set_result(self.store.request(method, path, bearer=bearer, data=data))
            except Exception as exc:  # noqa: BLE001 - relay every error to coalesced readers
                entry.set_exception(exc)
                with self.lock:
                    self.entries.pop(key, None)
        return deepcopy(entry.result())


def ordered_layers(tasks):
    by_id = {task.id: task for task in tasks}
    if len(by_id) != len(tasks) or len(tasks) > MAX_TASKS:
        raise ValueError("invalid_task_count_or_duplicate")
    if any(set(task.dependencies) - by_id.keys() or len(set(task.dependencies)) != len(task.dependencies)
           for task in tasks):
        raise ValueError("invalid_task_dependency")
    remaining, ready, layers = list(tasks), set(), []
    while remaining:
        wave = [task for task in remaining if ready.issuperset(task.dependencies)]
        if not wave:
            raise ValueError("cyclic_task_dependency")
        layers.append(wave)
        ready.update(task.id for task in wave)
        remaining = [task for task in remaining if task.id not in ready]
    return layers


def _elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def execute(tasks, registry, session, *, parallel=True, deadline=None, cancelled=None):
    layers = ordered_layers(tasks)
    if any(task.tool not in registry for task in tasks):
        raise ValueError("unregistered_tool")
    expires = deadline if deadline is not None else perf_counter() + WORKFLOW_SECONDS
    results, records = {}, []

    def one(task):
        started, started_at = perf_counter(), datetime.now(UTC).isoformat()
        spec = registry[task.tool]
        status, output = "DEPENDENCY_FAILED", None
        schema_in = schema_out = False
        if all(results[parent] is not None and results[parent].status not in FAILED_PREREQUISITES
               for parent in task.dependencies):
            if cancelled and cancelled():
                status = "CANCELLED"
            elif started >= expires:
                status = "DEADLINE_REACHED"
            elif spec.scope == "profile" and session.profile_id is None:
                status = "PROFILE_REQUIRED"
            elif spec.requires_term and not session.context.term:
                status = "TERM_REQUIRED"
            else:
                try:
                    inputs = ToolInput(intent=session.intents.primary, term=session.context.term)
                    schema_in = True
                    output = ToolOutput.model_validate(spec.handler(session, inputs, {
                        parent: results[parent] for parent in task.dependencies
                    }))
                    schema_out = True
                    status = output.status
                    if cancelled and cancelled():
                        status, output = "CANCELLED", None
                except ValidationError:
                    status = "OUTPUT_INVALID" if schema_in else "INPUT_INVALID"
                except StoreError as exc:
                    status = {401: "AUTH_REQUIRED", 404: "RECORD_UNAVAILABLE", 422: "INPUT_REJECTED",
                              429: "RATE_LIMITED"}.get(exc.status, "TOOL_UNAVAILABLE")
                except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                    status = "TOOL_ERROR"
        result = output.response.get("result") if output and output.response else None
        version = ((result.get("input_version") or result.get("rules_version") or result.get("rule_version"))
                   if isinstance(result, dict) else None)
        if not isinstance(version, str):
            version = None
        return output, {"id": task.id, "tool": task.tool, "dependencies": list(task.dependencies), "status": status,
                        "started_at": started_at, "duration_ms": _elapsed(started),
                        "input_valid": schema_in, "output_valid": schema_out, "data_version": version}

    for wave in layers:
        readers = [task for task in wave if registry[task.tool].parallel]
        if parallel and len(readers) > 1:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="academic-read") as pool:
                read_results = dict(zip((task.id for task in readers), pool.map(one, readers), strict=True))
        else:
            read_results = {}
        for task in wave:
            value, record = read_results[task.id] if task.id in read_results else one(task)
            results[task.id] = value
            records.append(record)
            if value and value.context is not None:
                session.context = value.context
    return results, records


def validate_combined_result(result, state, *, profile_id=None, registration_type=None):
    """Cross-check fields from the independent planning engines before composing a reply."""
    if not isinstance(result, dict):
        return []
    violations = set()
    raw_term = result.get("target_term", result.get("term"))
    if state.action == "roadmap":
        raw_term = None
    term = raw_term.get("term") if isinstance(raw_term, dict) else raw_term
    if state.term and term and state.term != term:
        violations.add("term_mismatch")
    if profile_id and result.get("profile_id") and str(profile_id) != result["profile_id"]:
        violations.add("profile_mismatch")
    allocation = result.get("allocations") or {}
    if allocation and registration_type == "first_year":
        violations.add("mileage_in_first_year_strategy")
    primary = result.get("primary_timetable") or result
    plans = [primary] if isinstance(primary.get("sections"), list) and "credits" in primary else []
    plans.extend(plan for key in ("alternatives", "fallback_timetables") for plan in result.get(key, [])
                 if plan.get("sections") and "credits" in plan)
    existing = set()
    for index, plan in enumerate(plans):
        sections = plan["sections"]
        credit = Decimal(0)
        seen = set()
        for row in sections:
            key, course = row.get("id"), row.get("course_code")
            if index == 0:
                existing.add(key)
            if row.get("status") == "cancelled":
                violations.add("cancelled_section")
            if state.campus and row.get("campus") and state.campus != row["campus"]:
                violations.add("hard_campus_violated")
            if (row.get("registration_eligibility") or {}).get("status") == "INELIGIBLE":
                violations.add("ineligible_section_selected")
            if row.get("term") and state.term != row["term"]:
                violations.add("section_term_mismatch")
            if course in seen:
                violations.add("duplicate_course")
            seen.add(course)
            if course in state.excluded:
                violations.add("excluded_course")
            for meeting in row.get("meetings", []):
                if meeting.get("mode") == "video_free":
                    continue
                if meeting.get("day") in state.free_days:
                    violations.add("hard_free_day_violated")
                if (state.morning and meeting.get("start", 720) < 720 or state.evening and meeting.get("end", 1080) > 1080
                        or state.exclude_afternoon and meeting.get("end", 720) > 720):
                    violations.add("hard_hours_violated")
            try:
                credit += Decimal(str(row["credits"]))
            except (InvalidOperation, KeyError):
                violations.add("credits_unavailable")
        try:
            if credit != Decimal(str(plan["credits"])):
                violations.add("credit_total_mismatch")
            if sections and (state.minimum is not None and credit < Decimal(str(state.minimum))
                             or state.maximum is not None and credit > Decimal(str(state.maximum))):
                violations.add("credit_bound_violated")
        except (InvalidOperation, KeyError):
            violations.add("credits_unavailable")
    if allocation.keys() - existing:
        violations.add("allocation_without_section")
    if existing & set(result.get("failed_sections", [])):
        violations.add("failed_section_reselected")
    if existing and set(result.get("preserved_sections", [])) - existing:
        violations.add("successful_section_not_preserved")
    if allocation:
        states = result.get("sections") or {}
        used = result.get("allocated_mileage", result.get("mileage_used"))
        if any(type(value) is not int or not 1 <= value <= ((states.get(key) or {}).get("cap") or 0)
               for key, value in allocation.items()):
            violations.add("official_bid_cap_violated")
        else:
            total = sum(allocation.values())
            budget = result.get("mileage_budget")
            if type(budget) is not int or total > budget or list(allocation.values()).count(36) > 1:
                violations.add("mileage_budget_violated")
            remaining = result.get("mileage_remaining", result.get("unavoidable_remaining_mileage"))
            if used != total or type(budget) is int and remaining is not None and remaining != budget - total:
                violations.add("mileage_total_mismatch")
        locks = {row.get("course"): row.get("points") for row in result.get("allocation_details", [])}
        if any(code in locks and locks[code] != value for code, value in state.mileage_locks.items()):
            violations.add("locked_bid_changed")
        if result.get("avoidable_remaining_mileage") not in {0, None}:
            violations.add("avoidable_remaining_mileage")
        if result.get("maximum_feasible_usage") is not None and used != result["maximum_feasible_usage"]:
            violations.add("maximum_feasible_usage_not_reached")
    if result.get("predicted_success_probabilities") is not None or result.get("joint_success_probability") is not None:
        violations.add("unavailable_prediction")
    return sorted(violations)
