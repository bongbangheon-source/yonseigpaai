# FINAL 07-10 · 실제 AI 학사 상담

학적 조회 응답을 과목·분반 검색과 별도로 표시한다. 현재 수강, 특정 학기 신청, 과거 이수를 구분하고 조회 범위·학기·학점·상태를 보여 준다. 등록 기록에 일치하는 과목이 없으면 그 범위를 명시한다. 조회 결과를 임의로 12건에 자르지 않는다.

격리된 로컬 인증과 실제 BASIC Agent로 신청 학기가 존재하는 경우와 등록 기록에서 빈 학기를 확인했다. 실제 응답의 `primary_intent`는 `student_records`였으며 `provider.route`는 `BASIC_DIRECT`였다. 외부 호출은 0건이었다. 기존 인증·학적·졸업 진단을 포함한 Edge 11건이 통과했다. `artifacts/private/final07/phase-10/assistant-browser.json` 참조.

초기 검증은 BASIC의 호환 필드 `model_mode`와 `provider.mode`를 가정했다. 제품의 실제 계약인 실행 경로와 유료 호출 여부로 판정하도록 테스트를 수정했다. 실제 AI 결과와 계산 근거의 전체 40개 브라우저 회귀는 최종 통합 검증에서 별도 집계한다.
