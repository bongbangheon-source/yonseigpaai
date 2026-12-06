"""Validate actual section selections against student and timetable constraints."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal
from itertools import combinations, pairwise
from time import perf_counter

from apps.api.a13_adopted import MAJOR_CATEGORIES
from apps.api.academic_context import credit_for, equivalences, progression_for
from apps.api.credit_engine import PENDING
from apps.api.graduation_engine import CourseFact
from apps.api.personal_roadmap import (
    audit_for,
    plan_signature,
    profile_state,
    term_limits,
)
from apps.api.planning import meeting_conflict_reason
from apps.api.review_catalog import syllabus_facts
from apps.api.review_evidence import comparison
from apps.api.roadmap_inputs import PersonalRoadmapRequest, digest, term_index
from apps.api.section_eligibility import (
    retake_status,
    section_eligibility,
    student_registration_facts,
)
from apps.api.timetable_inputs import (
    SHUTTLE,
    PersonalTimetableRequest,
    option_from_section,
)

VERSION = "official-timetable-v2"
MODES = ("graduation", "free_days", "compact")
ZERO = Decimal(0)


@dataclass(frozen=True)
class Context:
    profile: dict
    scope: dict
    settings: PersonalTimetableRequest
    options: dict
    excluded: dict
    term_cap: dict
    basis: list
    audit: dict
    retakable: dict
    required: frozenset
    substitutes: dict
    required_sections: frozenset
    roadmap: dict | None
    signature: dict
    warnings: tuple[str, ...]
    eligibility: dict = field(default_factory=dict)


def academic_settings(settings, roadmap):
    stored = (roadmap or {}).get("settings", {})
    planned = next((term for term in (roadmap or {}).get("plan", {}).get("terms", [])
                    if term["term"] == settings.term), None)
    cap = settings.maximum
    if planned is not None:
        maximum = Decimal(planned["maximum"])
        cap = min(cap, maximum) if cap is not None else maximum
    return PersonalRoadmapRequest(
        target_term=settings.term, terms=[{"term": settings.term, "cap": cap}],
        route=settings.route or stored.get("route"), recognition=settings.recognition or stored.get("recognition"),
        include_in_progress=False,
    )


def as_attempt(option, retakable):
    old = retakable.get(option.section.course)
    return CourseFact(
        id=f"timetable:{option.section.id}", course_code=option.section.course,
        course_name=option.row["name"], term=option.row["term"], credits=option.section.credits,
        institution="yonsei", grade="P", status="completed", category=option.row["category"],
        level=int(option.section.course[3]), retake="exception" if old else None,
        retake_group=old.retake_group if old else None, attempt_no=2 if old else None,
        previous_grade_finalized=True if old else None,
    )


def busy_constraints(option, settings):
    issues = set()
    for block in option.section.meetings:
        if block.day in settings.free_days:
            issues.add("blocked_day")
        for window in settings.unavailable:
            if block.day == window.day and window.start < block.end and block.start < window.end:
                issues.add("unavailable_time")
        if settings.hours and (block.start < settings.hours.start or block.end > settings.hours.end):
            issues.add("outside_allowed_hours")
        if settings.lunch_required and settings.lunch.start < block.end and block.start < settings.lunch.end:
            issues.add("lunch_required")
    regular = [block for block in option.section.meetings if block.mode != "exam"]
    if any(meeting_conflict_reason(a, b, settings.travel_minutes, same_campus=settings.building_minutes,
                                   minimum_break=settings.minimum_break_minutes)
           for a, b in combinations(regular, 2)):
        issues.add("bundle_internal_overlap")
    return issues


def section_exclusions(option, settings, completed, blocked, retakable, archived_ids):
    section, row = option.section, option.row
    reasons = busy_constraints(option, settings)
    teamwork = syllabus_facts(row)["teamwork"]
    if settings.teamwork_policy != "any" and teamwork is True:
        reasons.add("teamwork_required")
    if settings.teamwork_policy == "verified_none" and teamwork is None:
        reasons.add("teamwork_unknown")
    if not section.eligible:
        reasons.add("cancelled" if section.status == "cancelled" else "official_observation_stale")
    if section.id in map(str, settings.excluded_sections) or section.course in settings.excluded:
        reasons.add("user_excluded")
    if settings.campus_only and settings.campus_only != row["campus"]:
        reasons.add("campus_excluded")
    if set(row["instructor_names"]) & settings.excluded_instructors:
        reasons.add("instructor_excluded")
    if section.course in completed:
        reasons.add("already_completed" if section.course not in settings.retake else "retake_unverified")
    if section.course in blocked or section.course in retakable and section.course not in settings.retake:
        reasons.add("retake_or_existing_registration")
    if archived_ids and section.id not in archived_ids:
        reasons.add("roadmap_section_scope")
    if not section.timing_known and not settings.allow_unverified_schedule:
        reasons.add("class_time_unknown")
    if not settings.allow_unknown_exams and "exam_time_unverified" in option.warnings:
        reasons.add("exam_time_unverified")
    if not settings.allow_live and any(block.mode == "live" for block in section.meetings):
        reasons.add("live_excluded")
    if not settings.allow_live and row["delivery_state"] in {"unverified", "mixed"}:
        reasons.add("delivery_unverified")
    return sorted(reasons)


def build_context(profile, rows, scope, settings, roadmap=None, *, reviews=None, phase=None):
    phase = phase or settings.registration_phase
    academic = academic_settings(settings, roadmap)
    earlier, booked = [], []
    for row in profile["courses"]:
        if term_index(row["term"]) < term_index(settings.term):
            earlier.append(row)
        elif row["term"] == settings.term and row["status"] in PENDING:
            booked.append(CourseFact.model_validate(row))
    snapshot = {**profile, "courses": earlier}
    facts, basis, _, audit, _, completed, blocked, retakable = profile_state(snapshot, academic)
    cap = term_limits(academic, snapshot, facts + booked, audit)[settings.term]
    planned_term = next((item for item in (roadmap or {}).get("plan", {}).get("terms", ())
                         if item["term"] == settings.term), None)
    planned = (planned_term or {}).get("courses", [])
    stored = (roadmap or {}).get("settings", {})
    if roadmap:
        settings = settings.model_copy(update={
            "preferred": settings.preferred | frozenset(stored.get("preferred", [])),
            "excluded": settings.excluded | frozenset(stored.get("excluded", [])),
            "preferred_campus": settings.preferred_campus or stored.get("preferred_campus"),
            "campus_only": settings.campus_only or stored.get("campus_only"),
        })
    if planned_term is not None:
        maximum = min(cap["maximum"], Decimal(planned_term["maximum"]))
        cap = {**cap, "maximum": maximum, "effective": max(ZERO, maximum - cap["existing_load"])}
    if settings.target is None and planned_term is not None and planned_term.get("desired") is not None:
        settings = settings.model_copy(update={"target": Decimal(planned_term["desired"])})
    warnings = list(cap["issues"])
    if booked or settings.unidentified_pending_credits:
        warnings.append("existing_registration_times_unverified")
    if profile["incomplete_records"] or not audit["assessment"]:
        warnings.append("academic_record_or_rule_unverified")
    if any(row["status"] in PENDING for row in earlier):
        warnings.append("prior_pending_credits_unverified")
    if audit.get("warnings"):
        warnings.append("academic_record_or_rule_unverified")
    required = settings.required | {item["code"] for item in planned}
    if roadmap and not planned_term:
        warnings.append("roadmap_term_not_planned")
    if planned_term and planned_term.get("mode", "regular") != "regular":
        cap = {**cap, "effective": ZERO}
        warnings.append("roadmap_term_unavailable")
    expected = {item["code"]: set(item["section_ids"]) for item in planned if item.get("section_ids")}
    substitutes = {code: set(values) for code, values in audit.get("course_substitutions", {}).items()
                   if settings.allow_substitutions and code in required}
    blocked |= {row.course_code for row in booked}
    options, excluded, contribution, access = {}, {}, {}, {}
    student_facts = student_registration_facts(profile, settings.term)
    student_facts["in_progress"] = {item.course_code for item in booked} or None
    year = progression_for(profile, settings.term, scope.get("latest_observed_term"))
    fixed = {str(key) for key in settings.fixed_sections}
    for row in rows:
        option = option_from_section(row)
        code = option.section.course
        reasons = section_exclusions(option, settings, completed, blocked, retakable, expected.get(code))
        evidence = section_eligibility(row, completed=completed, year=None if option.section.id in fixed else year,
                                       phase=phase, registration_required=True, registration_at=settings.registration_at,
                                       facts={**student_facts, "is_retake": retake_status(
                                           row, earlier, complete=student_facts["transcript_complete"] is True
                                           and not profile["incomplete_records"], relations=equivalences(profile),
                                       )},
                                       records_incomplete=bool(profile["incomplete_records"]))
        access[option.section.id] = evidence
        reasons = sorted(set(reasons) | set(evidence["reasons"]))
        excluded[option.section.id] = reasons
        if reasons:
            options[option.section.id] = option
            continue
        key = (code, row["category"], option.section.credits)
        if key not in contribution:
            assumed = as_attempt(option, retakable)
            evaluated = audit_for(snapshot, academic, basis + [assumed])
            trace = next((entry for entry in evaluated.get("credit_trace", ()) if entry["id"] == assumed.id), {})
            major_units = int(option.section.credits * 100) if trace.get("normalized_category") in MAJOR_CATEGORIES else 0
            requirement_count = sum(entry["id"] not in {"total", "major", "liberal", "advanced"}
                                    and Decimal(entry["confirmed"]) > 0 for entry in trace.get("rules", ()))
            contribution[key] = (major_units, requirement_count)
        major, amount = contribution[key]
        evaluation = reviews.score(code, settings.term,
                                   settings.review_weights.model_dump() if settings.review_weights else None,
                                   section=row) if reviews else None
        options[option.section.id] = replace(option, major_units=major, audit_units=amount, review_score=evaluation)
    signature = plan_signature(profile, {"term": scope["term"], "rows": rows})
    signature["rules_version"] = digest([signature["rules_version"], VERSION, phase,
                                         [row.get("registration_rules", []) for row in rows]])
    signature["roadmap_version"] = digest({**roadmap, "id": str(roadmap["id"])} if roadmap else None)
    return Context(snapshot, scope, settings, options, excluded, cap, basis, audit, retakable,
                   frozenset(required), substitutes, frozenset(fixed), roadmap,
                   signature, tuple(sorted(set(warnings))), access)


def pair_violations(first, second, settings):
    if first.section.course == second.section.course:
        return [{"code": "duplicate_course", "sections": [first.section.id, second.section.id]}]
    issues = []
    for a in first.section.meetings:
        for b in second.section.meetings:
            code = meeting_conflict_reason(a, b, settings.travel_minutes, same_campus=settings.building_minutes,
                                           minimum_break=settings.minimum_break_minutes)
            if code:
                issues.append({"code": code, "sections": [first.section.id, second.section.id],
                               "courses": [first.section.course, second.section.course],
                               "day": a.day, "date": a.date or b.date,
                               "intervals": [[a.start, a.end], [b.start, b.end]]})
    return issues


def weekly_metrics(selected, lunch=None):
    grouped = defaultdict(list)
    for option in selected:
        for block in option.section.meetings:
            if block.mode not in {"exam", "video_free"} and not block.date:
                grouped[block.day].append((block, option))
    days, minutes, gaps, lunch_minutes, transitions, adjacent = set(), 0, 0, 0, 0, 0
    longest_stay, daily_counts = 0, {}
    starts, ends = [], []
    for day, entries in sorted(grouped.items()):
        entries.sort(key=lambda pair: (pair[0].start, pair[0].end))
        first, last = entries[0][0], entries[-1][0]
        starts.append(first.start)
        ends.append(last.end)
        daily_counts[day] = len({entry[1].section.course for entry in entries})
        longest_stay = max(longest_stay, last.end - first.start)
        minutes += sum(block.end - block.start for block, _ in entries)
        if any(block.mode == "campus" for block, _ in entries):
            days.add(day)
        for (before, _), (after, _) in pairwise(entries):
            if before.end < after.start:
                gaps += after.start - before.end
                if lunch:
                    lunch_minutes += max(0, min(after.start, lunch.end) - max(before.end, lunch.start))
            adjacent += int(0 <= after.start - before.end <= 20 and before.campus is not None
                            and after.campus is not None and (not before.room or before.room != after.room))
        locations = [block.campus for block, _ in entries if block.campus]
        transitions += sum(a != b for a, b in pairwise(locations))
    return {"attendance_days": len(days), "class_days": len(grouped), "free_days": sorted(set(range(7)) - grouped.keys()),
            "weekly_minutes": minutes, "idle_minutes": gaps - lunch_minutes, "lunch_gap_minutes": lunch_minutes,
            "longest_daily_stay": longest_stay, "campus_transitions": transitions, "adjacent_pairs": adjacent,
            "earliest": min(starts, default=None), "latest": max(ends, default=None), "daily_counts": daily_counts}


def explain_missing(ctx, codes):
    results = []
    for code in sorted(codes):
        rows = [option for option in ctx.options.values() if option.section.course in {code, *ctx.substitutes.get(code, ())}]
        reasons = sorted({issue for row in rows for issue in ctx.excluded[row.section.id]})
        results.append({"code": code, "reasons": reasons or ["official_section_unavailable" if not rows else
                                                             "section_not_selected"],
                        "eligible_sections": [row.section.id for row in rows if not ctx.excluded[row.section.id]]})
    return results


def unmet_required(required, substitutes, courses):
    matched = {}

    def assign(code, visited):
        group = (code, *sorted(set(substitutes.get(code, ())) - {code}))
        for candidate in group:
            if candidate in visited or candidate not in courses:
                continue
            visited.add(candidate)
            if candidate not in matched or assign(matched[candidate], visited):
                matched[candidate] = code
                return True
        return False

    return {code for code in sorted(required) if not assign(code, set())}


def selected_checks(ctx, section_ids):
    issues, selected = [], []
    for key in section_ids:
        if key not in ctx.options:
            issues.append({"code": "official_section_unavailable", "sections": [key]})
        else:
            selected.append(ctx.options[key])
            issues.extend({"code": reason, "sections": [key], "course": ctx.options[key].section.course}
                          for reason in ctx.excluded[key])
    courses = {item.section.course for item in selected}
    if len(set(section_ids)) != len(section_ids):
        issues.append({"code": "duplicate_section"})
    missing = unmet_required(ctx.required, ctx.substitutes, courses)
    if missing:
        issues.append({"code": "required_courses_missing", "courses": sorted(missing)})
    if not ctx.required_sections.issubset(section_ids):
        issues.append({"code": "fixed_sections_missing", "sections": sorted(ctx.required_sections - set(section_ids))})
    credits = sum((row.section.credits for row in selected), ZERO)
    if credits < ctx.settings.minimum or credits > ctx.term_cap["effective"]:
        issues.append({"code": "credit_limit", "credits": credits, "maximum": ctx.term_cap["effective"],
                       "minimum": ctx.settings.minimum})
    for first, second in combinations(selected, 2):
        issues.extend(pair_violations(first, second, ctx.settings))
    minutes = Counter()
    for option in selected:
        for row in option.section.meetings:
            if row.mode not in {"exam", "video_free"} and not row.date:
                minutes[row.day] += row.end - row.start
    if ctx.settings.max_daily_minutes is not None:
        issues.extend({"code": "daily_minutes_limit", "day": day}
                      for day, total in minutes.items() if total > ctx.settings.max_daily_minutes)
    metrics = weekly_metrics(selected, ctx.settings.lunch)
    if ctx.settings.max_attendance_days is not None and metrics["attendance_days"] > ctx.settings.max_attendance_days:
        issues.append({"code": "attendance_day_limit", "maximum": ctx.settings.max_attendance_days})
    if ctx.settings.max_daily_courses is not None:
        issues.extend({"code": "daily_course_limit", "day": day} for day, count in metrics["daily_counts"].items()
                      if count > ctx.settings.max_daily_courses)
    return selected, issues, missing, credits, metrics


def section_output(option):
    row = option.row
    return {key: row[key] for key in ("id", "course_code", "name", "section", "lab", "campus", "rooms", "status",
                                    "instructor_names", "official_quota", "official_quota_status", "observed_at",
                                    "source", "delivery_state", "schedule_state", "meeting_blocks", "period_source",
                                    "evening_period_source")} | {
        "credits": option.section.credits, "warnings": option.warnings,
        "meetings": [item.model_dump(mode="json") for item in option.section.meetings],
        "exam_observations": option.exams, "prerequisites": option.prerequisites,
        "prerequisite_source": option.prerequisite_source, "review_score": option.review_score,
        "official_operations": syllabus_facts(row),
    }


def validate_timetable(ctx, section_ids):
    selected, issues, missing, credits, metrics = selected_checks(ctx, section_ids)
    warnings = set(ctx.warnings)
    warnings.update(reason for row in selected for reason in row.warnings if reason != "video_reservation_only")
    if any((ctx.eligibility.get(row.section.id) or {}).get("status") == "UNKNOWN" for row in selected):
        warnings.add("registration_eligibility_unverified")
    if metrics["campus_transitions"]:
        warnings.add("campus_travel_user_assumption")
    if metrics["adjacent_pairs"]:
        warnings.add("nearby_building_transfer_unverified")
    academics = academic_settings(ctx.settings, ctx.roadmap)
    earned_after, progress, rule_version = None, [], ctx.audit["rule_version"]
    major, advanced = ZERO, ZERO
    if not issues:
        assumed = [as_attempt(option, ctx.retakable) for option in selected]
        independent = audit_for(ctx.profile, academics, ctx.basis + assumed)
        lookup = {row["id"]: row for row in independent.get("credit_trace", ())}
        earned_after = Decimal(credit_for(ctx.profile, ctx.basis + assumed)["earned"])
        for fact in assumed:
            trace = lookup.get(fact.id, {})
            earned = Decimal(trace.get("earned", "0"))
            if trace.get("normalized_category") in MAJOR_CATEGORIES:
                major += earned
            if fact.level in {3, 4}:
                advanced += earned
            progress.append({"course": fact.course_code, "category": trace.get("normalized_category"),
                             "rules": trace.get("rules", []), "recognitions": trace.get("recognitions", []),
                             "conditional_credit": earned})
        if independent["status"] in {"unknown", "unsupported"}:
            warnings.add("a13_scope_or_condition_unverified")
    if ctx.scope["state"] != "observed_partial":
        state = "AWAITING_OFFICIAL_CATALOGUE" if ctx.scope["state"] == "awaiting_official" else "INDETERMINATE"
    elif issues:
        state = "PARTIAL_TIMETABLE" if missing and all(row["code"] == "required_courses_missing" for row in issues) else "INFEASIBLE"
    else:
        state = "CONDITIONAL_TIMETABLE" if warnings else "VERIFIED_TIMETABLE"
    current = set(section_ids)
    previous = set(map(str, ctx.settings.previous_sections))
    selected_courses = {row.section.course for row in selected}
    selected_instructors = {name for row in selected for name in row.row["instructor_names"]}
    preferred_days = set(ctx.settings.preferred_free_days)
    target = ctx.settings.target
    return {**ctx.signature, "term": ctx.scope, "status": state, "violations": issues, "warnings": sorted(warnings),
            "sections": [section_output(row) | {"registration_eligibility": ctx.eligibility.get(row.section.id)}
                         for row in selected], "selected_ids": list(section_ids),
            "fixed_sections": sorted(ctx.required_sections), "rule_version": rule_version,
            "credits": credits, "major_credits": major, "advanced_credits": advanced, "cap": ctx.term_cap,
            "expected_earned_if_passed": earned_after, "academic_contributions": progress,
            "academic_state": independent["status"] if not issues else "not_evaluated",
            "missing_required": explain_missing(ctx, missing), "metrics": metrics,
            "preferences": {
                "target": target, "target_delta": credits - target if target is not None else None,
                "major_target": ctx.settings.major_target, "advanced_target": ctx.settings.advanced_target,
                "preferred_courses_selected": sorted(selected_courses & ctx.settings.preferred),
                "preferred_courses_missing": sorted(ctx.settings.preferred - selected_courses),
                "preferred_instructors_selected": sorted(selected_instructors & ctx.settings.preferred_instructors),
                "preferred_instructors_missing": sorted(ctx.settings.preferred_instructors - selected_instructors),
                "preferred_free_days_met": sorted(preferred_days.intersection(metrics["free_days"])),
                "preferred_free_days_missed": sorted(preferred_days.difference(metrics["free_days"])),
            },
            "revision": {"added": sorted(current - previous), "removed": sorted(previous - current)},
            "roadmap_linked": ctx.roadmap is not None, "travel_source": SHUTTLE,
            "review_summary": comparison([(row.section.credits, row.review_score) for row in selected]),
            "travel_minutes_assumed": ctx.settings.travel_minutes, "building_minutes_assumed": ctx.settings.building_minutes,
            "official_registration_status": ctx.scope["registration_status"], "registration_success": None}


def generate_timetable(ctx):
    from apps.api.timetable_optimizer import solve_timetables

    started = perf_counter()
    if ctx.scope["state"] != "observed_partial":
        result = validate_timetable(ctx, [])
        return {**result, "alternatives": [], "solver_status": "NOT_RUN"}
    return solve_timetables(ctx, started=started)
