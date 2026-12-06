"""Connect verified student records and the official catalogue to an A13 roadmap."""

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from functools import partial
from json import loads
from time import perf_counter

from apps.api.a13_adopted import (
    ROUTE_FOR_MAJOR,
    ROUTE_TYPES,
    adopted_audit,
    bundle,
    liberal_catalog,
    liberal_catalog_2026,
)
from apps.api.academic_context import apply_curriculum, credit_for, equivalences
from apps.api.course_rules import prerequisite_report
from apps.api.credit_engine import PENDING
from apps.api.graduation_engine import CourseFact
from apps.api.planning import RoadmapRequest, TermCap, hundredths, valid_roadmap
from apps.api.review_evidence import comparison
from apps.api.roadmap_contributions import ordinary_projection
from apps.api.roadmap_eligibility import inspect_offering, offering_status
from apps.api.roadmap_inputs import (
    candidate_catalogue,
    digest,
    request_document,
    term_index,
)
from apps.api.roadmap_personalization import assignments, refinement_rank
from apps.api.roadmap_prerequisites import (
    PrerequisiteContext,
    planning_context,
    replay_section_constraints,
)
from apps.api.roadmap_result import roadmap_result
from apps.api.roadmap_search import BUDGET_SECONDS, STRATEGIES, search_roadmaps
from apps.api.roadmap_solver import CrossLimit, Goal, optimize
from apps.api.roadmap_timing import independent_schedule
from apps.api.section_eligibility import student_registration_facts

VERSION = "a13-roadmap-v5"
ZERO = Decimal(0)
CAPS = {"2026-1": "G02 PDF 10쪽", "2026-2": "G01 PDF 9쪽"}
SUPPORTED = {"required", "choose_n", "category", "level", "total", "count", "area"}
CAPACITY_ISSUES = {"official_cap_unverified", "academic_exception_unverified", "current_load_unverified"}


def requirement_nodes(node):
    if not node:
        return []
    return [child for part in node["children"] for child in requirement_nodes(part)] if node["kind"] == "all" else [node]


def audit_for(profile, settings, facts):
    facts = apply_curriculum(facts, profile.get("curriculum_evidence", ()))
    route = settings.route or ROUTE_FOR_MAJOR.get(profile["major_type"])
    certificates = {row["certificate_type"]: row["value"] for row in profile["certifications"]
                    if row["state"] in {"verified", "confirmed"}}
    result = adopted_audit(facts, cohort=profile["cohort"], major_type=ROUTE_TYPES.get(route, profile["major_type"]),
                           route=route, recognition=settings.recognition, certificates=certificates, include_trace=True,
                           equivalences=equivalences(profile))
    pending = [result["assessment"]] if result["assessment"] else []
    while pending:
        row = pending.pop()
        row["projected_gap"] = (None if row["status"] == "unknown" else
                                str(max(ZERO, Decimal(row["target"]) - Decimal(row["projected"]))))
        pending.extend(row["children"])
    return result


def profile_state(profile, settings):
    facts = [CourseFact.model_validate(row) for row in profile["courses"]]
    credit = credit_for(profile, facts)
    entries = {entry["id"]: entry for entry in credit["entries"]}
    history = [row for row in facts if row.status not in PENDING]
    pending = [row for row in facts if row.status in PENDING]
    listed = sum((row.credits for row in pending), ZERO)
    missing = None if settings.portal_pending_total is None else max(ZERO, settings.portal_pending_total - listed)
    included = [row.model_copy(update={"status": "completed", "grade": row.predicted_grade or "P"})
                for row in pending if settings.include_in_progress
                and term_index(row.term) <= term_index(settings.target_term) and entries[row.id]["decision"] in PENDING
                and not row.exclude_credit and row.predicted_grade not in {"F", "NP", "U", "W", "I"}]
    planning_basis = history + included
    audited = audit_for(profile, settings, facts if settings.include_in_progress else history)
    planning_audit = audit_for(profile, settings, planning_basis) if included else audited
    earned = Decimal(credit["earned"])
    included_credit = sum((row.credits for row in included), ZERO)
    totals = {"confirmed": earned, "gpa": credit["gpa"], "portal_pending_total": settings.portal_pending_total,
              "identified_pending_credits": listed, "unidentified_pending_credits": missing,
              "identified_assumed_earned": included_credit,
              "expected_if_identified_pass": earned + included_credit,
              "expected_if_all_reported_pass": None if missing is None else earned + included_credit + (
                  missing if settings.include_in_progress else ZERO),
              "portal_total_conflict": settings.portal_pending_total is not None and settings.portal_pending_total < listed,
              "last_completed_term": max((row.term for row in history), key=term_index, default=None),
              "completed_terms": len({row.term for row in history})}
    baselines = credit_for(profile, planning_basis)["entries"]
    earned_codes = {item["course_code"] for item in baselines if Decimal(item["earned"]) > 0
                    or item["decision"] == "completed" and item["raw_grade"] in {"P", "S"}}
    counts = defaultdict(list)
    for row in history:
        counts[row.course_code].append(row)
    retakable = {code: rows[0] for code, rows in counts.items()
                 if len(rows) == 1 and rows[0].status in {"failed", "not_passed"}
                 and rows[0].grade in {"F", "NP", "U"} and rows[0].attempt_no == 1}
    blocked = ({row.course_code for row in pending}
               | (set(counts) - earned_codes - retakable.keys()))
    return facts, planning_basis, audited, planning_audit, totals, earned_codes, blocked, retakable


