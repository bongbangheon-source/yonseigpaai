# FINAL 09 · 화면과 기능 대응

기존 API 응답과 사용자 상태를 연결한다. Stitch의 학점, 과목, 시간표 예시, 임시 탐색·결과·계정은 제품에 반입하지 않았다. 공통 셸 적용 범위와 개별 화면의 디자인 동등성은 별도로 판정한다.

| Stitch 폴더 | 제품 표면 | 접근 | 연결 API | 이번 적용 범위 |
| --- | --- | --- | --- | --- |
| `yonsei_ai_planner` | 인증 | `/study` | `POST /session` | 로그인 |
| `ai_1` | AI 워크스페이스 | `/study` | `GET /roadmaps/current?dashboard=true` | 미등록 |
| `ai_2` | AI 워크스페이스 | `/study` | `GET /roadmaps/current?dashboard=true` | 등록 |
| `ai_3` | 상담 결과 | `/study#study-assistant` | `POST /agent/chat` | 결과 카드 |
| `01` | 학점 계산 | `/study#study-credits` | `POST /credits/calculate` | 공통 셸 |
| `02` | 졸업 진단 | `/study#study-graduation` | `POST /graduation/audit` | 공통 셸 |
| `03` | 로드맵 설정 | `/study#study-roadmap` | `POST /student/profiles/{id}/roadmaps` | 공통 셸 및 활성 상태 갱신 |
| `04` | 강의 추천 | `/study#study-recommendation` | `POST /recommendations/*` | 공통 셸 |
| `05` | 시간표 | `/study#study-timetable` | `/student/profiles/{id}/timetables` | 공통 셸 |
| `06` | 수강신청 전략 | `/study#study-registration` | `/student/profiles/{id}/enrollment/*` | 공통 셸 |
| `07` | 저장한 계획 | `/study#study-saved` | `/student/profiles/{id}/roadmaps 및 timetables` | 공통 셸 |
| `08` | 학적 관리 | `/study#study-records` | `/imports, /imports/staged` | 공통 셸 |
| `09` | 사용자 설정 | `/study#study-settings` | `PUT /student/profiles/{id}/planning-preferences` | 공통 셸 |
| `10` | 회원가입 | `/study → 회원가입` | `POST /signup` | 인증 양식 |
| `11` | 비밀번호 복구 | `/study → 비밀번호 재설정` | `POST /password/reset 및 confirm` | 활성 환경 양식 |
| `12` | 공개 강의 탐색 | `/catalogue` | `기존 catalogue API` | 검색 레이아웃 |
| `13._ai` | 모바일 AI | `/study` | `동일 AI API` | 반응형 |
| `14` | 모바일 로드맵 | `/study#study-roadmap` | `동일 로드맵 API` | 반응형 공통 셸 |
| `15` | 모바일 학사관리 | `/study#study-graduation` | `동일 진단 API` | 반응형 공통 셸 |

구현 위치는 `apps/web/app/study/page.tsx`와 같은 폴더의 `workspace.tsx`, `academic-chat-reply.tsx`, 각 도메인 패널이다. 공개 탐색은 `apps/web/app/catalogue/page.tsx`를 사용한다. 해시 전환에서 공통 프로필 및 상담 상태를 유지하고 업로드 확정·삭제와 로그아웃에 따른 상태 변경 계약은 유지한다.
