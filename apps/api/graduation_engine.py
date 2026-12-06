"""Evaluate versioned requirement trees and allocate exclusive credit pools."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from apps.api.credit_engine import (
    PASSING,
    Attempt,
    calculate_credits,
    course_identity,
    grade_key,
)

ZERO = Decimal(0)
MAX_ALLOCATION_STATES = 10_000


class CourseFact(Attempt):
    course_name: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    area: str | None = Field(default=None, max_length=80)
    level: int | None = Field(default=None, ge=0, le=10)
    institution: Literal["yonsei", "prior_university"] | None = None
    major_overlap: bool | None = None


class Rule(BaseModel):
    id: str
    label: str
    kind: Literal["all", "choose_n", "total", "category", "required", "area", "count", "cert",
                  "level", "recognition"]
    source: str
    target: Decimal = Field(default=Decimal(1), gt=0)
    code: str | None = None
    category: str | None = None
    categories: tuple[str, ...] = ()
    levels: tuple[int, ...] = ()
    areas: tuple[str, ...] = ()
    minimum_area_credits: Decimal = Decimal(0)
    children: tuple["Rule", ...] = ()
    exclusive_group: str | None = None
    verified: bool = True
    evidence_status: Literal["VERIFIED", "ADOPTED", "PROVISIONAL", "CONFLICT", "UNVERIFIED"] | None = None


@dataclass(frozen=True)
class RulePack:
    version: str
    cohort_from: int
    cohort_to: int
    root: Rule
    verified: bool
    substitutions: dict[str, frozenset[str]] | None = None
    academic_route: str | None = None
    evidence_status: str | None = None


def matches(rule, course, substitutions):
    return ((rule.code is None or course.course_code in {rule.code, *substitutions.get(rule.code, ())})
            and (rule.category is None or course.category == rule.category)
            and (not rule.categories or course.category in rule.categories)
            and (not rule.levels or course.level in rule.levels)
            and (not rule.areas or course.area in rule.areas)
            and (rule.kind != "recognition" or course.status == "recognized"))


def course_units(rule, course):
    return Decimal(1) if rule.kind in {"count", "required"} else course.credits


def allocation(rules, courses, substitutions, *, trace=None, stage="confirmed"):
    """Search reachable capped balances. Each course goes to at most one requirement."""
    if any(rule.kind not in {"total", "category", "level", "count", "required", "recognition"} for rule in rules):
        return None
    targets = tuple(rule.target for rule in rules)
    states = {(ZERO,) * len(rules): None}
    for course in courses:
        updated = states.copy()
        for index, rule in enumerate(rules):
            if matches(rule, course, substitutions):
                for state, previous in states.items():
                    balance = min(targets[index], state[index] + course_units(rule, course))
                    position = state[:index] + (balance,) + state[index + 1:]
                    if position not in updated:
                        updated[position] = ((previous, course.id, rule, balance - state[index])
                                             if trace is not None else None)
                    if len(updated) > MAX_ALLOCATION_STATES:
                        return None
        states = updated
        if targets in states:
            break
    best = max(states, key=lambda state: (sum(value == target for value, target in zip(state, targets, strict=True)),
                                         sum(value / target for value, target in zip(state, targets, strict=True)),
                                         state))
    witness = states[best]
    while witness is not None:
        witness, course_id, rule, units = witness
        record_credit(trace, course_id, rule, stage, units)
    return best


def record_credit(trace, course_id, rule, stage, units, *, area=None):
    if trace is None:
        return
    slot = trace[course_id].setdefault(rule.id, {
        "id": rule.id, "label": rule.label, "source_locator": rule.source,
        "evidence_status": rule.evidence_status or "VERIFIED",
        "unit": "area_credits" if area else "courses" if rule.kind in {"required", "count"} else "credits",
        "area": area, "confirmed": "0", "projected": "0",
    })
    slot[stage] = str(units)


def result(rule, current, projected, *, children=(), unknown=False, needed=()):
    status = "unknown" if unknown else (
        "met" if current >= rule.target else "projected" if projected >= rule.target else "unmet"
    )
    return {"id": rule.id, "label": rule.label, "kind": rule.kind, "status": status, "current": str(current),
            "projected": str(projected), "target": str(rule.target),
            "in_progress": None if unknown else str(max(ZERO, projected - current)),
            "conditions": rule.model_dump(mode="json", include={
                "code", "category", "categories", "levels", "areas", "minimum_area_credits", "exclusive_group",
            }),
            "gap": None if unknown else str(max(ZERO, rule.target - current)),
            "needed_courses": list(needed), "source_locator": rule.source, "children": list(children),
            "evidence_status": rule.evidence_status or ("VERIFIED" if rule.verified else "UNVERIFIED")}


def evaluate_rule(rule, current, projected, certificates, waivers, substitutions, trace=None):
    if not rule.verified or rule.evidence_status in {"UNVERIFIED", "CONFLICT"}:
        return result(rule, ZERO, ZERO, unknown=True)
    if rule.id in waivers:
        return result(rule, rule.target, rule.target)
    if rule.kind in {"all", "choose_n"}:
        return evaluate_branch(rule, current, projected, certificates, waivers, substitutions, trace)
    if rule.kind == "cert":
        state = certificates.get(rule.code)
        value = Decimal(state is True)
        return result(rule, value, value, unknown=state is None)
    now_value = evaluate_courses(rule, current, substitutions, trace, "confirmed")
    next_value = evaluate_courses(rule, projected, substitutions, trace, "projected")
    outcome = result(rule, now_value, next_value,
                     needed=(rule.code,) if rule.kind == "required" and rule.code and not now_value else ())
    if rule.kind == "area":
        outcome["area_balances"] = {area: str(credits) for area, credits in
                                    area_balances(rule, current, substitutions).items()}
    return outcome


def area_balances(rule, courses, substitutions):
    balances = defaultdict(Decimal)
    for course in courses:
        if course.area and matches(rule, course, substitutions):
            balances[course.area] += course.credits
    return balances


def evaluate_courses(rule, courses, substitutions, trace=None, stage="confirmed"):
    selected = [course for course in courses if matches(rule, course, substitutions)]
    if rule.kind == "area":
        balances = area_balances(rule, selected, substitutions)
        if trace is not None:
            for course in selected:
                if course.area and balances[course.area] >= rule.minimum_area_credits:
                    record_credit(trace, course.id, rule, stage, course.credits, area=course.area)
        return Decimal(sum(credits >= rule.minimum_area_credits for credits in balances.values()))
    if trace is not None:
        for course in selected:
            record_credit(trace, course.id, rule, stage, course_units(rule, course))
    return sum((course_units(rule, course) for course in selected), ZERO)


def evaluate_branch(rule, current, projected, certificates, waivers, substitutions, trace=None):
    groups = defaultdict(list)
    outcomes = {}
    grouped_ids = set()
    grouped_possible = 0
    for child in rule.children:
        exclusive_group = child.exclusive_group
        if rule.kind == "choose_n" and child.kind == "required":
            exclusive_group = exclusive_group or "choose_n"
        if (exclusive_group and child.verified and child.evidence_status not in {"UNVERIFIED", "CONFLICT"}
                and child.id not in waivers):
            groups[exclusive_group].append(child)
            grouped_ids.add(child.id)
        else:
            outcomes[child.id] = evaluate_rule(child, current, projected, certificates, waivers, substitutions, trace)
    for members in groups.values():
        before = allocation(members, current, substitutions, trace=trace)
        after = allocation(members, projected, substitutions, trace=trace, stage="projected")
        if after is not None:
            grouped_possible += sum(balance >= child.target for child, balance in zip(members, after, strict=True))
        for index, child in enumerate(members):
            outcomes[child.id] = result(child, before[index] if before else ZERO, after[index] if after else ZERO,
                                        unknown=before is None or after is None,
                                        needed=(child.code,) if child.code and before and not before[index] else ())
    children = [outcomes[child.id] for child in rule.children]
    confirmed = sum(child["status"] == "met" for child in children)
    possible = grouped_possible + sum(child["status"] in {"met", "projected"} for child in children
                                      if child["id"] not in grouped_ids)
    target = len(children) if rule.kind == "all" else rule.target
    unknown = confirmed < target and any(child["status"] == "unknown" for child in children)
    return result(rule.model_copy(update={"target": Decimal(target)}), Decimal(confirmed), Decimal(possible),
                  children=children, unknown=unknown)


def audit(pack, courses, *, cohort, major_type="single", certificates=None, verified_waivers=(), include_trace=False,
          equivalences=()):
    if (pack is None or (major_type != "single" and pack.academic_route is None)
            or not pack.cohort_from <= cohort <= pack.cohort_to):
        return {"status": "unsupported", "assessment": None, "rule_version": None}
    credits = calculate_credits(courses, cohort, equivalences=equivalences)
    by_id = {item["id"]: item for item in credits["entries"]}
    sorted_courses = sorted(courses, key=lambda course: (course.course_code, course.term, course.id))
    completed_by_course = {}
    for course in sorted_courses:
        item = by_id[course.id]
        if Decimal(item["earned"]) or (
            not course.credits and not course.exclude_credit and item["decision"] == "completed"
            and course.grade in {"P", "S"}
        ):
            completed_by_course[course_identity(course)] = course
    completed = list(completed_by_course.values())
    planned_by_course = {}
    for course in sorted_courses:
        group = course_identity(course)
        if (by_id[course.id]["decision"] in {"registered", "in_progress"}
                and grade_key(course.predicted_grade) in PASSING | {None}
                and not course.exclude_credit and group not in completed_by_course):
            planned_by_course[group] = course
    substitutions = pack.substitutions or {}
    trace = defaultdict(dict) if include_trace else None
    checked = evaluate_rule(pack.root, completed, completed + list(planned_by_course.values()),
                            certificates or {}, frozenset(verified_waivers), substitutions, trace)
    status = checked["status"] if pack.verified and not credits["warnings"] else "unknown"
    credit_categories = {"major_foundation": "전공기초", "major_required": "전공필수"}
    credit_breakdown = {key: {"confirmed": str(sum((row.credits for row in completed if row.category == category), ZERO)),
                              "in_progress": str(sum((row.credits for row in planned_by_course.values()
                                                      if row.category == category), ZERO))}
                        for key, category in credit_categories.items()}
    response = {"status": status,
            "confirmed_status": "unmet" if status == "projected" else status,
            "projected_status": "met" if status == "projected" else status,
            "assessment": checked, "rule_version": pack.version,
            "policy_version": credits["policy_version"], "warnings": credits["warnings"],
            "rule_verified": pack.verified and pack.evidence_status in {None, "VERIFIED"},
            "rule_status": pack.evidence_status or ("VERIFIED" if pack.verified else "UNVERIFIED"),
            "academic_route": pack.academic_route, "cohort_range": [pack.cohort_from, pack.cohort_to],
            "course_substitutions": {key: sorted(codes) for key, codes in substitutions.items()},
            "credit_breakdown": credit_breakdown}
    if trace is not None:
        response["credit_trace"] = [
            {"id": row.id, "course_code": row.course_code, "course_name": row.course_name, "term": row.term,
             "normalized_category": row.category, "original_category": row.category, "area": row.area,
             "earned": by_id[row.id]["earned"], "decision": by_id[row.id]["decision"], "cohort": cohort,
             "recognitions": [], "rules": list(trace[row.id].values())}
            for row in sorted_courses
        ]
    return response