def term_limits(settings, profile, facts, audit):
    terms = {}
    degree_total = next((Decimal(row["target"]) for row in requirement_nodes(audit["assessment"])
                        if row["id"] == "total"), None)
    last = max((row.term for row in facts if row.status not in PENDING), key=term_index, default=None)
    for item in sorted(settings.terms, key=lambda row: term_index(row.term)):
        if item.mode in {"summer", "winter"} and not settings.season_enrollment_allowed(item.term):
            continue
        booked = sum((row.credits for row in facts if row.term == item.term and row.status in PENDING), ZERO)
        source, issues = None, []
        academic = student_registration_facts(profile, item.term)
        on_leave = academic["academic_status"] in {"leave", "graduated"}
        applicable = item.term in CAPS and profile["cohort"] >= 2022 and degree_total == 126
        if item.mode != "regular":
            bound = ZERO
            if item.mode in {"summer", "winter"}:
                issues.append("seasonal_catalogue_unavailable")
            elif item.mode == "exchange":
                issues.append("exchange_credit_unverified")
        elif on_leave:
            bound = ZERO
            issues.append("verified_registration_inactive")
        elif last and term_index(item.term) <= term_index(last):
            bound = ZERO
            issues.append("already_recorded_term")
        else:
            source = CAPS[item.term] if applicable else None
            if applicable:
                bound = min(Decimal(18), item.cap) if item.cap is not None else Decimal(18)
                issues.append("academic_exception_unverified")
            else:
                bound = item.cap if item.cap is not None else ZERO
                issues.append("official_cap_unverified")
            if settings.portal_pending_total is not None and settings.portal_pending_total > sum(
                (row.credits for row in facts if row.status in PENDING), ZERO
            ) and item.term == min((term.term for term in settings.terms if term.mode == "regular"), default=""):
                issues.append("current_load_unverified")
        unavailable = item.mode in {"exchange", "summer", "winter"} or (
            "official_cap_unverified" in issues and item.cap is None
        )
        capacity_status = ("DATA_UNAVAILABLE" if unavailable else "OFFICIAL" if source else
                           "USER_MAXIMUM" if not issues and item.mode == "regular" or
                           "official_cap_unverified" in issues else "INACTIVE")
        terms[item.term] = {"mode": item.mode, "effective": max(ZERO, bound - booked),
                            "capacity_status": capacity_status, "maximum": None if unavailable else bound, "desired": item.desired, "existing_load": booked,
                            "minimum": max(ZERO, (item.minimum or ZERO) - booked),
                            "source": source, "input_cap": item.cap, "issues": issues}
    return terms


def future_fact(option, retakable):
    row = option.course
    previous = retakable.get(row.code)
    return CourseFact(id=f"future:{row.id}", course_code=row.code, course_name=option.title, term=row.term,
                      credits=row.credits, grade="P", status="completed", category=row.category,
                      level=row.level, area=row.area, institution="yonsei", repeatable=row.repeatable,
                      retake="exception" if previous else None,
                      retake_group=previous.retake_group if previous else None,
                      attempt_no=2 if previous else None, previous_grade_finalized=True if previous else None)


def contributions(options, basis, profile, settings, retakable, baseline=None, *, interchangeable=None, stop=None):
    known = {}
    independent = set()
    project = ordinary_projection(profile, settings, basis, baseline)
    for option in options:
        if stop is not None and stop():
            break
        row = option.course
        signature = (row.code, row.term if row.repeatable else row.term[:4],
                     row.credits, row.category, row.level, row.area, option.title)
        if signature not in known:
            fact = future_fact(option, retakable)
            projection = project(fact) if project else None
            if projection is not None:
                independent.add(signature)
                known[signature] = projection
            else:
                report = audit_for(profile, settings, [*basis, fact])
                trace = next((item for item in report.get("credit_trace", ()) if item["id"] == fact.id), {})
                known[signature] = ({
                    item["id"]: Decimal(item["confirmed"]) for item in trace.get("rules", ())
                }, next((item for item in report.get("recognitions", ()) if item["code"] == row.code
                         and item["kind"] == "cross_recognition" and item.get("applied")), None),
                    trace.get("normalized_category"), trace.get("area"))
        if interchangeable is not None and signature in independent:
            interchangeable.add(row.id)
        yield option, known[signature]


