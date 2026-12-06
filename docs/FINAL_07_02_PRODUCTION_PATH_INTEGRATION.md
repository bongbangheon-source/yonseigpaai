# FINAL 07-02 · 사용자 기능과 실제 호출 경로

브라우저의 `/api/v1` 요청은 Next.js 재작성 경로를 통해 FastAPI `/v1`로 연결된다. 아래 상태는 저장소에서 확인한 기존 연결과 해당 자료의 검증 수준이다. 이번 단계의 최종 브라우저 실행 결과는 단계 18의 평가와 연결한다.

| 기능 | 화면 · 프론트 코드 | 실제 API | 인증과 데이터 · 계산 | 표시와 상태 |
| --- | --- | --- | --- | --- |
| 로그인·회원가입 | `/study` · `page.tsx` | `POST /session`, `POST /signup` | Supabase Auth 공개 인증 요청 | `PARTIALLY_CONNECTED` · 기존 로그인과 가입 연결, 만료·재설정 검증 별도 |
| 학적 업로드·파싱 | 기록 · `page.tsx` | `POST /imports`, `POST /imports/{id}/confirm` | 소유자 JWT·RLS, `student_import_files.parse_upload` | `CONNECTED` · 실제 검토본과 사용자 확정 |
| B01과 공식 학점취득현황 | 기록·졸업 진단 | `POST /imports`, `POST /graduation/audit` | 공식 추출 파서와 `audit_comparison.compare_printout` | `PARTIALLY_CONNECTED` · 기존 실제 비교 미검증 31항목 |
| B02와 학적 비교 | 기록·졸업 진단 | 파일 파싱, `GET /student/snapshot`, `POST /credits/calculate` | `student_routes.snapshot_data`와 학기·누적 대조 | `CONNECTED` · 확정·수강 중·대조 상태 분리 |
| GPA·학기별 성적 | 학점 계산 · `page.tsx` | `POST /credits/calculate`, `POST /credits/goal` | 소유자 스냅샷, `credit_engine` | `CONNECTED` · 공식 계산 수치와 시나리오 구분 |
| 전공 GPA | AI 상담 · `academic-chat-reply.tsx` | `POST /agent/chat` | 소유자 학적·졸업 진단의 전공 분류와 평점 산입 규칙 | `PARTIALLY_CONNECTED` · 상담 응답에서 조회, 전용 GPA 화면 표시 확인 필요 |
| A13 진단·교양·전공·고학년·부족 학점 | 졸업 진단 · `page.tsx`, 대시보드 · `workspace.tsx` | `POST /graduation/audit`, `GET .../roadmaps/current` | 소유자 스냅샷, A13 적용 경로 및 독립 졸업 계산 | `CONNECTED` · 확인되지 않은 경로는 보류 |
| 공식 학사 근거 | 졸업 진단 및 AI 상담 | `POST /graduation/audit`, `POST /agent/chat` | 룰팩 근거·공식 학사 인덱스 | `CONNECTED` · 규칙 근거와 공식 링크 |
| 기본 로드맵 | `roadmap-panel.tsx` | `POST .../roadmaps/preview` | 소유자, 현행 학적, 공식 카탈로그, CP-SAT, 독립 검산 | `CONNECTED` · 학기별 계획 또는 조건부·불가 상태 |
| 개인화·추가 대안 | 로드맵, 상담, 설정 | `POST .../roadmaps/{id}/refine`, `POST /agent/chat`, `PUT .../planning-preferences` | 기존 계획 조건·Agent와 개인화 엔진 | `PARTIALLY_CONNECTED` · 직접 입력과 대화 조건 동기화 심화 검증 필요 |
| 비교·저장·활성화·복원 | 로드맵과 저장한 계획 | `GET .../roadmaps/{id}/compare/{other}`, `POST .../roadmaps`, `POST .../roadmaps/{id}/activate` | 소유자 검증, 서버 독립 검산, RPC 및 리비전 | `CONNECTED` · 사용자가 명시적으로 저장·선택 |
| 과목 검색 | `/catalogue`, `/catalogue/[code]` | `GET /catalog/courses`, `GET /catalog/sections`, `GET /catalog/courses/{code}` | 공개 공식 개설 카탈로그 | `CONNECTED` · 분반 근거와 누락 항목 표시 |
| 강의 추천 | `recommendation-panel.tsx` | `POST .../recommendations/rank`, `GET/PUT .../recommendations/weights` | 소유자 조건·공식 분반, 허가된 집계의 평가 점수 | `CONNECTED` · 합성 평가 검증, 미허가 실제 원문 제공 비활성 |
| 시간표 | `timetable-panel.tsx`, `weekly-schedule.tsx` | `GET .../timetables/candidates`, `POST .../timetables/preview`, `POST .../timetables/validate` | 소유자 조건·분반·수강 자격·시간표 계산 | `CONNECTED` · 시간과 공식 분반을 유지 |
| 수강신청 전략·마일리지 | `freshman-panel.tsx`, `mileage-panel.tsx` | `POST .../first-year-strategy/preview`, `POST .../mileage-strategy/preview` 계열 | 첫 신청 상태, 자격, 공식 마일리지 상한과 합성 가정 | `CONNECTED` · 전략 미리보기. 실제 신청은 제공 범위 밖 |
| AI Agent와 상태 | `page.tsx`, `academic-chat-reply.tsx` | `GET /agent/status`, `POST /agent/sessions`, `POST /agent/chat` | BASIC 도구와 접근 통제, 개인 데이터 보호 | `CONNECTED` · 도구 결과·상태·출처 |
| 모델·사용량·비용 | AI 상담 | `GET /agent/status`, `POST /agent/chat` | 서버 모델 모드, 별도 비용 원장과 사용자 동의 | `DISABLED_BY_POLICY` · 이번 검증의 외부 유료 모델 실행 |
| 학적 삭제와 계정 삭제 | 기록·설정 | `DELETE /imports/{id}` | 소유자 RLS 및 확정 자료 삭제 범위 | `PARTIALLY_CONNECTED` · 학적 삭제 연결, 계정 삭제 운영 절차 별도 |

개인 사용자 경로의 `...`는 `/student/profiles/{profile_id}`를 뜻한다. 현재 UI에 없는 API가 존재하더라도 연결된 것으로 집계하지 않는다. 주요 연결의 API 응답, DB 관측과 최종 화면의 검증 ID를 단계별 결과에 남긴다.

Agent 도구의 원본 목록은 `apps/api/agent_tools.py::registry`와 `GET /v1/agent/tools`다. 등록 도구의 역할과 입력 범위는 [통합 Agent 계약](INTEGRATED_AGENT_API.md)에 있다.

## 재개 시 확인

현재 앱의 OpenAPI에서 가입, 학적 등록·삭제, GPA, 졸업 진단, 로드맵, 시간표, 추천 및 신청 전략에 쓰이는 24개 경로와 해당 메서드가 등록된 것을 확인했다. 경로별 결과는 `artifacts/private/final07/phase-02/openapi-paths.json`에 보존했다. 카탈로그 조회는 로컬 API와 Next.js 프록시에서 이전 사전 점검 시 각각 HTTP 200을 확인했다. 재개 시 3000 포트의 종료를 별도로 관측했다.

등록 점검은 각각의 사용자 여정과 DB 결과가 일치함을 확정하지 않는다. 가입·로그인·복구 및 전공 GPA의 화면 연결과 사용자 여정별 실제 관측은 해당 단계의 추가 검증 대상이다.
