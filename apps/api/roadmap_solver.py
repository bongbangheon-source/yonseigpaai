"""Plan course and semester choices with lexicographic CP-SAT objectives."""

from collections import defaultdict
from dataclasses import dataclass, field
from time import perf_counter

from apps.api.planning import hundredths, solver_options
from apps.api.review_evidence import score_bonus
from apps.api.roadmap_inputs import term_index
from apps.api.roadmap_personalization import interest_score
from apps.api.roadmap_prerequisites import add_section_constraints, planning_context
from apps.api.roadmap_timing import constrain_observed_times


@dataclass(frozen=True)
class Goal:
    id: str
    target: int
    amounts: dict[str, int]
    kind: str
    areas: dict[str, tuple[int, dict[str, int]]] = field(default_factory=dict)


@dataclass(frozen=True)
class CrossLimit:
    credits_left: int
    count_left: int | None
    awards: dict[str, tuple[int, bool]]
    controlled_goals: frozenset[str]


def recognized_options(model, variables, ceilings):
    credits_by_goal = {}
    for ceiling in ceilings:
        recognition = {key: model.new_bool_var(f"recognized:{key}") for key in ceiling.awards}
        for key, value in recognition.items():
            model.add(value <= variables[key])
        model.add(sum(ceiling.awards[key][0] * value for key, value in recognition.items()) <= ceiling.credits_left)
        if ceiling.count_left is not None:
            model.add(sum(value for key, value in recognition.items() if ceiling.awards[key][1]) <= ceiling.count_left)
        for goal in ceiling.controlled_goals:
            credits_by_goal.setdefault(goal, {}).update(recognition)
    return credits_by_goal


def prerequisite_constraints(model, variables, by_code, prerequisites, completed, aliases):
    cautions = []
    for rule in prerequisites:
        if not rule.verified:
            continue
        equivalents = {rule.predecessor, *aliases.get(rule.predecessor, ())}
        if equivalents & completed:
            continue
        for option in by_code[rule.course]:
            choices = [variables[before.course.id] for code in equivalents for before in by_code[code]
                       if term_index(before.course.term) < term_index(option.course.term)]
            chosen = variables[option.course.id]
            if rule.kind == "required":
                model.add(chosen <= sum(choices))
            else:
                missing = model.new_bool_var(f"recommended:{rule.predecessor}:{option.course.id}")
                model.add(chosen <= sum(choices) + missing)
                cautions.append(missing)
    return cautions