def compile_goals(nodes, options, basis, profile, settings, retakable, baseline, *, stop=None):
    interchangeable = set()
    classified = list(contributions(options, basis, profile, settings, retakable, baseline,
                                    interchangeable=interchangeable, stop=stop))
    goals = []
    for node in nodes:
        if node["kind"] not in SUPPORTED or node["status"] in {"met", "unknown"}:
            continue
        gap = Decimal(node["target"]) - Decimal(node["current"])
        if gap <= 0:
            continue
        if node["kind"] == "area":
            threshold = Decimal(node["conditions"]["minimum_area_credits"])
            balances = {area: Decimal(credit) for area, credit in node.get("area_balances", {}).items()}
            areas = defaultdict(dict)
            for option, (_, _, category, area) in classified:
                if (area and category in node["conditions"]["categories"]
                        and (not node["conditions"]["areas"] or area in node["conditions"]["areas"])
                        and balances.get(area, ZERO) < threshold):
                    areas[area][option.course.id] = hundredths(option.course.credits)
            area_goals = {area: (hundredths(threshold - balances.get(area, ZERO)), weights)
                          for area, weights in areas.items()}
            goals.append(Goal(node["id"], int(gap), {}, "area", areas=area_goals))
            continue
        unit = "course" if node["kind"] in {"required", "choose_n", "count"} else "credit"
        amounts = {}
        for option, (effects, _, _, _) in classified:
            if node["kind"] == "choose_n":
                value = int(any(effects.get(child["id"], ZERO) > 0
                                for child in node["children"] if child["status"] != "met"))
            else:
                value = effects.get(node["id"], ZERO)
            if value:
                amounts[option.course.id] = int(value) if unit == "course" else hundredths(value)
        goals.append(Goal(node["id"], int(gap) if unit == "course" else hundredths(gap), amounts, unit))
    return goals, cross_limits(baseline, classified), interchangeable, len(classified)


def cross_limits(baseline, classified):
    limits = []
    for policy in baseline.get("recognition_limits", []):
        stats = policy["id"] == "statistics_cross_recognition"
        locations = {"both_majors"} if stats else {"economics", "business"}
        inbound = set(policy.get("inbound_codes", ()))
        old = [award for award in baseline.get("recognitions", ()) if award["kind"] == "cross_recognition"
               and award.get("destination") in locations and award.get("applied")]
        new = {option.course.id: (hundredths(Decimal(award["credits"])), award["code"] in inbound)
               for option, (_, award, _, _) in classified if award and award.get("destination") in locations}
        if new:
            remaining = hundredths(Decimal(policy["max_credits"]) - sum(
                (Decimal(award["credits"]) for award in old), ZERO
            ))
            courses = None if stats else max(0, policy["max_inbound_courses"] - sum(
                award["code"] in inbound for award in old
            ))
            goals = {"statistics_major", *policy.get("codes", ())} if stats else {"major", "major_electives"}
            # Outbound recognition does not cap the course's own Economics degree credit.
            if not stats:
                new = {key: value for key, value in new.items() if value[1]}
            limits.append(CrossLimit(max(0, remaining), courses, new, frozenset(goals)))
    return limits


def unassigned(audit):
    return [{"requirement_id": row["id"], "label": row["label"], "gap": row["gap"], "status": row["status"],
             "kind": row["kind"], "source": row["source_locator"], "evidence_status": row["evidence_status"],
             "eligible_areas": row["conditions"].get("areas") if row["kind"] == "area" else None,
             "area_balances": row.get("area_balances")}
            for row in requirement_nodes(audit["assessment"]) if row["status"] != "met"]


def plan_signature(profile, catalogue):
    # Compare only inputs, so solver wall time and result formatting cannot invalidate a saved plan.
    return {"profile_version": digest(profile), "catalogue_version": digest(catalogue),
            "rules_version": digest([VERSION, bundle(), liberal_catalog()["sha256"], liberal_catalog_2026()["sha256"]])}


