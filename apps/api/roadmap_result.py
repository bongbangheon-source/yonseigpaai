"""Add structured outcomes without changing the existing preview fields."""

RECOVERY = {
    "fixed_course_already_completed": ("review_fixed_courses", "이미 이수한 과목의 학기 고정을 확인하세요."),
    "required_excluded": ("review_required_and_excluded", "필수·제외 과목 설정을 확인하세요."),
    "minimum_exceeds_term_capacity": ("review_minimum_load", "공식 상한 내에서 희망 최소학점을 확인하세요."),
    "minimum_capacity_unverified": ("confirm_registration_limit", "해당 학기의 수강 가능 학점을 확인하세요."),
    "credit_cap_below_remaining_credits": ("review_target_term", "졸업 목표 학기를 연장한 경우를 비교하세요."),
    "required_course_or_cap_unverified": ("check_official_offerings", "필수과목 개설 및 해당 학기의 학점 상한을 확인하세요."),
    "personal_registration_limit_unverified": ("confirm_registration_limit", "학적에 적용되는 수강신청 상한을 확인하세요."),
    "requirements_or_courses_outside_supported_evidence": ("check_requirement_evidence", "미확인 공식 근거와 별도 이수 요건을 확인하세요."),
    "independent_requirements_remaining": ("review_remaining_requirements", "남은 요건과 대체인정 또는 비교과 절차를 확인하세요."),
    "no_schedule_with_user_constraints": ("review_hard_constraints", "필수과목, 목표 학기, 학기별 학점 제약을 확인하세요."),
    "solver_or_independent_check_unresolved": ("retry_search", "현재 조건에서 다시 탐색하거나 입력 조건을 검토하세요."),
    "unsupported_academic_scope": ("confirm_academic_profile", "적용 학번과 전공별 학사 규정을 확인하세요."),
    "no_available_terms": ("review_target_term", "목표 학기까지 재학 가능한 정규학기를 확인하세요."),
    "candidate_analysis_time_limit": ("retry_search", "후보 평가 시간이 지나 현재 조건에서 확인된 결과를 표시합니다."),
    "prerequisite_cycle": ("check_prerequisites", "선수과목의 공식 적용 범위를 확인하세요."),
}


def roadmap_result(result):
    legacy = result["status"]
    target = result["target_feasibility"]["status"]
    reasons = result.get("reasons", [])
    alternatives = result["alternatives"]
    best = alternatives[0] if alternatives else None
    metrics = result.get("metrics", {})
    statuses = metrics.get("solver_statuses", [])
    solver = (best["solver_status"] if best["solver_status"] == "REVALIDATED"
              else best["solver_solution_status"] or best["solver_status"]) if best else (
                  statuses[-1] if statuses else "NOT_RUN")
    status = legacy
    if "required_excluded" in reasons:
        status = "INVALID_INPUT"
    elif "no_additional_course_required" in reasons and legacy == "VERIFIED_PLAN":
        status = "ALREADY_SATISFIED"
    elif legacy == "INDETERMINATE":
        status = {"SOLVER_LIMIT": "SEARCH_INCOMPLETE", "EXECUTION_FAILED": "ERROR"}.get(
            target, "DATA_INSUFFICIENT")

    missing = [{"kind": "academic_requirement", "id": key}
               for key in sorted(set(result.get("unrepresented_requirements", ())) |
                                 set(result.get("requirements_without_candidates", ())))]
    missing.extend({"kind": "course_or_eligibility", "id": key} for key in result.get("missing_courses", ()))
    missing.extend({"kind": "registration_limit", "id": term}
                   for term, cap in result.get("term_limits", {}).items()
                   if cap.get("capacity_status") == "DATA_UNAVAILABLE")
    conflicts = [{"kind": "required_and_excluded", "id": code} for code in result.get("conflicting_courses", ())]
    conflicts.extend({"kind": "minimum_exceeds_term_capacity", "id": term}
                     for term in result["target_feasibility"].get("terms", ()))
    if "no_schedule_with_user_constraints" in reasons:
        conflicts.append({"kind": "proved_hard_constraints_infeasible"})
    if "credit_cap_below_remaining_credits" in reasons and status == "INFEASIBLE":
        conflicts.append({"kind": "credit_cap_below_remaining_credits"})
    result.update(
        execution_status="FAILED" if status == "ERROR" else "COMPLETED",
        plan_status=status,
        evidence_status=("VERIFIED" if status in {"VERIFIED_PLAN", "ALREADY_SATISFIED"} else
                         "INSUFFICIENT" if status == "DATA_INSUFFICIENT" else
                         "CONDITIONAL" if best or status == "CONDITIONAL_PLAN" else "UNCONFIRMED"),
        eligibility_status=("CONDITIONAL" if best else
                            "NOT_APPLICABLE" if status == "ALREADY_SATISFIED" else "UNCONFIRMED"),
        solver_status=solver,
        current_graduation_audit=result["current"],
        best_available_plan=best,
        remaining_requirements=best["unassigned"] if best else result.get("unassigned", []),
        missing_sources=missing,
        conflicting_constraints=conflicts,
        reason_codes=reasons,
        recovery_options=[{"action": key, "label": label, "changes_applied": False}
                          for key, label in dict.fromkeys(RECOVERY[code] for code in reasons if code in RECOVERY)],
        generation_metrics=metrics,
        validation_result={"status": "PASSED" if best else "NOT_APPLICABLE"
                           if status == "ALREADY_SATISFIED" else "NO_PLAN",
                           "validated_alternatives": len(alternatives),
                           "rejected_candidates": metrics.get("rejected_candidates", 0)},
    )
    return result
