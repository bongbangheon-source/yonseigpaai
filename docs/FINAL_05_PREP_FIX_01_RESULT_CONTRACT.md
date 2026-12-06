# FINAL 05 PREP FIX 01 · 로드맵 결과 계약

기존 `status`, `target_feasibility`, `current`, `alternatives`, `unassigned`를 유지한다. `execution_status`, `plan_status`, `evidence_status`, `eligibility_status`, `solver_status`를 독립 차원으로 추가했다. 현재 졸업 감사, 최선의 검산 계획, 남은 요건, 확인할 근거, 제약 충돌, 원인, 복구 선택지, 측정값과 검산 결과를 같이 반환한다.

현재 확정 감사상 완료는 `ALREADY_SATISFIED`다. 조건부 전체 해와 부분 해는 각각 `CONDITIONAL_PLAN`과 `PARTIAL_PLAN`이다. 입증된 제약 충돌은 `INFEASIBLE`, 열려 있는 탐색은 `SEARCH_INCOMPLETE`, 자료 부족은 `DATA_INSUFFICIENT`로 구분한다. 함께 적용할 수 없는 사용자 입력에는 `INVALID_INPUT`을 반환한다. 기존 HTTP 인증·권한 및 구문 유효성 규칙을 유지한다.

[로드맵 API](ROADMAP_API.md) · [결과 어댑터](../apps/api/roadmap_result.py)