def independent_check(options, selected, terms, settings, completed, prerequisites, aliases, *, context=None):
    request = RoadmapRequest.model_construct(
        terms=[TermCap(term=term, cap=cap["effective"]) for term, cap in terms.items()
               if cap["mode"] == "regular"],
        courses=[row.course.model_copy(update={"prerequisites": ()}) if row.prerequisite_rules else row.course
                 for row in options], completed=frozenset(completed),
        required=settings.required, minimum_credits=ZERO, choices=[], requirements=[],
    )
    chosen_options = [row for row in options if row.course.id in selected]
    choices = {row.course.code: row.course.term for row in chosen_options}
    report = prerequisite_report(prerequisites, choices, completed, substitutions=aliases)
    scoped = replay_section_constraints(
        chosen_options, context or planning_context(completed),
    )
    report["issues"].extend(scoped)
    loads = defaultdict(Decimal)
    for row in chosen_options:
        loads[row.course.term] += row.course.credits
        if (row.course.code in settings.excluded or term_index(row.course.term) > term_index(settings.target_term)
                or settings.campus_only and settings.campus_only not in row.campuses):
            report["issues"].append({"code": "hard_course_scope_violated", "course": row.course.code})
            report["state"] = "requires_review"
    if any((code, term) not in {(row.course.code, row.course.term) for row in chosen_options}
           for code, term in settings.fixed_terms.items()):
        report["issues"].append({"code": "fixed_course_term_unmet"})
        report["state"] = "requires_review"
    chapel = [row.course.term for row in chosen_options if row.course.repeatable]
    if len(set(chapel)) != len(chapel):
        report["issues"].append({"code": "multiple_chapel_courses_in_term"})
        report["state"] = "requires_review"
    for term, limits in terms.items():
        if loads[term] < limits.get("minimum", ZERO):
            report["issues"].append({"code": "hard_term_minimum_unmet", "term": term})
            report["state"] = "requires_review"
    if any(issue["code"] == "required_section_prerequisite_missing" for issue in scoped):
        report["state"] = "requires_review"
    compatible, report["schedule"] = independent_schedule(chosen_options)
    if not compatible:
        report["issues"].append({"code": "observed_section_schedule_unavailable"})
        report["state"] = "requires_review"
    return valid_roadmap(request, selected) and report["state"] == "ok", report


def revalidate_plan(profile, catalogue, settings, saved, *, prerequisites=()):
    saved_terms = saved.get("terms")
    if not isinstance(saved_terms, list) or not saved_terms or any(
        not isinstance(term, dict) or not isinstance(term.get("term"), str) or not isinstance(term.get("courses"), list)
        or any(not isinstance(row, dict) or not isinstance(row.get("code"), str)
               or not isinstance(row.get("section_ids"), list) and not isinstance(row.get("section_ids"), tuple)
               or any(not isinstance(section, str) for section in row["section_ids"]) for row in term["courses"])
        for term in saved_terms
    ) or len({term["term"] for term in saved_terms}) != len(saved_terms):
        return {"status": "requires_replanning", "reasons": ["saved_plan_structure_invalid"]}
    facts, basis, _, before, _, completed, blocked, retakable = profile_state(profile, settings)
    if not before["assessment"]:
        return {"status": "INDETERMINATE", "reasons": ["unsupported_academic_scope"]}
    terms = term_limits(settings, profile, facts, before)
    context = PrerequisiteContext.from_history(completed, basis, facts, profile["cohort"], profile["incomplete_records"],
                                               equivalences=equivalences(profile))
    options, _ = candidate_catalogue(
        catalogue, settings, terms, completed, blocked,
        check_section=partial(inspect_offering, profile=profile, context=context, latest=catalogue["latest"],
                              relations=equivalences(profile)),
    )
    selected = []
    for term in saved_terms:
        for row in term["courses"]:
            matches = [option for option in options if (option.course.code, option.course.term) == (row["code"], term["term"])
                       and set(row["section_ids"]) == set(option.section_ids)]
            if not matches:
                return {"status": "requires_replanning", "reasons": ["plan_constraint_or_offering_changed"]}
            selected.append(matches[0].course.id)
    valid, prerequisites_result = independent_check(
        options, selected, terms, settings, completed, prerequisites, before["course_substitutions"],
        context=context,
    )
    if not valid:
        return {"status": "requires_replanning", "reasons": ["plan_constraint_or_offering_changed"],
                "prerequisite_review": prerequisites_result}
    chosen = [future_fact(row, retakable) for row in options if row.course.id in selected]
    checked = audit_for(profile, settings, basis + chosen)
    return {"status": "conditional_requirements_met" if checked["status"] == "met" else "requirements_remaining",
            "assessment": checked["assessment"], "rule_version": checked["rule_version"],
            "unassigned": unassigned(checked), "prerequisite_review": prerequisites_result}


def plan_identifier(signature, settings, strategy, selected, reviews):
    key = [signature, request_document(settings), strategy, sorted(row.course.id for row in selected)]
    if reviews:
        key.append([row.review_score for row in sorted(selected, key=lambda row: row.course.id)])
    return digest(key)


def reviewed_option(option, settings, reviews):
    return replace(option, review_score=reviews.score(
        option.course.code, option.course.term, settings.review_weights.model_dump() if settings.review_weights else None
    ))


