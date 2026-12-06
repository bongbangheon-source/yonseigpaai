"""BASIC resident-student mileage policy, evidence, and timetable validation."""

from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from apps.api.enrollment import MileageChoice
from apps.api.freshman_strategy import replacement_options
from apps.api.mileage_allocation import (
    BidOption,
    allocation_scores,
    check_bids,
    optimize_bids,
)
from apps.api.mileage_history import PORTAL
from apps.api.mileage_joint import (
    JointProblem,
    bid_utility,
    fixed_selection_maximum,
    usage_fields,
    utility_weight,
)
from apps.api.mileage_policy_analysis import (
    STRATEGIES,
    BidSummary,
    joint_competition,
    policy_targets,
)
from apps.api.mileage_robust import ROBUST, risk_curve
from apps.api.personal_timetable import generate_timetable, validate_timetable
from apps.api.personal_timetable_routes import RETURNABLE
from apps.api.section_eligibility import year_restriction
from apps.api.yonsei_enrollment_policy import commerce_policy, public_mileage_rules

REGULAR_WINDOWS = {
    "2026-1": ("2026-02-09T09:00:00+09:00", "2026-02-10T17:00:00+09:00"),
    "2026-2": ("2026-08-10T09:00:00+09:00", "2026-08-11T17:00:00+09:00"),
}


def eligibility_policy(profile, request):
    stored = profile["academic_profile"]
    year = stored.get("progression_year") or request.progression_year
    department = (stored.get("departments") or {}).get("code")
    college = "commerce_economics" if department == "ECON" else request.college if department is None else None
    entry = "transfer" if "transfer" in (stored.get("admission_type") or "") else request.entry
    term = request.settings.term
    official = public_mileage_rules(term, request.settings.campus_only or "sinchon", college, year)
    policy = commerce_policy(term=term, progression_year=year, college_code=college,
                             maximum_credits=1800, maximum_courses=20)
    status = "CONDITIONAL"
    if year == 1:
        status = "FIRST_YEAR_STRATEGY_REQUIRED"
    elif request.stage != "regular" or entry in {"returning", "transfer", "priority"}:
        status = "SEPARATE_WINDOW_UNVERIFIED"
    elif not policy or entry != "regular":
        status = "STUDENT_SCOPE_UNVERIFIED"
    dates = REGULAR_WINDOWS.get(term)
    historical = bool(dates and datetime.now(datetime.fromisoformat(dates[1]).tzinfo) > datetime.fromisoformat(dates[1]))
    if policy and request.available_budget is not None:
        policy = policy.model_copy(update={"budget": request.available_budget})
    return policy if status == "CONDITIONAL" else None, {
        "status": status, "entry": entry, "stage": request.stage, "progression_year": year, "college": college,
        "profile_basis": "saved_department" if department else "student_declaration",
        "official_rules": official, "window": dates, "historical_window": historical,
        "conditional_minimum": 1, "requires_full_budget": None, "carryover": False,
        "in_window_withdrawal_returns_points": None,
    }


def section_rules(ctx, history, year, held, *, mileage=True):
    current = {row["section_id"]: row for row in history if row["term"] == ctx.settings.term}
    by_course = defaultdict(list)
    for row in history:
        by_course[row["course_code"]].append(row)
    states, evidence, exclusions = {}, {}, {}
    for key, option in ctx.options.items():
        row = option.row
        restrictions = row.get("eligibility") or {}
        reasons = list(ctx.excluded[key])
        if row["status"] != "open" and "cancelled" not in reasons:
            reasons.append("section_not_open")
        if key not in held:
            if restrictions.get("uic"):
                reasons.append("separate_uic_scope")
            if year_restriction(row, year) == "NOT_SATISFIED":
                reasons.append("year_restriction")
        source = current.get(key, {})
        observed = source.get("observation") or {}
        cap = observed.get("per_course_cap")
        cap = cap if source.get("status") == "open" and type(cap) is int and 1 <= cap <= 36 else None
        state = "INELIGIBLE" if reasons else "HELD" if key in held else "CONDITIONAL"
        if mileage and state == "CONDITIONAL" and cap is None:
            state = "CAP_UNVERIFIED"
            reasons.append("no_official_section_bid_cap")
        states[key] = {"status": state, "reasons": reasons, "cap": cap, "course": option.section.course,
                       "name": row["name"], "section": row["section"], "lab": row["lab"],
                       "campus": row["campus"], "cap_source": PORTAL if cap is not None else None,
                       "cap_observed_at": observed.get("observed_at"),
                       "official_quota": observed.get("quota"), "major_quota": observed.get("major_quota"),
                       "grade_quotas": observed.get("grade_quotas")}
        exclusions[key] = reasons
        if mileage and state == "CONDITIONAL":
            evidence[key] = joint_competition(by_course[option.section.course], source, cap)
    reserved = ctx.settings.unidentified_pending_credits or Decimal(0)
    limit = {**ctx.term_cap, "effective": max(Decimal(0), ctx.term_cap["effective"] - reserved),
             "unidentified_reserved_load": reserved}
    return replace(ctx, excluded=exclusions, term_cap=limit), states, evidence


