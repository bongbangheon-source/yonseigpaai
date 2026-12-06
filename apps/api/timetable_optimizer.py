"""Bounded CP-SAT search over official lecture/lab combinations."""

from collections import defaultdict
from itertools import combinations
from time import perf_counter

from apps.api.personal_timetable import MODES, pair_violations, validate_timetable
from apps.api.planning import hundredths, solver_options, timetable_selection_model
from apps.api.review_evidence import score_bonus

RETURNABLE = {"VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"}


def preference_cost(option, settings):
    row, section = option.row, option.section
    weekly = [block for block in section.meetings if not block.date and block.mode != "video_free"]
    return (
        int(bool(settings.preferred_campus and row["campus"] != settings.preferred_campus))
        + int(bool(settings.preferred_mode and section.meetings
                   and any((block.mode == "campus") != (settings.preferred_mode == "campus") for block in weekly)))
        + sum(block.day in settings.preferred_free_days for block in weekly)
        + sum(bool(settings.preferred_hours and
                   (block.start < settings.preferred_hours.start or block.end > settings.preferred_hours.end))
              for block in weekly)
        + sum(bool(settings.lunch and block.start < settings.lunch.end and settings.lunch.start < block.end)
              for block in weekly)
        - int(section.course in settings.preferred)
        - int(section.id in map(str, settings.preferred_sections))
        - int(bool(settings.preferred_instructors.intersection(row["instructor_names"])))
    )


def daily_model(model, options, chosen, settings, conflicts):
    days = defaultdict(list)
    for option in options:
        for block in option.section.meetings:
            if not block.date and block.mode not in {"video_free", "exam"}:
                days[block.day].append((block, option.section.id))
    attendance, gaps, stays, campuses, preferred_days, adjacent, advanced_load = [], [], [], [], [], [], []
    for day, entries in sorted(days.items()):
        ids = sorted({key for _, key in entries})
        active = model.new_bool_var(f"day_{day}")
        model.add_max_equality(active, [chosen[key] for key in ids])
        if day in settings.preferred_free_days:
            preferred_days.append(active)
        physical = defaultdict(set)
        for block, key in entries:
            if block.mode == "campus" and block.campus:
                physical[block.campus].add(key)
        if physical:
            at_campus = model.new_bool_var(f"attendance_{day}")
            model.add_max_equality(at_campus, [chosen[key] for key in sorted(set.union(*physical.values()))])
            attendance.append(at_campus)
            for campus, subset in sorted(physical.items()):
                presence = model.new_bool_var(f"{campus}_{day}")
                model.add_max_equality(presence, [chosen[key] for key in sorted(subset)])
                campuses.append(presence)
        duration = sum((block.end - block.start) * chosen[key] for block, key in entries)
        if settings.max_daily_minutes is not None:
            model.add(duration <= settings.max_daily_minutes)
        if settings.max_daily_courses is not None:
            model.add(sum(chosen[key] for key in ids) <= settings.max_daily_courses)
        first, last = (model.new_int_var(0, 1440, f"{name}_{day}") for name in ("first", "last"))
        model.add_min_equality(first, [1440 - (1440 - block.start) * chosen[key] for block, key in entries])
        model.add_max_equality(last, [block.end * chosen[key] for block, key in entries])
        span = last - first + 1440 * (1 - active)
        stays.append(span)
        lunch_gap = 0
        if settings.lunch:
            lunch = settings.lunch
            left = model.new_int_var(lunch.start, 1440, f"lunch_left_{day}")
            right = model.new_int_var(0, lunch.end, f"lunch_right_{day}")
            embedded = model.new_int_var(0, lunch.end - lunch.start, f"lunch_embedded_{day}")
            model.add_max_equality(left, [first, lunch.start])
            model.add_min_equality(right, [last, lunch.end])
            model.add_max_equality(embedded, [0, right - left])
            occupied = sum(max(0, min(block.end, lunch.end) - max(block.start, lunch.start)) * chosen[key]
                           for block, key in entries)
            lunch_gap = embedded - occupied
        gaps.append(span - duration - lunch_gap)
        if settings.consecutive != "neutral":
            near = {(first_id, last_id) for (a, first_id), (b, last_id) in combinations(entries, 2)
                    if first_id != last_id and frozenset((first_id, last_id)) not in conflicts
                    and (0 <= a.start - b.end <= 20 or 0 <= b.start - a.end <= 20)}
            for i, (first_id, last_id) in enumerate(sorted(near)):
                joined = model.new_bool_var(f"joined_{day}_{i}")
                model.add_min_equality(joined, [chosen[first_id], chosen[last_id]])
                adjacent.append(joined)
        upper = [chosen[option.section.id] for option in options if option.section.id in ids
                 and option.section.course[3] in "34"]
        if upper:
            excess = model.new_int_var(0, len(upper), f"advanced_load_{day}")
            model.add_max_equality(excess, [0, sum(upper) - 1])
            advanced_load.append(excess)
    if settings.max_attendance_days is not None:
        model.add(sum(attendance) <= settings.max_attendance_days)
    return tuple(map(sum, (attendance, gaps, stays, campuses, preferred_days, adjacent, advanced_load)))