def replay_choice(profile, catalogue, settings, choice, identifier, *, reviews=None):
    facts, basis, _, before, _, completed, blocked, retakable = profile_state(profile, settings)
    if not before["assessment"] or len(set(choice.ids)) != len(choice.ids):
        return None
    signature = plan_signature(profile, catalogue)
    terms = term_limits(settings, profile, facts, before)
    limits = {term: cap for term, cap in terms.items()
              if cap["mode"] == "regular" and cap["capacity_status"] in {"OFFICIAL", "USER_MAXIMUM"}}
    context = PrerequisiteContext.from_history(completed, basis, facts, profile["cohort"], profile["incomplete_records"],
                                               equivalences=equivalences(profile))
    options, _ = candidate_catalogue(
        catalogue, settings, terms, completed, blocked,
        check_section=partial(inspect_offering, profile=profile, context=context, latest=catalogue["latest"],
                              relations=equivalences(profile)),
    )
    chosen = set(choice.ids)
    selected = [option for option in options if option.course.id in chosen and option.course.term in limits]
    if len(selected) != len(chosen):
        return None
    if reviews:
        selected = [reviewed_option(option, settings, reviews) for option in selected]
    if plan_identifier(signature, settings, choice.strategy, selected, reviews) != identifier:
        return None
    valid, review = independent_check(selected, chosen, limits, settings, completed, (), before["course_substitutions"],
                                      context=context)
    if not valid:
        return None
    report = audit_for(profile, settings, [*basis, *(future_fact(option, retakable) for option in selected)])
    status = "CONDITIONAL_PLAN" if report["status"] == "met" and not profile["incomplete_records"] else "PARTIAL_PLAN"
    verified = {"status": "REVALIDATED", "stages": [], "optimal": False, "solution_status": "FEASIBLE",
                "time_limited": False}
    plan = plan_output(chosen, selected, terms, verified, choice.strategy, report, review, status, settings, completed,
                       assumed_completion_terms=[term for term, _, confirmed in context.completed.values() if not confirmed])
    plan["id"] = identifier
    plan["tradeoffs"] = {"peak_credits": max((row["credits"] for row in plan["terms"]), default=ZERO),
                         "projected_courses": sum(not row.section_ids for row in selected),
                         "limited_evidence_courses": sum(row.evidence == "LIMITED_EVIDENCE" for row in selected),
                         "remaining_requirements": len(plan["unassigned"])}
    return {**signature, "settings": request_document(settings), "plan": plan,
            "rule_version": before["rule_version"], "reference_term": catalogue["latest"],
            "assumptions": ["planned_courses_assumed_passed", "prerequisite_coverage_incomplete"]}


def plan_output(chosen, options, terms, solution, variant, audit, prerequisite_result, status, settings, completed,
                *, assumed_completion_terms=()):
    trace = {item["id"]: item for item in audit.get("credit_trace", ())}
    rows = []
    for term, cap in terms.items():
        selected = [option for option in options if option.course.id in chosen and option.course.term == term]
        rows.append({"term": term, **cap, "credits": sum((option.course.credits for option in selected), ZERO),
                     "courses": [
                         {"code": row.course.code, "title": row.title, "credits": row.course.credits,
                          "category": trace.get(f"future:{row.course.id}", {}).get("normalized_category"),
                          "offering": row.evidence, "matching_open_terms": row.observed_open_terms,
                          "matching_observed_terms": row.observed_seasons, "campuses": row.campuses,
                          "section_ids": row.section_ids, "status": "PLANNED",
                          "fixed": settings.fixed_terms.get(row.course.code) == row.course.term,
                          "required_prerequisites": row.course.prerequisites,
                          "prerequisite_source": row.prerequisite_source,
                          "prerequisite_rules": [{"id": key, "strength": strength, "condition": loads(condition),
                                                  "source": source}
                                                 for key, strength, condition, source in row.prerequisite_rules],
                          "registration_eligibility": offering_status(row, prerequisite_result),
                          "area": row.course.area, "offering_sources": row.offering_sources,
                          "requirements": trace.get(f"future:{row.course.id}", {}).get("rules", []),
                          "recognitions": trace.get(f"future:{row.course.id}", {}).get("recognitions", []),
                          "preference": row.course.code in settings.preferred,
                          "review_score": row.review_score,
                          "reason": ("required_preference" if row.course.code in settings.required - completed
                                     else "observed_offering" if row.section_ids else "historical_offering")}
                         for row in sorted(selected, key=lambda item: item.course.code)
                     ]})
    return {"strategy": variant, "status": status, "target_term": settings.target_term,
            "estimated_graduation_term": (
                max([*(row["term"] for row in rows if row["courses"]), *assumed_completion_terms],
                    key=term_index, default=None)
                if status in {"VERIFIED_PLAN", "CONDITIONAL_PLAN"} else None
            ), "credits": sum((row["credits"] for row in rows), ZERO), "terms": rows,
            "solver_status": solution["status"], "solver_stages": solution["stages"], "optimal": solution["optimal"],
            "solver_solution_status": solution["solution_status"], "solver_time_limited": solution["time_limited"],
            "independent_audit": {"status": audit["status"], "assessment": audit["assessment"],
                                  "rule_version": audit["rule_version"], "warnings": audit.get("warnings", [])},
            "unassigned": unassigned(audit), "prerequisite_review": prerequisite_result,
            "noncredit_actions": [item for item in unassigned(audit) if item["kind"] == "cert"],
            "activation": "FUNCTIONALLY_ACTIVE",
            "requirements_status": "REQUIREMENTS_VERIFIED" if audit["status"] == "met" else "PARTIAL"}


