"""Conditional first-year planning over the official timetable and public evidence."""

from collections import Counter
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from time import perf_counter

from apps.api.freshman_dynamic import VERSION, actions_for, candidate_policies
from apps.api.freshman_evaluation import STRATEGIES, compare_orders, order_actions
from apps.api.freshman_policy import RECOMMENDED
from apps.api.mileage_history import aggregate_terms, analyze_section
from apps.api.personal_timetable import (
    generate_timetable,
    section_output,
    validate_timetable,
)
from apps.api.section_eligibility import year_restriction

RETURNABLE = {"VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"}


def eligibility(row, reasons, *, held=False, advisory=False):
    if reasons or row["status"] != "open":
        return "INELIGIBLE"
    rules = row.get("eligibility") or {}
    years = row.get("target_years") or []
    if year_restriction(row, 1) == "NOT_SATISFIED":
        return "INELIGIBLE"
    if rules.get("freshman_window") == "verified" and not rules.get("uic"):
        return "VERIFIED"
    return "CONDITIONAL" if 1 in years or held or advisory and not rules.get("uic") else "UNVERIFIED"


def advising_courses(cohort, policy):
    if cohort == 2026 and policy["status"] == "VERIFIED_WINDOW" and policy["entry"] in {"first_entry", "continuing"}:
        return RECOMMENDED.get(policy["term"], ())
    return ()


def strategy_context(ctx, policy):
    advising = advising_courses(ctx.profile["cohort"], policy)
    states = {key: eligibility(option.row, ctx.excluded[key], held=key in ctx.required_sections,
                               advisory=option.section.course in advising)
              for key, option in ctx.options.items()}
    excluded = {key: (reasons or ["freshman_eligibility_unverified"])
                if states[key] in {"INELIGIBLE", "UNVERIFIED"} else reasons
                for key, reasons in ctx.excluded.items()}
    reserved = ctx.settings.unidentified_pending_credits or Decimal(0)
    limit = {**ctx.term_cap, "effective": max(Decimal(0), ctx.term_cap["effective"] - reserved),
             "unidentified_reserved_load": reserved}
    return replace(ctx, excluded=excluded, term_cap=limit), states


def historical_reference(rows, option):
    term, campus = option.row["term"], option.row["campus"]
    section_key = "-".join(option.row[field] for field in ("course_code", "section", "lab"))
    relevant = [analyze_section(row) for row in rows if row["term"] < term and row["campus"] == campus]
    observed = [row for row in relevant if row["level"] == 1]
    exact = max((row for row in observed if row["section_key"] == section_key), key=lambda row: row["term"], default=None)
    trends = aggregate_terms(relevant)
    course = next((row for row in trends if row["comparable_sections"]), None)
    ratio = exact["metrics"]["application_ratio"] if exact else course["application_ratio"] if course else None
    return {"ratio": ratio, "basis": "historical_section_key" if exact else "historical_course" if course else "unknown",
            "section": exact, "course": course, "freshman_demand": None,
            "risk_evidence": "unknown" if ratio is None else "historical_excess" if ratio > 1 else "historical_within_quota"}


def replacement_options(ctx, plan, option, *, limit=3):
    original = option.section
    if original.id in ctx.required_sections:
        return []
    codes = {original.course, *ctx.substitutes.get(original.course, ())}
    selected = set(plan["selected_ids"])
    preferred = set(map(str, ctx.settings.preferred_sections))
    candidates = (row for row in ctx.options.values() if row.section.course in codes
                  and row.section.id not in selected and not ctx.excluded[row.section.id])
    results = []
    for candidate in sorted(candidates, key=lambda row: (row.section.course != original.course,
                            row.section.id not in preferred, row.section.id)):
        result = validate_timetable(ctx, [*sorted(selected - {original.id}), candidate.section.id])
        if result["status"] in RETURNABLE:
            results.append({"kind": "same_course" if candidate.section.course == original.course else "adopted_substitution",
                            "section": section_output(candidate), "credits": result["credits"],
                            "academic_contributions": result["academic_contributions"], "validation": result["status"]})
        if len(results) >= limit:
            break
    return results


def joint_candidates(ctx, baseline, candidates):
    """Keep the existing solver candidates and bounded independently checked swaps."""
    plans = {frozenset(row["selected_ids"]): row for row in (baseline, *candidates)}
    for plan in tuple(plans.values()):
        for key in plan["selected_ids"]:
            for replacement in replacement_options(ctx, plan, ctx.options[key], limit=2):
                ids = frozenset(plan["selected_ids"]) - {key} | {replacement["section"]["id"]}
                if ids not in plans:
                    checked = validate_timetable(ctx, sorted(ids))
                    if checked["status"] in RETURNABLE:
                        plans[ids] = checked
                if len(plans) >= 12:
                    return tuple(plans.values())
    return tuple(plans.values())


