"""Describe the existing academic tool outcome without rewriting its workflow status."""

ACTIONS = {"roadmap", "timetable", "freshman", "first_year", "mileage_strategy", "recommendation"}
VERIFIED = {"VERIFIED_PLAN", "VERIFIED_TIMETABLE", "VERIFIED_STRATEGY"}
CONDITIONAL = {"CONDITIONAL_PLAN", "PARTIAL_PLAN", "CONDITIONAL_TIMETABLE", "PARTIAL_TIMETABLE",
               "CONDITIONAL_STRATEGY", "CONDITIONAL"}
UNKNOWN_SCOPE = {"STUDENT_SCOPE_UNVERIFIED", "REGISTRATION_TYPE_UNVERIFIED", "SEPARATE_WINDOW_UNVERIFIED",
                 "FIRST_YEAR_STRATEGY_REQUIRED"}


def planning_outcome(action, reply, validation):
    if action not in ACTIONS:
        return None
    result = reply.get("result")
    result = result if isinstance(result, dict) else {}
    engine = result.get("status") or result.get("validation_status")
    answer = reply.get("answer_status")
    violations = (validation or {}).get("violations", [])
    alternatives = result.get("alternatives", [])
    timetable = result.get("primary_timetable") or result
    has_courses = any(term.get("courses") for plan in alternatives for term in plan.get("terms", []))
    generated = bool(timetable.get("selected_ids") or has_courses or result.get("allocations") or result.get("items"))
    reasons = list(dict.fromkeys([*result.get("reasons", []), *result.get("warnings", []),
                                  *timetable.get("warnings", [])]))
    missing_inputs = list(reply.get("missing_inputs", []))
    missing_sources = []
    if action == "mileage_strategy" and not generated:
        missing = {row.get("code") for row in result.get("missing_required", []) if isinstance(row, dict)}
        section_evidence = result.get("sections")
        if isinstance(section_evidence, dict):
            candidates = [row for row in section_evidence.values()
                          if row.get("status") in {"CAP_UNVERIFIED", "CONDITIONAL"}]
            blocked = {row["course"] for row in candidates if row.get("course") and row["status"] == "CAP_UNVERIFIED"}
            covered = {row.get("course") for row in candidates if row["status"] == "CONDITIONAL"}
            if (blocked - covered) & missing or (blocked and not covered and not missing):
                missing_sources.append("official_section_mileage_cap")
                reasons.append("no_official_section_bid_cap")
    execution = "SUCCEEDED" if engine else "NOT_RUN"
    if answer == "TOOL_ERROR" or violations:
        execution, state, generated = "FAILED", "FAILED", False
    elif answer == "AWAITING_OFFICIAL_CATALOGUE" or engine == "AWAITING_OFFICIAL_CATALOGUE":
        state = "DATA_UNAVAILABLE"
        missing_sources.append("official_term_catalogue")
    elif missing_sources and engine == "NO_FEASIBLE_BID" and all(
        row.get("code") == "required_courses_missing" for row in result.get("violations", [])
    ):
        state = "DATA_UNAVAILABLE"
    elif engine and engine.startswith(("INFEASIBLE", "NO_FEASIBLE")):
        state = "INFEASIBLE"
        generated = False
    elif engine in UNKNOWN_SCOPE or answer in {"AUTH_REQUIRED", "INSUFFICIENT_EVIDENCE"} or missing_inputs:
        state = "NEEDS_INFORMATION"
        if not missing_inputs:
            missing_inputs = ["academic_profile" if answer == "AUTH_REQUIRED" else "registration_scope"]
    elif engine in VERIFIED:
        state = "COMPLETE"
    elif engine in CONDITIONAL and generated:
        state = "CONDITIONAL"
    else:
        state = "DATA_UNAVAILABLE"
        if not missing_sources:
            missing_sources.append("applicable_academic_evidence")
    if action in {"mileage_strategy", "first_year", "freshman"} and generated:
        missing_sources.append("actual_allocation_result")
    sections = timetable.get("sections") or []
    if isinstance(sections, dict):
        sections = sections.values()
    access = [row.get("registration_eligibility") for row in sections]
    access = [item for item in access if item]
    for item in access:
        missing_inputs.extend(item.get("missing_inputs", ()))
        missing_sources.extend(item.get("missing_sources", ()))
    if any(reason in {"prerequisites_unverified", "requirements_or_courses_outside_supported_evidence"} for reason in reasons):
        missing_sources.append("prerequisite_or_degree_rule_evidence")
    return {"execution_status": execution, "plan_status": state, "generated": generated,
            "eligibility_status": "UNKNOWN" if not access or any(x["status"] != "ELIGIBLE" for x in access) else "ELIGIBLE",
            "evidence_status": "INCOMPLETE" if missing_sources or missing_inputs or state != "COMPLETE" else "VERIFIED",
            "engine_status": engine, "constraint_violations": violations,
            "partial_alternative_available": state == "INFEASIBLE" and has_courses and not violations,
            "reason_codes": reasons, "missing_inputs": sorted(set(missing_inputs)),
            "missing_sources": sorted(set(missing_sources))}