def saved_choices(saved, options):
    available = defaultdict(list)
    for option in options:
        available[option.course.code, option.course.term].append(option)
    results = []
    for plan in saved[:3]:
        if plan.get("status") not in {"VERIFIED_PLAN", "CONDITIONAL_PLAN"}:
            continue
        strategy = plan.get("strategy")
        if strategy not in STRATEGIES:
            continue
        chosen = []
        rows = [(term["term"], row) for term in plan.get("terms", ()) for row in term.get("courses", ())]
        for term, course in rows:
            matches = [row.course.id for row in available[course["code"], term]
                       if set(row.section_ids) == set(course.get("section_ids", ()))]
            if len(matches) == 1:
                chosen.append(matches[0])
        if len(set(chosen)) == len(rows):
            results.append((frozenset(chosen), strategy))
    return results


def personal_roadmap(profile, catalogue, settings, *, prerequisites=(), reviews=None, clock=perf_counter,
                     warm_plans=(), seed=0, cancelled=None, alternatives=3, reference_plan=None):
    result = build_roadmap(profile, catalogue, settings, prerequisites=prerequisites, reviews=reviews,
                           clock=clock, warm_plans=warm_plans, seed=seed, cancelled=cancelled,
                           alternatives=alternatives, reference_plan=reference_plan)
    result["execution_mode"] = "REFINE_PLAN" if reference_plan is not None else (
        "INITIAL_PLAN" if alternatives == 1 else "GENERATE_ALTERNATIVE")
    return roadmap_result(result)