def joint_search(ctx, policy, chosen, candidates, load_history, *, target):
    plans = joint_candidates(ctx, chosen, candidates)
    all_sections = {row["id"]: row for plan in plans for row in plan["sections"]}
    history = load_history({row["course_code"] for row in all_sections.values()})
    advising = advising_courses(ctx.profile["cohort"], policy)
    priorities = {}
    for key, row in all_sections.items():
        option = ctx.options[key]
        code = option.section.course
        dependencies = len({item.section.course for item in ctx.options.values() if code in item.prerequisites})
        priorities[key] = {
            "required": int(code in ctx.required or any(code in values for values in ctx.substitutes.values())),
            "academic": option.audit_units + int(code in advising) + dependencies,
            "history": historical_reference(history.get(code, ()), option)["ratio"],
            "preference": int(code in ctx.settings.preferred) + int(bool(set(row["instructor_names"])
                                                                       & ctx.settings.preferred_instructors)),
        }
    rows = actions_for(plans, priorities)
    policies = candidate_policies(rows, tuple(tuple(row["selected_ids"]) for row in plans),
                                 frozenset(ctx.required_sections), target, {})
    return plans, rows, policies


def build_strategy(ctx, states, policy, request, load_history, load_capacity):
    started = perf_counter()
    held_credits = sum((ctx.options[key].section.credits for key in ctx.required_sections if key in ctx.options), Decimal(0))
    base = {"target_term": ctx.settings.term, "policy": policy, "mode": "BASIC",
            "advanced": {"available": False, "reason": "verified_freshman_outcomes_missing"},
            "eligibility": [{"id": key, "status": state, "reasons": ctx.excluded[key],
                             **{field: ctx.options[key].row[field] for field in ("course_code", "name", "section", "lab", "campus")}}
                            for key, state in states.items()],
            "data_coverage": dict(Counter(states.values())), "success_probability": None,
            "stored": False, "scenarios": {}, "ordered_registration_actions": [],
            "policy_order_comparison": {},
            "alternatives": [], "primary_timetable": None, "planned_credits": None,
            "required_credits": ctx.settings.minimum, "failed_sections": sorted(map(str, request.failed_sections)),
            "target_credits": ctx.settings.target,
            "preserved_sections": sorted(ctx.required_sections), "secured_credits": held_credits,
            "remaining_target_credits": (max(Decimal(0), ctx.settings.target - held_credits)
                                         if ctx.settings.target is not None else None)}
    if ctx.scope["state"] == "awaiting_official":
        return {**base, "validation_status": "AWAITING_OFFICIAL_CATALOGUE"}
    if policy["status"] != "VERIFIED_WINDOW":
        return {**base, "validation_status": policy["status"]}
    stage = next(row for row in policy["stages"] if row["id"] == request.stage)
    ends = datetime.fromisoformat(stage["ends_at"])
    base["historical_window"] = datetime.now(ends.tzinfo) > ends
    timetable = generate_timetable(ctx)
    if timetable["status"] not in RETURNABLE:
        return {**base, "validation_status": timetable["status"], "diagnostics": timetable}
    candidates = timetable["alternatives"]
    if request.strategy == "timetable" and ctx.settings.previous_sections:
        chosen = max(candidates, key=lambda row: len(set(row["selected_ids"]) & set(map(str, ctx.settings.previous_sections))))
    elif request.strategy == "preference":
        chosen = max(candidates, key=lambda row: (len(row["preferences"]["preferred_instructors_selected"]),
                                                   len(row["preferences"]["preferred_courses_selected"])))
    elif request.strategy != "required" and ctx.settings.target is not None:
        chosen = min(candidates, key=lambda row: abs(row["credits"] - ctx.settings.target))
    else:
        chosen = timetable
    dynamic = None
    if request.strategy in {"F8", "F9", "F10", "F11"}:
        plans, rows, policies = joint_search(
            ctx, policy, chosen, candidates, load_history, target=float(ctx.settings.target or chosen["credits"]))
        selected = policies[request.strategy]
        proposed = set(selected.initial) | set(ctx.required_sections)
        chosen = next(row for row in plans if set(row["selected_ids"]) == proposed)
        candidates = plans
        dynamic = {"version": VERSION, "candidate_limit": 12, "exhaustive": False,
                   "plans": [row["selected_ids"] for row in plans],
                   "rows": [vars(row) for row in rows.values()],
                   "orders": {name: variant.initial for name, variant in policies.items()},
                   "risk_basis": "public_historical_proxy_no_outcome_probability"}
    actions = []
    advising = advising_courses(ctx.profile["cohort"], policy)
    pending = [row for row in chosen["sections"] if row["id"] not in ctx.required_sections]
    loading_history = perf_counter()
    history_by_code = load_history({row["course_code"] for row in pending})
    history_seconds = perf_counter() - loading_history
    alternative_seconds = capacity_seconds = 0.0
    for row in pending:
        key, code = row["id"], row["course_code"]
        option = ctx.options[key]
        checking = perf_counter()
        backups = replacement_options(ctx, chosen, option, limit=24)
        loading_history = perf_counter()
        history = historical_reference(history_by_code.get(code, ()), option)
        history_seconds += perf_counter() - loading_history
        alternative_seconds += loading_history - checking
        required = int(code in ctx.required or any(code in values for values in ctx.substitutes.values()))
        recommended = code in advising
        dependencies = len({candidate.section.course for candidate in ctx.options.values() if code in candidate.prerequisites})
        reading_capacity = perf_counter()
        available = load_capacity(key)
        capacity_seconds += perf_counter() - reading_capacity
        components = {"required": required, "academic": option.audit_units + int(recommended) + dependencies,
                      "scarcity": -len(backups), "history": history["ratio"],
                      "preference": int(code in ctx.settings.preferred) + int(bool(set(row["instructor_names"])
                                                                               & ctx.settings.preferred_instructors)),
                      "preserved": int(key in set(map(str, ctx.settings.previous_sections)))}
        actions.append({"section": row, "eligibility": states[key], "stage": request.stage,
                        "status": "MANUAL_CHECK_REQUIRED" if states[key] != "VERIFIED" else "NOT_STARTED",
                        "priority_components": components, "competition": history, "capacity": available,
                        "freshman_quota": None, "available_seats": None, "academic": {
                            "audit_rules": option.audit_units, "first_year_advising": recommended,
                            "observed_prerequisite_dependencies": dependencies},
                        "alternatives": backups[:3], "alternative_count": len(backups),
                        "fallback": "check_verified_replacements" if backups else "check_official_waitlist_or_adjustment"})
    ranking = perf_counter()
    comparison = compare_orders(actions)
    if dynamic:
        ids = dynamic["orders"][request.strategy]
    else:
        ids = comparison.get(request.strategy)
    if ids is not None:
        by_key = {row["section"]["id"]: row for row in actions}
        ordered = [by_key[key] | {"order": rank, "priority_group": rank} for rank, key in enumerate(ids, 1)]
    else:
        ordered = order_actions(actions, request.strategy)
    scenarios = {name: [row["section"]["id"] for row in order_actions(actions, name)] for name in STRATEGIES}
    sensitivity = [row["section"]["id"] for row in order_actions(
        actions, request.strategy if request.strategy in STRATEGIES else "balanced", omit=("history",))]
    return {**base, "enrollment_stage": request.stage, "strategy_type": request.strategy,
            "validation_status": "CONDITIONAL_STRATEGY" if any(row["eligibility"] != "VERIFIED" for row in actions)
            or chosen["status"] == "CONDITIONAL_TIMETABLE" else "VERIFIED_STRATEGY",
            "primary_timetable": chosen, "planned_credits": chosen["credits"], "ordered_registration_actions": ordered,
            "alternatives": [row for row in candidates if set(row["selected_ids"]) != set(chosen["selected_ids"])],
            "scenarios": scenarios, "without_historical_demand": sensitivity,
            "policy_order_comparison": comparison,
            "dynamic_search": dynamic,
            "fallback_actions": ["preserve_successes", "exclude_failed_sections", "check_official_adjustment"],
            "uncertainty": ["freshman_quota_unverified", "freshman_demand_unverified", "conditional_policy_and_schedule"],
            "performance": {"alternative_validation_ms": round(alternative_seconds * 1000, 2),
                            "history_ms": round(history_seconds * 1000, 2), "capacity_ms": round(capacity_seconds * 1000, 2),
                            "ordering_comparison_ms": round((perf_counter() - ranking) * 1000, 2)},
            "decision_ms": round((perf_counter() - started) * 1000, 2)}
