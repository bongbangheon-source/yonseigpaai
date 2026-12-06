"""Scenario-only enrollment calculations with explicit policy inputs."""

from datetime import UTC, datetime
from hashlib import sha256
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VERSION = "enrollment-scenario-v1"


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["all", "department", "year"]
    key: str | None = Field(default=None, min_length=1, max_length=40)
    capacity: int | None = Field(default=None, ge=0, le=100_000)

    @model_validator(mode="after")
    def key_for_scope(self):
        if (self.kind == "all") != (self.key is None):
            raise ValueError("invalid_quota_group")
        return self


class HistoricalResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    term: str = Field(pattern=r"^(?:19|20)[0-9]{2}-[1-4]$")
    section: str = Field(pattern=r"^[A-Z]{3}[0-9]{4}-[0-9]{1,4}-[0-9]{1,4}$")
    stage: Literal["registration", "adjustment", "waitlist", "unknown"]
    quota: Group
    cap: int = Field(ge=0, le=1000)
    applicants: int | None = Field(default=None, ge=0, le=100_000)
    minimum_bid: int | None = Field(default=None, ge=0, le=1000)
    cutoff: int | None = Field(default=None, ge=0, le=1000)
    tied_success: int | None = Field(default=None, ge=0, le=100_000)
    tied_failure: int | None = Field(default=None, ge=0, le=100_000)
    observed_at: str = Field(min_length=20, max_length=48)

    @model_validator(mode="after")
    def verify_fields(self):
        if any(value is not None and value > self.cap for value in (self.minimum_bid, self.cutoff)):
            raise ValueError("bid_exceeds_course_cap")
        if self.minimum_bid is not None and self.cutoff is not None and self.cutoff < self.minimum_bid:
            raise ValueError("cutoff_below_observed_bid")
        if self.cutoff is None and (self.tied_failure is not None or self.tied_success is not None):
            raise ValueError("ties_without_cutoff")
        if self.applicants is not None and (self.tied_failure or 0) + (self.tied_success or 0) > self.applicants:
            raise ValueError("ties_exceed_applicants")
        timestamp = datetime.fromisoformat(self.observed_at)
        if timestamp.tzinfo is None:
            raise ValueError("missing_observation_timezone")
        self.observed_at = timestamp.astimezone(UTC).isoformat()
        return self


def normalize_history(rows, *, minimum_group=5, live=False):
    if live:
        raise ValueError("portal_historical_collection_disabled")
    if minimum_group < 5:
        raise ValueError("unsafe_group_threshold")
    normalized = {}
    for row in rows:
        key = (row.term, row.section, row.stage, row.quota.kind, row.quota.key or "", row.observed_at)
        small = row.applicants is None or row.applicants < minimum_group
        data = row.model_dump()
        if small:
            data.update(applicants=None, minimum_bid=None, cutoff=None, tied_success=None, tied_failure=None)
        else:
            for name in ("tied_success", "tied_failure"):
                if data[name] is not None and 0 < data[name] < minimum_group:
                    data[name] = None
        data.update(source_mode="synthetic", cells_suppressed=small
                    or data["tied_success"] != row.tied_success or data["tied_failure"] != row.tied_failure)
        if normalized.setdefault(key, data) != data:
            raise ValueError("conflicting_historical_observation")
    return [normalized[key] for key in sorted(normalized)]


class FirstComeChoice(BaseModel):
    section: str
    course: str
    capacity: int | None = Field(default=None, ge=0, le=100_000)
    potential_demand: int | None = Field(default=None, ge=0, le=100_000)
    demand_term: str | None = None
    demand_stage: str | None = None
    observed_at: str | None = None
    eligible: bool
    status: Literal["open", "cancelled"] = "open"
    priority: int = Field(ge=0, le=100)
    loss: int = Field(ge=0, le=100)


def recommend_first_come(choices, *, year, term, stage, workflow):
    if workflow is None:
        return {"status": "policy_unverified", "version": VERSION}
    if year != workflow["year"] or term != workflow["term"] or stage not in workflow["stages"]:
        return {"status": "unsupported_scope", "version": VERSION}
    admitted = [row for row in choices if row.eligible and row.status == "open"]
    alternatives = {}
    for row in admitted:
        if row.capacity and row.course not in alternatives:
            alternatives[row.course] = []
        if row.capacity:
            alternatives[row.course].append(row.section)
    result = []
    for row in admitted:
        comparable = bool(row.observed_at and row.demand_term == term and row.demand_stage == stage)
        if row.capacity is None:
            risk = "capacity_unknown"
        elif not row.capacity:
            risk = "no_seats"
        elif not comparable or row.potential_demand is None:
            risk = "demand_unknown"
        else:
            risk = ("potential_over_capacity" if row.potential_demand > row.capacity else
                    "potential_under_capacity" if row.potential_demand < row.capacity else "potential_equal_capacity")
        result.append({"section": row.section, "risk": risk, "priority": row.priority, "loss": row.loss,
                       "alternatives": sorted(key for key in alternatives.get(row.course, []) if key != row.section),
                       "as_of": row.observed_at, "comparable_observation": comparable})
    result.sort(key=lambda row: (row["risk"] == "no_seats", -row["priority"], -row["loss"],
                                 bool(row["alternatives"]), row["section"]))
    return {"status": "scenario", "version": VERSION, "source_mode": "synthetic",
            "waitlist_reset": workflow["stages"][stage], "sections": result,
            "source_ref": workflow.get("source_ref"), "rule_version": workflow.get("version")}