def objectives(model, chosen, credits, options, ctx, conflicts):
    settings = ctx.settings
    cap = hundredths(ctx.term_cap["effective"])
    target = hundredths(settings.target) if settings.target is not None else cap
    distance = model.new_int_var(0, max(cap, target), "target_distance")
    model.add_abs_equality(distance, credits - target)
    shortfalls = []
    for name, desired, value in (
        ("major", settings.major_target, lambda option: option.major_units),
        ("advanced", settings.advanced_target, lambda option: hundredths(option.section.credits)
         if option.section.course[3] in "34" else 0),
    ):
        if desired:
            target_units = hundredths(desired)
            shortfall = model.new_int_var(0, target_units, f"{name}_shortfall")
            model.add_max_equality(shortfall, [0, target_units - sum(
                value(option) * chosen[option.section.id] for option in options)])
            shortfalls.append(shortfall)
    academic = sum(option.audit_units * chosen[option.section.id] for option in options)
    uncertainty = sum(len(option.warnings) * chosen[option.section.id] for option in options)
    preference = sum(preference_cost(option, settings) * chosen[option.section.id] for option in options)
    days, gaps, stays, campuses, free_days, adjacent, overload = daily_model(
        model, options, chosen, settings, conflicts)
    if settings.consecutive == "prefer":
        preference -= adjacent
    if settings.consecutive == "avoid":
        preference += adjacent
    evaluation = sum(bonus * hundredths(row.section.credits) * chosen[row.section.id]
                     for row in options if (bonus := score_bonus(row.review_score))) if settings.review_priority else 0
    common = [sum(shortfalls), distance, uncertainty, preference + overload, -evaluation]
    time = [gaps, stays, campuses - days]
    return {
        "graduation": [sum(shortfalls), -academic, *common[1:], days, *time],
        "free_days": [*common, free_days, days, -academic, *time],
        "compact": [*common, *time, days, -academic],
    }


def bounded_lex(cp_model, model, chosen, stages, deadline):
    current, statuses = None, []
    for score in (item for item in stages if not isinstance(item, int)):
        remaining = deadline - perf_counter()
        if remaining <= 0:
            statuses.append("UNKNOWN")
            break
        model.minimize(score)
        solver, status = solver_options(cp_model, model, seconds=remaining)
        name = solver.status_name(status)
        statuses.append(name)
        if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
            break
        current = [key for key, variable in chosen.items() if solver.boolean_value(variable)]
        if status != cp_model.OPTIMAL:
            break
        model.add(score == solver.value(score))
    return current, statuses or ["UNKNOWN"]


def timetable_model(cp_model, options, ctx, conflicts):
    model, selected, credits = timetable_selection_model(
        cp_model, [item.section for item in options], (), conflicts, ctx.settings.minimum,
        ctx.term_cap["effective"])
    selected_by_course = defaultdict(list)
    use_by_course = defaultdict(list)
    for row in options:
        selected_by_course[row.section.course].append(selected[row.section.id])
    for code in sorted(ctx.required):
        group = {code, *ctx.substitutes.get(code, ())}
        assignments = []
        for candidate in sorted(group.intersection(selected_by_course)):
            assigned = model.new_bool_var(f"required_{code}_{candidate}")
            assignments.append(assigned)
            use_by_course[candidate].append(assigned)
        model.add(sum(assignments) == 1)
    for code, uses in use_by_course.items():
        model.add(sum(uses) <= sum(selected_by_course[code]))
    for key in sorted(ctx.required_sections):
        model.add(selected[key] == 1 if key in selected else False)
    return model, selected, credits