def bid_options(ctx, ids, states, evidence, held, *, joint=False, include_risk=False):
    counts = Counter(option.section.course for key, option in ctx.options.items() if not ctx.excluded[key])
    preferred_sections = set(map(str, ctx.settings.preferred_sections))
    options = []
    for key in ids:
        if key in held:
            continue
        row = ctx.options[key]
        course = row.section.course
        cap = states[key]["cap"]
        ratio = evidence[key]["ratio"]
        academic = 4 if course in ctx.required else min(3, row.audit_units + int(row.major_units > 0))
        risk = 3 if ratio is not None and ratio > 1 else 1 if ratio is not None else 0
        scarcity = max(0, 3 - counts[course])
        preference = (2 * int(course in ctx.settings.preferred) + int(key in preferred_sections)
                      + int(bool(set(row.row["instructor_names"]) & ctx.settings.preferred_instructors)))
        approved = (row.review_score or {}).get("rank_score")
        if approved is not None:
            preference += int(approved >= 60) + int(approved >= 80)
        credits = int(row.section.credits * 100)
        goals = evidence[key]["policy_targets"] if joint else policy_targets(cap, ratio)
        options.append(BidOption(
            choice=MileageChoice(section=key, course=course, cap=cap, minimum=1, credits=credits, priority=academic),
            targets=goals, risk=risk_curve(evidence[key], goals, cap) if include_risk else None,
            factors=(academic, risk, scarcity, preference, min(4, credits // 100)),
        ))
    return options


def bid_issues(states, allocations, policy, locks, floors, held):
    issues = []
    for key in sorted(allocations.keys() | locks.keys() | floors.keys()):
        state = states.get(key)
        value = allocations.get(key, locks.get(key, floors.get(key)))
        if key in held or not state or state["status"] != "CONDITIONAL":
            issues.append({"code": "section_not_available_for_bidding", "id": key,
                           "reasons": state["reasons"] if state else ["section_not_in_term"]})
        elif value > state["cap"] or floors.get(key, 0) > state["cap"]:
            issues.append({"code": "section_bid_cap_exceeded", "id": key, "cap": state["cap"]})
        if key in locks and key in floors and locks[key] < floors[key]:
            issues.append({"code": "locked_bid_below_floor", "id": key})
    minimum_spend = {**floors, **locks, **allocations}
    if sum(minimum_spend.values()) > policy.budget:
        issues.append({"code": "mileage_budget_exceeded", "maximum": policy.budget})
    if sum(value == policy.full_cap for value in minimum_spend.values()) > policy.maximum_full_cap:
        issues.append({"code": "full_cap_course_limit", "maximum": policy.maximum_full_cap})
    return issues


def validate_selection(ctx, states, evidence, held, policy, allocations, locks, floors):
    timetable = validate_timetable(ctx, sorted(allocations.keys() | held))
    issues = bid_issues(states, allocations, policy, locks, floors, held)
    issues.extend({"code": "bid_lock_or_floor_not_met", "id": key} for key in locks.keys() | floors.keys()
                  if key in locks and allocations.get(key) != locks[key]
                  or allocations.get(key, 0) < floors.get(key, 0))
    if issues or timetable["status"] not in RETURNABLE or not allocations:
        return timetable, [*issues, *timetable["violations"]], []
    options = bid_options(ctx, sorted(allocations), states, evidence, held)
    if not check_bids(options, allocations, policy, locks, floors):
        return timetable, [{"code": "mileage_constraint_violation"}], []
    return timetable, [], options


def explain_allocations(ctx, states, evidence, plan, options, result, strategy, *, joint=False):
    points = result["allocations"]
    rows = []
    for row in options:
        key = row.choice.section
        bid, target = points[key], row.targets[1]
        marginal = (100 * (min(bid + 1, target)) // target - 100 * min(bid, target) // target
                    if bid < row.choice.cap else None)
        if joint and bid < row.choice.cap:
            marginal = bid_utility(row, bid + 1, 1) - bid_utility(row, bid, 1)
        weight = utility_weight(row, strategy) if joint else row.weight(strategy)
        alternatives = replacement_options(ctx, plan, ctx.options[key], limit=2)
        competition = evidence[key]
        history = BidSummary.from_observation((competition["section"] or {}).get("observation")) if joint else None
        if history:
            competition = {**competition, "historical_bid_bounds": {
                "bid": bid, "observed_cap": history.cap, "total_bid_bounds": history.total_bounds,
                "above": history.count_bounds(bid + 1, history.cap),
                "at_or_above": history.count_bounds(bid, history.cap), "equal": history.count_bounds(bid, bid),
                "assumption": "integer_half_up_two_places"}}
        rows.append({**states[key], "id": key, "points": bid, "competition": competition,
                     "targets": dict(zip(("lower", "reference", "higher"), row.targets, strict=True)),
                     "academic_importance": row.factors[0], "competition_weight": None if joint else row.factors[1],
                     "scarcity": row.factors[2], "preference": row.factors[3],
                     "required": row.choice.course in ctx.required,
                     "reference_weighted_marginal_point": None if marginal is None else weight * marginal,
                     "replacements": [{**item, "registration_eligibility": "CONDITIONAL",
                                       "cap": states[item["section"]["id"]]["cap"],
                                       "live_seat_available": None} for item in alternatives],
                     "probability": None})
    return rows


def legacy_preview(ctx, states, evidence, held, policy, strategy, locks, floors):
    issues = bid_issues(states, {}, policy, locks, floors, held)
    if issues:
        return {"validation_status": "INFEASIBLE", "violations": issues}
    timetable = generate_timetable(ctx)
    if timetable["status"] not in RETURNABLE:
        return {"validation_status": timetable["status"], "violations": timetable["violations"],
                "missing_required": timetable["missing_required"]}
    by_strategy = {}
    for name in (strategy, *(item for item in STRATEGIES if item != strategy)):
        choices = []
        for plan in timetable["alternatives"]:
            options = bid_options(ctx, plan["selected_ids"], states, evidence, held)
            solved = optimize_bids(options, policy, name, locks, floors)
            if solved:
                choices.append((solved, plan, options))
        if not choices:
            continue
        target = ctx.settings.target
        solved, plan, options = max(choices, key=lambda candidate: (
            -abs(candidate[1]["credits"] - target) if target is not None else 0, candidate[0]["objective"]))
        points = solved["allocations"]
        by_strategy[name] = {**solved, "strategy_type": name, "mileage_used": sum(points.values()),
                             "mileage_remaining": policy.budget - sum(points.values()), "planned_credits": plan["credits"],
                             "timetable": plan, "application_count": len(points),
                             "required_allocations": sorted(row.choice.course for row in options
                                                            if row.choice.course in ctx.required),
                             "scenario_sensitivity": allocation_scores(options, points, name)}
    if strategy not in by_strategy:
        return {"validation_status": "NO_FEASIBLE_BID", "violations": [{"code": "candidate_bid_budget_or_locks"}],
                "candidate_count": len(timetable["alternatives"])}
    primary = by_strategy[strategy]
    return format_strategies(ctx, states, evidence, held, strategy, primary, by_strategy, len(timetable["alternatives"]))


def format_strategies(ctx, states, evidence, held, strategy, primary, by_strategy, candidate_count, *, joint=False):
    selected = primary["timetable"]
    options = bid_options(ctx, selected["selected_ids"], states, evidence, held, joint=joint)
    details = explain_allocations(ctx, states, evidence, selected, options, primary, strategy, joint=joint)
    distinct = {tuple(sorted(primary["allocations"].items())): [strategy]}
    alternatives = []
    for name, choice in by_strategy.items():
        if name == strategy:
            continue
        key = tuple(sorted(choice["allocations"].items()))
        if key not in distinct:
            distinct[key] = []
            alternatives.append({**choice, "shared_by": distinct[key]})
        distinct[key].append(name)
    return {**primary, "validation_status": "CONDITIONAL", "violations": [], "allocation_details": details,
            "primary_timetable": selected, "alternative_strategies": alternatives,
            "strategy_comparison": {name: {key: value for key, value in choice.items() if key != "timetable"}
                                    for name, choice in by_strategy.items()},
            "candidate_count": candidate_count,
            "optimization_scope": primary["optimality_scope"] if joint else "evaluated_timetable_candidates"}


def joint_problem(ctx, states, evidence, held, policy, locks, floors, priorities, *, include_risk=False):
    candidates = [key for key in ctx.options if not ctx.excluded[key]]
    bids = {row.choice.section: row for row in bid_options(ctx, candidates, states, evidence, held, joint=True,
                                                       include_risk=include_risk)}
    return JointProblem(ctx, bids, policy, locks, floors, priorities)


def preview(ctx, states, evidence, held, policy, strategy, locks, floors, *, priorities=()):
    issues = bid_issues(states, {}, policy, locks, floors, held)
    if issues:
        return {"validation_status": "INFEASIBLE", "violations": issues}
    problem = joint_problem(ctx, states, evidence, held, policy, locks, floors, priorities,
                            include_risk=strategy in ROBUST)
    confirmed = problem.confirmed_usage(ctx.eligibility)
    if problem.maximize_usage() is None:
        required = validate_timetable(ctx, sorted(ctx.required_sections))
        return {"validation_status": "NO_FEASIBLE_BID" if problem.common_status == "INFEASIBLE" else "INDETERMINATE",
                "solver_status": problem.common_status, "solver_stages": problem.stages,
                "violations": required["violations"] or [{"code": "candidate_bid_budget_or_locks"}],
                "missing_required": required["missing_required"], "candidate_count": len(problem.options),
                "global_confirmed_maximum": confirmed["maximum"], "global_confirmed_usage": confirmed}
    by_strategy = {}
    for name in (strategy, *(item for item in STRATEGIES if item != strategy)):
        solution = problem.solve(name)
        points = solution["allocations"]
        plan, issues, options = validate_selection(ctx, states, evidence, held, policy, points, locks, floors)
        independent_max = fixed_selection_maximum(options, policy, locks)
        if issues or not options or independent_max > sum(points.values()):
            raise RuntimeError("joint_mileage_independent_verification_failed")
        usage = usage_fields(policy.budget, sum(points.values()),
                             tuple(solution["maximum_usage_bounds"][key] for key in ("lower", "upper")),
                             fixed=independent_max, confirmed=confirmed)
        by_strategy[name] = {**solution, **usage, "strategy_type": name, "planned_credits": plan["credits"],
                             "timetable": plan, "application_count": len(points),
                             "required_allocations": sorted(option.choice.course for option in options
                                                            if option.choice.course in ctx.required),
                             "scenario_sensitivity": solution["scenario_scores"],
                             "fixed_selection_maximum": independent_max,
                             "remaining_reasons": ["eligible_section_capacity_and_user_constraints"]
                             if solution["unavoidable_remaining_mileage"] else []}
    result = format_strategies(ctx, states, evidence, held, strategy, by_strategy[strategy],
                               by_strategy, len(problem.options), joint=True)
    return {**result, "candidate_coverage": {"official": len(ctx.options), "joint": len(problem.options),
                                            "dropped_for_ranking": 0, "conflict_pairs": len(problem.conflicts)}}
