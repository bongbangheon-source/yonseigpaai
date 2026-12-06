# FINAL 06-17 · 실제 운영 경로 검증

Windows의 로컬 FastAPI, Supabase Auth·DB, Edge와 Next.js 개발 빌드로 확인했다. 도구 호출 자체를 확인한 API는 합성 소유자 계정으로 실제 도구와 DB를 실행한다. 보호 학적 산술 검증은 별도이며 아래의 합성 계정과 합산하지 않는다.

| 시나리오 | 검증 범위 |
|---|---|
| A · 처음 시작 | 신규 계정과 학적 업로드·확정·졸업 진단·로드맵 생성·저장에 대한 기존 Edge 및 정상 소유자 계약. 신규 합성 학적 입력으로 학기별 GPA 표를 점검했다. 실제 학생의 두 원본을 브라우저에 재업로드하는 추가 실행은 생략했다. |
| B · 관심 분야 | 실제 API의 학적·부족 요건 및 금융 분류 추천 확인. 데이터 분석 등 관심 분야 매핑의 포괄적 검증은 별도다. |
| C · 연속 수정 | 실제 API의 기본 계획, 대안·선택·복원, 부정 조건, 연속 대화, 오래된 선택 409 및 동시 활성화 200/409 확인. |
| D · 로드맵 시간표 | 실제 API에서 검산한 활성 로드맵의 2026-2 대상 과목을 조회해 공식 분반 도구로 전달했다. |
| E · 수강신청 | 연결 API의 전략은 PARTIAL. 신청 유형과 시간표 후에 마일리지 계산을 실행했다. 공식 자료 미확인 부분은 조건부다. |
| F · 공식 상담 | API와 Edge에서 2025학번 부전공 이수기준 A13 21학점 및 2026-2 마일리지 근거를 확인했다. |
| G · 폴백 | 요청 동의를 보낸 합성 계정의 모의 제한 시간 뒤 BASIC과 실제 시간표 도구 실행. 외부 네트워크 호출 0건. |
| H · 격리 | 로드맵 저장·활성화·복원 및 전환 재검증. 다른 계정의 프로필과 대화 경로에서 HTTP 404 두 건. |

실제 연결 도구 기록은 get_student_snapshot → get_catalogue_availability → read_linked_roadmap → determine_registration_type → generate_timetable → registration_strategy → validate_combined_result다. 실제 분반을 선택한 예측 시간표는 신청을 완료한 분반과 별개로 보존한다. A~H를 각각 독립된 전체 운영 시나리오로 재실행하지 않았으며 API 증거, Edge 증거, 합성 장애 주입을 위 범위대로 적용했다.

[실제 API](../scripts/verify_final06_runtime.py) · [로드맵 저장·복원 API](../scripts/verify_final05_runtime.py) · [Edge](../tests/test_academic_chat_browser.py) · [로드맵 Edge](../tests/test_roadmap_browser.py)