def conflict_graph(options, settings):
    conflicts = {}
    for first, second in combinations(options, 2):
        issues = pair_violations(first, second, settings)
        if issues and first.section.course != second.section.course:
            conflicts[(first.section.id, second.section.id)] = issues
    return conflicts


def solve_timetables(ctx, *, started):
    from ortools.sat.python import cp_model

    options = sorted((row for row in ctx.options.values() if not ctx.excluded[row.section.id]),
                     key=lambda row: row.section.id)
    if len(options) > 200:
        result = validate_timetable(ctx, sorted(ctx.required_sections))
        return {**result, "status": "INDETERMINATE", "solver_status": "NOT_RUN", "alternatives": [],
                "search_issues": ["eligible_candidate_limit"]}
    graph_started = perf_counter()
    conflicts = conflict_graph(options, ctx.settings)
    forbidden = {frozenset(pair) for pair in conflicts}
    graph_time = perf_counter() - graph_started
    alternatives, attempts, durations = [], [], {}
    for mode in MODES:
        built = perf_counter()
        model, selected, credits = timetable_model(cp_model, options, ctx, conflicts)
        for previous in alternatives:
            ids = set(previous["selected_ids"])
            model.add(sum(1 - var if key in ids else var for key, var in selected.items()) >= 1)
        scores = objectives(model, selected, credits, options, ctx, forbidden)[mode]
        solving = perf_counter()
        ids, stages = bounded_lex(cp_model, model, selected, scores, solving + 1.45)
        checking = perf_counter()
        raw_status = stages[-1]
        attempts.append({"strategy": mode, "status": raw_status, "stages": stages})
        if ids is not None:
            checked = validate_timetable(ctx, ids)
            if checked["status"] in RETURNABLE:
                alternatives.append({**checked, "strategy": mode, "solver_status": raw_status,
                                     "solver_stages": stages, "optimal": all(stage == "OPTIMAL" for stage in stages)})
            else:
                attempts[-1]["independent_rejected"] = True
        durations[mode] = {"model_ms": round((solving - built) * 1000, 2),
                           "solve_ms": round((checking - solving) * 1000, 2),
                           "validate_ms": round((perf_counter() - checking) * 1000, 2)}
        if ids is None and raw_status == "INFEASIBLE":
            break
    result = alternatives[0] if alternatives else validate_timetable(ctx, sorted(ctx.required_sections))
    details = {}
    if not alternatives:
        proven = any(attempt["status"] == "INFEASIBLE" for attempt in attempts)
        pair_details = [issue for pair, issues in conflicts.items()
                        if ctx.required_sections.intersection(pair)
                        or all(ctx.options[key].section.course in ctx.required for key in pair)
                        for issue in issues][:20]
        state = result["status"]
        if not proven or any(attempt.get("independent_rejected") for attempt in attempts):
            state = "INDETERMINATE"
        elif state != "PARTIAL_TIMETABLE":
            state = "INFEASIBLE"
        details = {"status": state, "solver_status": attempts[-1]["status"], "blocking_pairs": pair_details,
                   "search_issues": ["hard_constraints_incompatible" if proven else "search_unresolved"],
                   "replacement_candidates": {key: [option.section.id for option in options
                                                    if option.section.course == ctx.options[key].section.course
                                                    and option.section.id != key]
                                              for key in sorted(ctx.required_sections & ctx.options.keys())}}
        if state == "PARTIAL_TIMETABLE":
            details["search_issues"] = ["required_course_offering_or_evidence_missing"]
    return {**result, **details, "alternatives": alternatives, "solver_attempts": attempts,
            "performance": {"rows": len(ctx.options), "eligible": len(options), "conflict_pairs": len(conflicts),
                            "conflict_graph_ms": round(graph_time * 1000, 2), "strategies": durations,
                            "optimization_ms": round((perf_counter() - started) * 1000, 2)}}
