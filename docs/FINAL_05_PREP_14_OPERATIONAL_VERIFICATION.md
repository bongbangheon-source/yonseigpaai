# FINAL 05 PREP 14 · 실제 로컬 운영 경로

별도 로컬 계정의 회원가입 201, 재로그인 200, 비인증 차단 401 및 BASIC 공식 근거 6건을 확인했다. 동일한 합성 소유자에 대해 확정 GPA, 졸업 감사, 로드맵 생성, 저장, 연결 시간표, 마일리지 상담, 학적 변경, 변경 감지, 재검산과 새 계획을 확인했다. 운영용 Next 빌드와 실제 Edge에서 로그인·합성 학사 업로드·계획 선택·시간표 연결·저장·재조회·소유권·삭제를 재검증했다.

시간표 연결 때 기존 API가 솔버를 다시 실행하면서 다른 대안을 내놓아 409가 났다. 새 경로는 선택한 후보와 학적·규칙·카탈로그·요청 버전을 다시 검산한다. 예상 대안이 바뀌어도 필요 없는 재탐색 때문에 선택을 잃지 않는다. 입력이나 공식 근거가 바뀌면 재계산이 필요하다. 계획 상태·발견한 해의 상태·탐색 제한·현재/수강 중 요건 상태를 화면에서 구분한다.

[test_roadmap_browser.py](../tests/test_roadmap_browser.py) · [test_final05_prep.py](../tests/test_final05_prep.py) · [personal_roadmap_routes.py](../apps/api/personal_roadmap_routes.py) · [personal_timetable_routes.py](../apps/api/personal_timetable_routes.py) · [roadmap-panel.tsx](../apps/web/app/study/roadmap-panel.tsx)