class MileageChoice(BaseModel):
    section: str
    course: str
    cap: int = Field(ge=0, le=36)
    minimum: int = Field(ge=0, le=36)
    credits: int = Field(ge=0, le=1000, description="Hundredths of a credit")
    priority: int = Field(ge=0, le=100)
    required: bool = False
    eligible: bool = True
    status: Literal["open", "cancelled"] = "open"
    estimated_cutoff: int | None = Field(default=None, ge=0, le=36)


class MileagePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    budget: int = Field(ge=0, le=1000)
    maximum_credits: int = Field(ge=0, le=4000, description="Hundredths of a credit")
    maximum_courses: int = Field(ge=0, le=20)
    maximum_full_cap: int = Field(ge=0, le=20)
    full_cap: int = Field(gt=0, le=36)


def compare_ties(candidates, ordered_keys, *, seed):
    """Order complete synthetic criteria only. Do not resolve unknown policy or missing values."""
    if not ordered_keys or len(set(ordered_keys)) != len(ordered_keys) or len(candidates) > 100:
        raise ValueError("invalid_tie_criteria")
    if any(any(type(row.get(key)) is not int for key in ordered_keys) for row in candidates):
        return {"status": "criteria_unknown", "order": []}
    ids = [row.get("id") for row in candidates]
    if any(not isinstance(key, str) or not key.startswith("syn-") for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("synthetic_identity_required")
    ordered = sorted(candidates, key=lambda row: (
        tuple(-row[key] for key in ordered_keys),
        sha256(f"{seed}:{row['id']}".encode()).hexdigest(),
        row["id"],
    ))
    return {"status": "synthetic_scenario", "order": [row["id"] for row in ordered]}


def valid_mileage(choices, allocation, policy):
    offers = {row.section: row for row in choices}
    if not allocation.keys() <= offers.keys() or any(type(amount) is not int for amount in allocation.values()):
        return False
    chosen = [offers[key] for key in allocation]
    return (sum(allocation.values()) <= policy.budget and len(chosen) <= policy.maximum_courses
            and sum(row.credits for row in chosen) <= policy.maximum_credits
            and sum(value == policy.full_cap for value in allocation.values()) <= policy.maximum_full_cap
            and len({row.course for row in chosen}) == len(chosen)
            and all(row.eligible and row.status == "open" and row.minimum <= allocation[row.section] <= row.cap
                    for row in chosen)
            and all(row.section in allocation for row in choices if row.required))


def optimize_mileage(choices, policy, *, scenario="balanced"):
    from ortools.sat.python import cp_model

    from apps.api.planning import solver_options

    if policy is None:
        return {"status": "policy_unverified", "version": VERSION}
    extra = {"challenge": -1, "balanced": 0, "safe": 2}
    if scenario not in extra or len(choices) > 100 or len({row.section for row in choices}) != len(choices):
        raise ValueError("invalid_mileage_request")
    model = cp_model.CpModel()
    selected = {}
    points = {}
    full = {}
    offers = sorted(choices, key=lambda row: row.section)
    for row in offers:
        choose = selected[row.section] = model.new_bool_var(f"selected_{row.section}")
        amount = points[row.section] = model.new_int_var(0, row.cap, f"points_{row.section}")
        maxed = full[row.section] = model.new_bool_var(f"maxed_{row.section}")
        model.add(amount <= row.cap * choose)
        target = row.minimum if row.estimated_cutoff is None else min(row.cap, row.estimated_cutoff + extra[scenario])
        model.add(amount >= max(row.minimum, target) * choose)
        model.add(amount == policy.full_cap).only_enforce_if(maxed)
        model.add(amount != policy.full_cap).only_enforce_if(~maxed)
        if row.required:
            model.add(choose == 1)
        if not row.eligible or row.status == "cancelled":
            model.add(choose == 0)
    for a, b in combinations(offers, 2):
        if a.course == b.course:
            model.add(selected[a.section] + selected[b.section] <= 1)
    model.add(sum(points.values()) <= policy.budget)
    model.add(sum(selected.values()) <= policy.maximum_courses)
    model.add(sum(full.values()) <= policy.maximum_full_cap)
    model.add(sum(row.credits * selected[row.section] for row in offers) <= policy.maximum_credits)
    model.maximize(sum((row.priority * 10_000 + 1000) * selected[row.section] - points[row.section] for row in offers))
    solver, state = solver_options(cp_model, model)
    if state not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return {"status": "infeasible" if state == cp_model.INFEASIBLE else "unsolved", "version": VERSION}
    allocation = {row.section: solver.value(points[row.section]) for row in offers if solver.value(selected[row.section])}
    if not valid_mileage(offers, allocation, policy):
        raise RuntimeError("invalid_mileage_solver_result")
    return {"status": "scenario", "scenario": scenario, "allocation": allocation, "version": VERSION,
            "calibrated": False, "source_mode": "synthetic",
            "unknown_cutoff": sorted(row.section for row in offers if row.status == "open"
                                     and row.estimated_cutoff is None)}
