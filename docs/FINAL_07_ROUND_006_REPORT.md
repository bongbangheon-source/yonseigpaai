# FINAL 07 · ROUND 006 · 사용자 여정 재개

제품 기준은 `final-07-round-005`의 `f0d0f38`이다. 최초 개발 원문을 [FINAL_07_MASTER_PROMPT.md](FINAL_07_MASTER_PROMPT.md)에 저장했다. 기존 중단 시점 ZIP의 매니페스트에 있는 28개 항목의 해시가 일치했다.

직전 Edge 실행은 56/60이었다. 마지막 성공 사례는 `timetable_displays_actual_conflict_free_required_section`이다. 검증기는 신입생 전략 응답을 기다리면서 `/freshman`을 찾았다. 실제 UI와 API는 `/first-year-strategy/preview`를 사용한다.

격리 Supabase에 연결한 API 단독 확인에서 2,032.69ms 만에 HTTP 200과 `PARTIAL_TIMETABLE`을 반환했다. 이 합성 사례에서 신청 가능 순서 목록은 비어 있었고 학적 및 활성 계획 상태는 보존됐다. 검증기의 요청 대상을 실제 경로에 맞추고 학기를 명시했다. 마일리지 가용량 확인은 `/mileage-strategy/availability`의 응답에서 가용량과 빈 배분을 확인한다.

잠금 환경에서 Python 3.12.4, CP-SAT의 최적해 10, API 상태 200과 비인증 Agent 401을 확인했다. 테스트는 기존 격리 DB와 프론트 빌드를 재사용한다. 지속 부하와 최종 패키지 판정은 별도 단계에 남아 있다.

실제 Edge 전체 여정은 60/60으로 종료했다. 이전 56건 다음에 신입생 전략, 마일리지 가용량, 학적 삭제 이후 조회 2건을 확인했다. 마지막 성공은 `degree_summary_requires_records_after_confirmed_deletion`이다. 사례별 증거는 `artifacts/private/final07/phase-18/journeys-round-006.json`에 있다. 이번 수정은 검증기와 문서에 한정된다.