def build_roadmap(profile, catalogue, settings, *, prerequisites, reviews, clock, warm_plans, seed, cancelled,
                  alternatives, reference_plan):
    start = clock()
    facts, basis, current, baseline, totals, completed, blocked, retakable = profile_state(profile, settings)
    signature = plan_signature(profile, catalogue)
    common = {**signature, "version": VERSION, "cohort": profile["cohort"], "major_type": profile["major_type"],
              "admission_type": profile.get("academic_profile", {}).get("admission_type"),
              "last_completed_term": totals["last_completed_term"],
              "reference_term": catalogue["latest"], "academic_route": current.get("academic_route"),
              "current": current, "totals": totals, "settings": request_document(settings),
              "target_feasibility": {"status": "DATA_UNAVAILABLE", "target_term": settings.target_term},
              "incomplete_student_records": profile["incomplete_records"], "alternatives": [],
              "assumptions": ["planned_courses_assumed_passed", "prerequisite_coverage_incomplete",
                              "course_review_preference" if reviews else "reviews_not_used"]}
    if not current["assessment"]:
        return {**common, "status": "INDETERMINATE", "reasons": ["unsupported_academic_scope"]}
    if fixed_completed := settings.fixed_terms.keys() & completed:
        return {**common, "status": "INDETERMINATE", "reasons": ["fixed_course_already_completed"],
                "conflicting_courses": sorted(fixed_completed), "unassigned": unassigned(baseline)}
    goal_nodes = requirement_nodes(baseline["assessment"])
    terms = term_limits(settings, profile, facts, baseline)
    if (current["status"] == "met" and not profile["incomplete_records"] and not (settings.required - completed)
            and not any(cap["minimum"] for cap in terms.values())):
        return {**common, "status": "VERIFIED_PLAN", "term_limits": terms, "unassigned": [],
                "target_feasibility": {"status": "COMPLETE_REQUIREMENTS_PLAN", "target_term": settings.target_term},
                "reasons": ["no_additional_course_required"]}
    aliases = baseline["course_substitutions"]
    if prerequisite_report(prerequisites, {}, completed, substitutions=aliases)["state"] == "conflict":
        return {**common, "status": "INDETERMINATE", "reasons": ["prerequisite_cycle"]}
    limits = {term: cap for term, cap in terms.items()
              if cap["mode"] == "regular" and cap["capacity_status"] in {"OFFICIAL", "USER_MAXIMUM"}}
    context = PrerequisiteContext.from_history(completed, basis, facts, profile["cohort"], profile["incomplete_records"],
                                               equivalences=equivalences(profile))
    audit_time = clock() - start
    building = clock()
    options, evidence = candidate_catalogue(
        catalogue, settings, terms, completed, blocked,
        check_section=partial(inspect_offering, profile=profile, context=context, latest=catalogue["latest"],
                              relations=equivalences(profile)),
    )
    options = [option for option in options if option.course.term in limits]
    if reviews:
        options = [reviewed_option(row, settings, reviews) for row in options]
    missing_required = settings.required - completed - {option.course.code for option in options}
    common["offering_evidence"] = evidence
    conflicts = (settings.required - completed) & settings.excluded
    explicit_cap = all(cap["capacity_status"] != "DATA_UNAVAILABLE" for cap in terms.values())
    total_gap = next((Decimal(row["gap"]) for row in goal_nodes if row["id"] == "total" and row["gap"]), ZERO)
    overbound = [term for term, cap in terms.items() if cap["minimum"] > cap["effective"]
                 and cap["capacity_status"] != "DATA_UNAVAILABLE"]
    if overbound:
        return {**common, "status": "INFEASIBLE", "reasons": ["minimum_exceeds_term_capacity"],
                "target_feasibility": {"status": "INFEASIBLE", "target_term": settings.target_term, "terms": overbound},
                "term_limits": terms, "unassigned": unassigned(baseline)}
    if any(cap["minimum"] and term not in limits for term, cap in terms.items()) and not conflicts:
        return {**common, "status": "INDETERMINATE", "reasons": ["minimum_capacity_unverified"],
                "term_limits": terms, "unassigned": unassigned(baseline)}
    if conflicts or explicit_cap and not limits and (total_gap > 0 or missing_required):
        return {**common, "status": "INFEASIBLE", "reasons": ["required_excluded"] if conflicts else ["no_available_terms"],
                "target_feasibility": {"status": "INFEASIBLE", "target_term": settings.target_term},
                "conflicting_courses": sorted(conflicts), "term_limits": terms, "unassigned": unassigned(baseline)}
    if missing_required or not limits and baseline["status"] != "met":
        return {**common, "status": "INDETERMINATE", "reasons": ["required_course_or_cap_unverified"],
                "missing_courses": sorted(missing_required), "term_limits": terms, "unassigned": unassigned(baseline)}
    unrepresented = [row["id"] for row in goal_nodes if row["status"] != "met"
                     and (row["kind"] not in SUPPORTED or row["status"] == "unknown")]
    required_codes = settings.required | {row["conditions"]["code"] for row in goal_nodes if row["kind"] == "required"}
    goal_options = sorted(options, key=lambda row: (row.course.code not in required_codes,
                                                     not row.course.code.startswith("ECO"),
                                                     row.course.term)) if unrepresented else options

    def stop_projection():
        return clock() >= start + BUDGET_SECONDS / 2 or cancelled is not None and cancelled()

    goals, ceilings, interchangeable, classified = compile_goals(
        goal_nodes, goal_options, basis, profile, settings, retakable, baseline, stop=stop_projection)
    construction = clock() - building
    projection_limited = classified < len(options)
    exhausted = [goal.id for goal in goals if not goal.amounts and not goal.areas] if not projection_limited else []
    capacity_gap = sum((cap["effective"] for cap in limits.values()), ZERO) < total_gap
    unallocated_pending = (totals["unidentified_pending_credits"] or ZERO) if settings.include_in_progress else ZERO
    decisive_gap = sum((cap["effective"] for cap in limits.values()), ZERO) + unallocated_pending < total_gap
    if not limits:
        status = "VERIFIED_PLAN" if not profile["incomplete_records"] and not totals["identified_assumed_earned"] else "CONDITIONAL_PLAN"
        return {**common, "status": status, "term_limits": terms, "unassigned": [],
                "target_feasibility": {"status": "COMPLETE_REQUIREMENTS_PLAN" if status == "VERIFIED_PLAN"
                                       else "CONDITIONAL_COMPLETE_PLAN", "target_term": settings.target_term},
                "reasons": ["no_additional_course_required"]}
    review_time = ZERO
    by_id = {option.course.id: option for option in options}
    def review(chosen, strategy, solution):
        nonlocal review_time
        began = clock()
        try:
            if not chosen <= by_id.keys():
                return None
            selected = [by_id[key] for key in sorted(chosen)]
            valid, checked = independent_check(
                selected, chosen, limits, settings, completed, prerequisites, aliases, context=context,
            )
            if not valid:
                return None
            report = audit_for(profile, settings, [*basis, *(future_fact(option, retakable) for option in selected)])
            status = "CONDITIONAL_PLAN" if report["status"] == "met" and not profile["incomplete_records"] else "PARTIAL_PLAN"
            plan = plan_output(chosen, selected, terms, solution, strategy, report, checked, status, settings, completed,
                               assumed_completion_terms=[term for term, _, confirmed in context.completed.values() if not confirmed])
            plan["tradeoffs"] = {"peak_credits": max((row["credits"] for row in plan["terms"]), default=ZERO),
                                 "projected_courses": sum(not row.section_ids for row in selected),
                                 "limited_evidence_courses": sum(row.evidence == "LIMITED_EVIDENCE" for row in selected),
                                 "remaining_requirements": len(plan["unassigned"])}
            plan["review_summary"] = comparison([(row.course.credits, row.review_score) for row in selected])
            plan["id"] = plan_identifier(signature, settings, strategy, selected, reviews)
            plan["selection"] = {"ids": sorted(chosen), "strategy": strategy}
            return plan
        finally:
            review_time += Decimal(str(clock() - began))

    reference = assignments(reference_plan) if reference_plan is not None else {}
    reference_hint = frozenset(option.course.id for option in options
                               if (option.course.code, option.course.term) in reference)

    def solve(strategy, seconds, **kwargs):
        return optimize(options, limits, goals, settings, prerequisites, completed, aliases, strategy,
                        seconds=seconds, ceilings=ceilings, prerequisite_context=context,
                        interchangeable=interchangeable, refinement=reference if reference_plan is not None else None, **kwargs)

    warm_choices = saved_choices(warm_plans, options)
    searching = clock()
    generations, attempts, rejected, first, first_complete = search_roadmaps(
        solve, review, can_complete=not (exhausted or unrepresented or capacity_gap or projection_limited),
        warm_choices=warm_choices, deadline=start + BUDGET_SECONDS, clock=clock, seed=seed, cancelled=cancelled,
        alternatives=alternatives, hint=reference_hint or None,
        refinement=partial(refinement_rank, settings=settings, reference=reference_plan) if reference_plan is not None else None,
    )
    reasons = []
    if capacity_gap:
        reasons.append("credit_cap_below_remaining_credits")
    if projection_limited:
        reasons.append("candidate_analysis_time_limit")
    if unrepresented or exhausted:
        reasons.append("requirements_or_courses_outside_supported_evidence")
    if any(plan["independent_audit"]["status"] != "met" for plan in generations):
        reasons.append("independent_requirements_remaining")
    if any(set(cap["issues"]) & CAPACITY_ISSUES for cap in terms.values()):
        reasons.append("personal_registration_limit_unverified")
    mandates_schedule = bool(settings.required - completed) or any(cap["minimum"] for cap in limits.values())
    impossible_schedule = mandates_schedule and not generations and any(
        attempt["stage"] == "hard_constraints" and attempt["status"] == "INFEASIBLE" for attempt in attempts
    )
    if not generations:
        reasons.append("no_schedule_with_user_constraints" if impossible_schedule
                       else "solver_or_independent_check_unresolved")
    overall = ("INFEASIBLE" if (decisive_gap and explicit_cap) or impossible_schedule else "CONDITIONAL_PLAN" if any(
        row["status"] == "CONDITIONAL_PLAN" for row in generations
    ) else "PARTIAL_PLAN" if generations else "INDETERMINATE")
    target_status = {
        "CONDITIONAL_PLAN": "CONDITIONAL_COMPLETE_PLAN", "PARTIAL_PLAN": "PARTIAL_PLAN",
        "INFEASIBLE": "INFEASIBLE",
    }.get(overall, "EXECUTION_FAILED" if any(job["status"] in {"MODEL_INVALID", "ERROR", "REVIEW_ERROR"}
                                            for job in attempts)
          else "SOLVER_LIMIT" if projection_limited or any(job["status"] == "UNKNOWN" for job in attempts) or not attempts
          else "DATA_UNAVAILABLE")
    return {**common, "status": overall, "alternatives": generations, "term_limits": terms, "reasons": reasons,
            "target_feasibility": {"status": target_status, "target_term": settings.target_term,
                                   "remaining_credits": str(total_gap),
                                   "maximum_additional_load": str(sum((cap["effective"] for cap in limits.values()), ZERO))},
            "unassigned": unassigned(baseline), "unrepresented_requirements": unrepresented,
            "requirements_without_candidates": exhausted, "metrics": {"academic_ms": round(audit_time * 1000, 1),
            "candidates_and_goals_ms": round(construction * 1000, 1), "candidates": len(options),
            "classified_candidates": classified,
            "model_ms": round(sum(job.get("model_seconds", 0) for job in attempts) * 1000, 1),
            "solve_ms": round(sum(job.get("solve_seconds", 0) for job in attempts) * 1000, 1),
            "single_solve_ms": round(attempts[0].get("solve_seconds", 0) * 1000, 1) if attempts else None,
            "review_ms": round(review_time * 1000, 1), "total_ms": round((clock() - start) * 1000, 1),
            "solver_statuses": [job["status"] for job in attempts],
            "solver_time_limits": sum(job["time_limited"] for job in attempts),
            "solver_max_variables": max((job.get("variables", 0) for job in attempts), default=0),
            "solver_max_constraints": max((job.get("constraints", 0) for job in attempts), default=0),
            "search_attempts": [{"stage": job["stage"], "status": job["status"]} for job in attempts],
            "rejected_candidates": rejected,
            "first_valid_plan_ms": round((searching - start + first) * 1000, 1) if first is not None else None,
            "first_complete_plan_ms": round((searching - start + first_complete) * 1000, 1)
            if first_complete is not None else None}}
