"""Revalidate scoped prerequisite rules and report observed offering patterns."""

from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from typing import Literal

from pydantic import BaseModel, Field

from apps.api.planning import valid_roadmap


class Prerequisite(BaseModel):
    course: str
    predecessor: str
    kind: Literal["required", "recommended"]
    evidence: str = Field(min_length=1, max_length=160)
    verified: bool


def prerequisite_report(rules, selected, completed, *, substitutions=None):
    substitutions = substitutions or {}
    graph = defaultdict(set)
    for rule in rules:
        if rule.verified and rule.kind == "required":
            graph[rule.course].add(rule.predecessor)
    try:
        tuple(TopologicalSorter(graph).static_order())
    except CycleError:
        return {"state": "conflict", "issues": [{"code": "prerequisite_cycle"}]}
    issues = []
    for rule in rules:
        if rule.course not in selected:
            continue
        if not rule.verified:
            issues.append({"code": "unverified_rule", "course": rule.course, "source": rule.evidence})
            continue
        equivalents = {rule.predecessor, *substitutions.get(rule.predecessor, ())}
        if equivalents & completed or any(selected.get(code, "9999-2") < selected[rule.course] for code in equivalents):
            continue
        issues.append({"code": f"{rule.kind}_prerequisite_missing", "course": rule.course,
                       "prerequisite": rule.predecessor, "source": rule.evidence})
    state = "requires_review" if any(row["code"] != "recommended_prerequisite_missing" for row in issues) else "ok"
    return {"state": state, "issues": issues}


def offering_pattern(history, *, audited_terms, minimum_terms=4):
    if len(set(audited_terms)) < minimum_terms:
        return {"status": "unknown", "reason": "insufficient_verified_terms"}
    scope = set(audited_terms)
    observed = sorted(set(history) & scope)
    return {"status": "historical_observation", "present": observed,
            "observed_terms": len(observed), "audited_terms": len(scope), "forecast": None}


def validate_updated_plan(request, selections, rules, *, substitutions=None):
    if not valid_roadmap(request, selections):
        return {"state": "requires_replanning", "issues": [{"code": "plan_constraint_failed"}]}
    selected = {row.code: row.term for row in request.courses if row.id in selections}
    return prerequisite_report(rules, selected, request.completed, substitutions=substitutions)