def bound_interchangeable(candidates, terms, goals, settings, entrances, previous, prior_schedules, ceilings):
    """Keep enough equal-risk, equal-effect codes to fill all term caps."""
    if not entrances or settings.review_priority:
        return candidates
    by_code = defaultdict(list)
    for option in candidates:
        by_code[option.course.code].append(option)
    explicitly_ranked = settings.required | settings.preferred | settings.preferred_terms.keys()
    locked_options = set().union(*(ceiling.awards.keys() for ceiling in ceilings), *previous)
    locked_codes = {code for schedule in prior_schedules for code, _ in schedule}
    weights = defaultdict(list)
    for goal in goals:
        for key, weight in goal.amounts.items():
            weights[key].append((goal.id, "", weight))
        for area, (_, members) in goal.areas.items():
            for key, weight in members.items():
                weights[key].append((goal.id, area, weight))
    groups = defaultdict(list)
    limits = {}
    for code, options in by_code.items():
        if code in explicitly_ranked or code in locked_codes or any(
            row.course.id not in entrances or row.section_ids or not row.course.credits
            or row.course.repeatable or row.course.id in locked_options for row in options
        ):
            continue
        ordered = sorted(options, key=lambda row: term_index(row.course.term))
        if len({row.course.term for row in ordered}) != len(ordered):
            continue
        # Only a candidate's contribution to an unmet rule can change feasibility.
        # Preserve advanced-level demand separately because the balanced objective also uses it.
        signature = tuple((row.course.term, row.course.credits, row.course.level in {3, 4},
                           row.evidence, row.campuses, tuple(weights[row.course.id])) for row in ordered)
        groups[signature].append(code)
        limits[signature] = sum(int(terms[row.course.term]["effective"] // row.course.credits) for row in ordered)
    removed = {code for signature, codes in groups.items() for code in sorted(codes)[limits[signature]:]}
    return [row for row in candidates if row.course.code not in removed]


def optimize(candidates, terms, goals, settings, prerequisites, completed, aliases, variant,
             *, full, previous=(), prior_schedules=(), ceilings=(), seconds=2.0, prerequisite_context=None,
             interchangeable=(), feasibility_only=False, hint=None, seed=0, reduce=True, nonempty=False, refinement=None):
    from ortools.sat.python import cp_model

    model_start = perf_counter()
    if reduce and not prerequisites and not any(row.prerequisite_rules or row.course.prerequisites for row in candidates):
        candidates = bound_interchangeable(candidates, terms, goals, settings, interchangeable,
                                            previous, prior_schedules, ceilings)
    model = cp_model.CpModel()
    variables = {row.course.id: model.new_bool_var(row.course.id) for row in candidates}
    if nonempty:
        model.add_bool_or(variables.values())
    by_code, by_term, by_slot = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in candidates:
        by_code[row.course.code].append(row)
        by_term[row.course.term].append(row)
        by_slot[(row.course.code, row.course.term)].append(variables[row.course.id])
    constrain_observed_times(model, variables, candidates)
    chapel = defaultdict(list)
    for options in by_code.values():
        if all(option.course.repeatable for option in options):
            for option in options:
                chapel[option.course.term].append(variables[option.course.id])
        else:
            model.add_at_most_one(variables[option.course.id] for option in options)
    for options in chapel.values():
        model.add_at_most_one(options)
    for code in sorted(settings.required - completed):
        model.add_bool_or([variables[row.course.id] for row in by_code[code]])
    for code, term in settings.fixed_terms.items():
        model.add_bool_or(by_slot[(code, term)])
    required_codes = {row.course.code for row in candidates
                      if any(goal.kind == "course" and row.course.id in goal.amounts for goal in goals)}
    advisories = prerequisite_constraints(model, variables, by_code, prerequisites, completed, aliases)
    prerequisite_context = prerequisite_context or planning_context(completed)
    uncertain = []
    for row in candidates:
        if row.prerequisite_rules:
            for strength, caution in add_section_constraints(model, variables, by_code, row, prerequisite_context):
                (uncertain if strength == "required" else advisories).append(caution)
            continue
        for required in row.course.prerequisites:
            if required not in completed:
                model.add(variables[row.course.id] <= sum(variables[prior.course.id] for prior in by_code[required]
                          if term_index(prior.course.term) < term_index(row.course.term)))
    loads = {}
    for term, cap in terms.items():
        selected_credits = sum(hundredths(row.course.credits) * variables[row.course.id] for row in by_term[term])
        model.add_linear_constraint(selected_credits, hundredths(cap.get("minimum", 0)), hundredths(cap["effective"]))
        loads[term] = selected_credits
    recognition = recognized_options(model, variables, ceilings)
    missing_courses, missing_credits = [], []
    for goal in goals:
        controls = recognition.get(goal.id, {})
        if goal.kind == "area":
            achieved = []
            for area, (shortfall, amounts) in goal.areas.items():
                complete = model.new_bool_var(f"{goal.id}:{area}")
                model.add(sum(weight * variables[key] for key, weight in amounts.items() if key in variables) >= shortfall).only_enforce_if(
                    complete
                )
                achieved.append(complete)
            contribution = sum(achieved)
        else:
            contribution = sum(weight * controls.get(key, variables[key])
                               for key, weight in goal.amounts.items() if key in variables)
        if full:
            model.add(contribution >= goal.target)
        else:
            deficit = model.new_int_var(0, goal.target, f"remaining:{goal.id}")
            model.add(contribution + deficit >= goal.target)
            (missing_courses if goal.kind in {"course", "area"} else missing_credits).append(deficit)
    for selected in previous:
        model.add(sum((1 - variable if key in selected else variable) for key, variable in variables.items()) >= 1)
    for schedule in prior_schedules:
        model.add(sum(1 - sum(group) if key in schedule else sum(group) for key, group in by_slot.items()) >= 1)
    if hint is not None:
        for key, variable in variables.items():
            model.add_hint(variable, int(key in hint))
    if feasibility_only:
        model_seconds = perf_counter() - model_start
        start = perf_counter()
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = seed
        solver.parameters.max_time_in_seconds = max(0, seconds)
        solver.parameters.stop_after_first_solution = True
        state = solver.solve(model)
        selected = (frozenset(key for key, var in variables.items() if solver.value(var))
                    if state in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None)
        result = "FEASIBLE" if selected is not None else solver.status_name(state)
        return {"selected": selected, "status": result, "optimal": False, "stages": [result],
                "model_seconds": model_seconds, "solution_status": result if selected is not None else None,
                "time_limited": result == "UNKNOWN", "variables": len(model.proto.variables),
                "constraints": len(model.proto.constraints), "solve_seconds": perf_counter() - start}
    deviations = []
    last = model.new_int_var(0, len(terms), "last_term")
    for index, (term, cap) in enumerate(terms.items(), 1):
        if not by_term[term]:
            continue
        used = model.new_bool_var(f"active:{term}")
        model.add_max_equality(used, [variables[row.course.id] for row in by_term[term]])
        model.add(last >= index).only_enforce_if(used)
        if cap["desired"] is not None:
            deviation = model.new_int_var(0, 4000, f"deviation:{term}")
            model.add_abs_equality(deviation, loads[term] - hundredths(cap["desired"]))
            deviations.append(deviation)
    high_load = model.new_int_var(0, 4000, "peak_credit_load")
    model.add_max_equality(high_load, list(loads.values()) or [0])
    high_demand = model.new_int_var(0, 4000, "peak_required_or_advanced")
    model.add_max_equality(high_demand, [sum(
        hundredths(row.course.credits) * variables[row.course.id] for row in rows
        if row.course.level in {3, 4} or row.course.code in required_codes
    ) for rows in by_term.values()] or [0])
    period_order = {term: index for index, term in enumerate(terms)}
    early = sum(period_order[row.course.term] * variables[row.course.id] for row in candidates
                if settings.early_required and row.course.code in required_codes)
    risk = sum({"CONFIRMED": 0, "HISTORICALLY_SUPPORTED": 1, "ARCHIVE_OBSERVED": 2, "LIMITED_EVIDENCE": 3}[row.evidence]
               * variables[row.course.id] for row in candidates)
    preferred = sum(variables[row.course.id] * (
        int(row.course.code in settings.preferred)
        + int(settings.preferred_terms.get(row.course.code) == row.course.term)
        + int(settings.preferred_campus is not None and settings.preferred_campus in row.campuses)
    ) for row in candidates)
    if variant == "earliest":
        priorities = [last, sum(loads.values()), early, risk, -preferred, sum(advisories), high_load]
    elif variant == "balanced":
        priorities = [sum(loads.values()), high_load, high_demand, sum(deviations), last, risk, -preferred, sum(advisories), early]
    else:
        priorities = [sum(loads.values()), risk, early, last, -preferred, sum(advisories), high_load]
    if refinement is not None:
        interest = sum(points * variables[row.course.id] for row in candidates
                       if (points := interest_score(row.course.code, row.title, settings.interests)))
        early_advanced = sum(period_order[row.course.term] * variables[row.course.id]
                             for row in candidates if row.course.level in {3, 4}) if settings.early_advanced else 0
        retention = sum(sum(by_slot[key]) for key in refinement) if settings.minimize_changes else 0
        final_load = loads.get(settings.target_term, 0) if settings.light_final_term else 0
        priorities = [risk, -preferred, sum(deviations), final_load, -interest, -retention, early_advanced, *priorities]
    evaluation = sum(bonus * hundredths(row.course.credits) * variables[row.course.id]
                     for row in candidates if (bonus := score_bonus(row.review_score))) if settings.review_priority else 0
    # The maximum possible credit deficit bounds the lower-priority term exactly.
    # Each one-unit improvement in missing course/area requirements still wins.
    credit_deficit_bound = sum(goal.target for goal in goals if goal.kind == "credit")
    coverage = (credit_deficit_bound + 1) * sum(missing_courses) + sum(missing_credits)
    objective_order = [coverage, sum(uncertain), *priorities, -evaluation]
    model_seconds = perf_counter() - model_start
    start = perf_counter()
    previous_solution = None
    stages = []
    solution_status = None
    for expression in objective_order:
        if type(expression) is int:
            continue
        remaining = seconds - (perf_counter() - start)
        if remaining <= 0:
            break
        model.minimize(expression)
        solver, state = solver_options(cp_model, model, seconds=remaining, seed=seed)
        stages.append(solver.status_name(state))
        if state not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            break
        previous_solution = frozenset(key for key, var in variables.items() if solver.value(var))
        solution_status = solver.status_name(state)
        if state != cp_model.OPTIMAL:
            break
        model.add(expression == solver.value(expression))
        model.clear_hints()
        for key, variable in variables.items():
            model.add_hint(variable, int(key in previous_solution))
    non_constant = sum(type(item) is not int for item in objective_order)
    optimal = len(stages) == non_constant and all(stage == "OPTIMAL" for stage in stages)
    return {"selected": previous_solution, "status": stages[-1] if stages else "UNKNOWN",
            "optimal": optimal, "stages": stages, "model_seconds": model_seconds,
            "solution_status": "OPTIMAL" if optimal else "FEASIBLE" if solution_status else None,
            "time_limited": (not optimal and (not stages or stages[-1] in {"UNKNOWN", "FEASIBLE", "OPTIMAL"})),
            "variables": len(model.proto.variables), "constraints": len(model.proto.constraints),
            "solve_seconds": perf_counter() - start}
