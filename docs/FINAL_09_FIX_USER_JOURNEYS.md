# FINAL 09 FIX 사용자 여정

PASS 16 · FAIL 3 · BLOCKED 6 · 미실행 0.

Edge와 Webpack 로컬 빌드, loopback FastAPI, 전용 합성 Supabase가 실행 대상이다. 비밀 값과 응답 본문은 증거에 기록하지 않는다. 테스트 코드가 단계, 사전 조건, 상태 코드와 화면 기대값을 정의한다. 아래 API는 검증 목표이며 미실행 행은 호출 증거가 없다.

| ID | 기대 동작 | 확인 대상 | 결과 | 증거 또는 한계 |
| --- | --- | --- | --- | --- |
| J01 | 로그인 및 AI 기본 진입 | `POST /session` | PASS |  |
| J02 | 미등록 상태 및 프로필 생성 | `POST /student/profiles` | PASS |  |
| J03 | B01·B02 등록·검토·확정 | `POST /imports/staged, /confirm` | BLOCKED | B01 ?? ?? ? B02 ?? ??. ??? ?? B01 ??? ?? ?? ?? ? ? ??? ??. |
| J04 | 실제 등록 학사 요약 | `GET /roadmaps/current?dashboard=true` | PASS |  |
| J05 | GPA·목표 GPA | `POST /credits/calculate, /credits/goal` | PASS |  |
| J06 | 졸업 진단·부족 요건 | `POST /graduation/audit` | PASS |  |
| J07 | 상담 및 공식 근거 | `POST /agent/chat` | FAIL | AssertionError L241 |
| J08 | AI 로드맵·전체 학기 | `POST /agent/chat` | BLOCKED | ?? ??? ?? ?? ??. ?? ?? ???? ??? ?? ?? ??? ???? ??. |
| J09 | 로드맵 저장·활성화 | `POST /roadmaps, /activate` | BLOCKED | ?? ???? ????? ??? ??? ?? ??? ???? ??. |
| J10 | 활성 로드맵 복원·요약 갱신 | `GET /roadmaps/workspace, POST /activate` | BLOCKED | ?? ??? ID? ?? ? ???? ?? ??? ???. |
| J11 | 직접 로드맵 생성 | `POST /roadmaps` | PASS |  |
| J12 | 공식 강의 검색·추천 | `POST /recommendations/rank` | PASS |  |
| J13 | 공개 탐색·분반 비교 | `GET /catalogue/*` | PASS |  |
| J14 | 시간표 생성·검증·저장 | `POST /timetables/preview, /validate, /timetables` | FAIL | AssertionError L317 |
| J15 | 신입생 선착순 전략 | `POST /first-year-strategy/preview` | PASS |  |
| J16 | 마일리지 전략 및 저장 | `POST /mileage-strategy` | BLOCKED | ?? API? ?? ??? ????? ?? ??? ?????? ?? ?? ???. |
| J17 | 저장 계획 조회·복원 | `GET 저장 계획, POST /activate` | FAIL | AssertionError L380 |
| J18 | 설정 변경·재조회 | `PUT/GET /planning-preferences` | PASS |  |
| J19 | 회원가입과 로컬 이메일 인증 | `POST /signup` | BLOCKED | 가입 성공. 별도 가입 이메일 인증이 요구되는 환경은 미검증. |
| J20 | 비밀번호 복구 | `POST /password/reset, /password/reset/confirm` | PASS |  |
| J21 | 모바일 상담·전송 | `POST /agent/chat` | PASS |  |
| J22 | 모바일 로드맵·조건 변경 | `POST /roadmaps` | PASS |  |
| J23 | 모바일 졸업 진단 | `POST /graduation/audit` | PASS |  |
| J24 | 5 MB 초과 파일 직접 업로드·객체 ID 분석 | `POST Storage, POST /imports/staged` | PASS |  |
| J25 | 학사자료 삭제·로그아웃 | `DELETE /imports/{id}, /session` | PASS |  |
