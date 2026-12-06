# Phase별 Codex 개발 프롬프트 (00~31)

v1.0 | 각 파일을 순서대로 실행. 0의 조기 수집 검토와 7/12 실제 승인 범위 PoC를 분리. 의존성이 막히면 독립 작업을 fixture로 진행하고 완료로 과장하지 않는다.

## 단계표

| Phase | 작업 | 의존성 | 요구사항 |
|---|---|---|---|
| [00](phases/00.md) | 전체 자료 등록·품질 검사 및 수집 가능성 사전 검토 | 없음 | F01,F03,F04,F05,F09,F10,F11 |
| [01](phases/01.md) | PRD 확정 및 UI/UX 설계 | 00의 자료 및 미확인 항목 정리 | F01~F12 |
| [02](phases/02.md) | 개발 환경 및 저장소 초기화 | 01 | F11,F12 |
| [03](phases/03.md) | Supabase DB 및 보안 기반 | 02 | F01,F11,F12 |
| [04](phases/04.md) | 졸업요건 공식 규칙 구조화 | 03 | F03 |
| [05](phases/05.md) | 개설 강의 엑셀 파서 및 DB | 03,04의 과목 사전 | F04 |
| [06](phases/06.md) | 수업계획서 PDF 파서 | 05 | F04,F05,F07,F08 |
| [07](phases/07.md) | 연세포탈 공통 강의 자동 수집기 | 00 권한 검토,05,06 | F04,F11 |
| [08](phases/08.md) | 개인 학사정보 업로드 및 파싱 | 03 | F01 |
| [09](phases/09.md) | 학점·GPA·재수강 계산기 | 04,08 | F02 |
| [10](phases/10.md) | 학번별 졸업요건 판정 엔진 | 04,09 | F03 |
| [11](phases/11.md) | 연세포탈 결과와 교차 검증 | 08~10 | F03,F11 |
| [12](phases/12.md) | YBIGTA 기반 에타 수집 PoC | 00,03,05 | F05,F11 |
| [13](phases/13.md) | 에타 구조화 평가·개별 리뷰 수집 | 12 | F05,F11 |
| [14](phases/14.md) | 에타 시간표 등록 인원 자동 수집 | 12,05 | F09,F11 |
| [15](phases/15.md) | 에타 학업 게시판 분석 | 12 | F05,F09,F11 |
| [16](phases/16.md) | 연세포탈-에타 강의 데이터 매칭 | 05,06,13,14,15 | F04,F05,F11 |
| [17](phases/17.md) | 강의평 전처리 및 대표 문장 구축 | 13,16 및 데이터 이용 권한 | F05 |
| [18](phases/18.md) | 코사인 유사도 후보 선별 및 GPT 라벨링 | 17 | F05 |
| [19](phases/19.md) | KoBERT 계열 파인튜닝 및 성능 검증 | 18 및 충분한 권한 확인 데이터 | F05 |
| [20](phases/20.md) | 가중치·최신성·신뢰도 추천 점수 | 13,16,18; 19는 선택적 모델 입력 | F05 |
| [21](phases/21.md) | pgvector 및 RAG 검색 | 16,18,20 | F05,F06 |
| [22](phases/22.md) | AI 챗봇 및 도구 호출 Agent | 10,20,21; 23~29는 typed stub | F06 |
| [23](phases/23.md) | 졸업 학기별 로드맵 최적화 | 10,20,22 | F07 |
| [24](phases/24.md) | 시간표 및 공강 최적화 | 05,06,20,23 | F08 |
| [25](phases/25.md) | 선수과목·교차인정·개설주기 고도화 | 04,10,23,24 | F03,F07,F08 |
| [26](phases/26.md) | 과거 마일리지 수집 및 구조화 | 00,07,16 | F10,F11 |
| [27](phases/27.md) | 1학년 선착순 및 대기순번 전략 | 14,24,26(정원 데이터) | F09 |
| [28](phases/28.md) | 증원 가능성 및 학년별 정원 분석 | 15,26,27 | F09,F10 |
| [29](phases/29.md) | 마일리지 규칙 및 최적 배분 | 26,28,24,09,22 | F10 |
| [30](phases/30.md) | 전체 통합·보안·정확도·성능 검증 | 03~29, 차단된 기능은 명시적 비활성화 | F01~F12 |
| [31](phases/31.md) | 배포 및 타 학과·타 대학 확장 기반 | 30 및 사용자 배포 승인 | F12 |

## 전체 프롬프트 본문

각 Phase의 공통 지시 및 종료 지시는 동일하지만, 독립 파일에도 포함되어 있다.


---

# Phase 00 — 전체 자료 등록·품질 검사 및 수집 가능성 사전 검토

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 없음
- 요구사항: F01,F03,F04,F05,F09,F10,F11
- 입력 자료: SOURCE_DATA_DIR, A~H 56개 원본, SOURCE_REGISTER, YBIGTA 저장소

## 구현 지시

원본 파일명·경로·크기·해시·MIME·페이지/시트 수·개인정보·파싱 가능성·권한 상태를 로컬 manifest로 작성한다. A13 수정 시트와 적용 학번, A02/A03 코드 누락, C01 70분반·폐강 1, H 정원/수용 인원 충돌을 조사한다. B/C/G 개인 정보 포함 여부를 검토하고 합성 fixture 전략을 작성한다. YBIGTA README와 크롤러/학습 구조, 라이선스 및 현재 포탈·에타 자동수집 허용 여부를 조사한다. 화면 표본으로 locator/DOM 검증 항목을 설계하되 승인 없이는 실제 사이트 자동화하지 않는다. 자료별 접근/추출/검증 상태와 우선순위를 구분한다.

## 검증 및 완료 기준

56개 원본 목록 대조(미확보·중복은 수치와 함께 기록); 원본 해시 재실행 일치; 개인정보가 포함된 manifest/fixture 공개 금지; 수집 권한·차단 리스크 및 다음 단계 결정 문서화. 파일 접근 불가 또는 이용 권한 미확정은 별도 BLOCKED/PARTIAL 항목으로 기록.

## 산출물

docs/source_manifest.md 또는 비식별 manifest.csv, docs/data_quality_report.md, docs/collection_feasibility.md, docs/PROGRESS.md

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 01 — PRD 확정 및 UI/UX 설계

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 00의 자료 및 미확인 항목 정리
- 요구사항: F01~F12
- 입력 자료: PRD, DECISIONS, 자료 분석 보고서

## 구현 지시

사용자 흐름(업로드→검수→진단→강의 추천→로드맵→신청전략→저장)을 정의한다. 화면별 입력·출력·빈 상태·오류·접근성·출처 표시와 지원 학번/전공 유형을 구체화한다. 1학년/2학년 이상 기능 분기, 가중치 설정 UI, 불명/예상/확정 상태, 관리자 수집 검수 화면을 와이어프레임과 요구사항 ID로 연결한다. 기술/범위 변경은 결정 기록에 제안한다.

## 검증 및 완료 기준

모든 F01~F12에 화면 및 수용 조건 연결; 개인정보/데이터 부족·충돌·미지원 UX 명시; 실제 기능 완료를 주장하지 않음.

## 산출물

docs/ui_spec.md, docs/requirements_traceability.md, PRD 변경 제안

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 02 — 개발 환경 및 저장소 초기화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 01
- 요구사항: F11,F12
- 입력 자료: AGENTS, DB 설계, 기존 Git 저장소 여부

## 구현 지시

기존 구조를 점검 후 apps/web, apps/api, collectors, packages/contracts, ml, supabase, tests를 구성한다. Next.js/TypeScript, FastAPI/Python, lint/typecheck/pytest, 로컬 환경 스크립트와 health endpoint, .env.example 및 ignore를 준비한다. 라이브 수집·LLM 없이 mock 실행 가능하게 한다. 공식 문서에서 의존성 호환 버전을 확인하고 lockfile로 고정한다. CI 최소 검증과 실행 README를 만든다.

## 검증 및 완료 기준

프론트와 API health 로컬 실행 또는 차단 이유 명시; lint/typecheck/pytest 실제 실행; 실제 키/원본 파일 커밋 없음; clean checkout 재현 절차.

## 산출물

프로젝트 scaffold, lockfiles, .env.example, CI, 개발 실행 가이드

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 03 — Supabase DB 및 보안 기반

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 02
- 요구사항: F01,F11,F12
- 입력 자료: DATABASE_DESIGN, PRD, source manifest

## 구현 지시

논리 스키마를 순차 migration SQL로 변환하고 UUID/FK/유니크/check/index/버전 관리 정의. 우선 기관·학기·출처·규칙·사용자·강의 핵심 테이블, RLS/Storage private policies, 사용자 부모 소유자 일치 제약을 만든다. 나머지 모듈 migration 계획을 유지한다. 합성 seed와 rollback/upgrade 안내, API 계약 타입을 작성한다. 운영 DB는 건드리지 않는다.

## 검증 및 완료 기준

로컬 migration fresh install/재실행(절차대로)/seed 성공 여부; A/B 사용자 교차 조회·쓰기 거부; 공통 read-only·관리자 쓰기 제한; FK, duplicate, negative 값 테스트; service key 클라이언트 미노출.

## 산출물

supabase/migrations, seed, DB/RLS tests, docs/schema_mapping.md

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 04 — 졸업요건 공식 규칙 구조화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 03
- 요구사항: F03
- 입력 자료: A01~A13, source register

## 구현 지시

2023~2026학번 일반입학 단일전공 규칙부터 원본 페이지·시트·셀을 근거로 구조화한다. A13 21개 시트의 적용 유형 및 개정본을 비교하고 2025 상경계열/경제 본전공/타전공 복수전공 분리한다. 전공기초·전필·전선·택1, 교양 영역·채플·RC·영어·고학년 단위, 교차/대체/면제/불인정 및 중복 여부를 규칙 DSL로 작성한다. A02/A03 누락 코드·명칭을 C01 등과 대조하고 확인 불가면 unresolved. 관리자 검수 승인 후 활성화.

## 검증 및 완료 기준

2023~24 vs 2025~26 규칙 분리 테스트; 필수/택1/영역/최소학점 source locator 존재; 모호한 시트·교차인정 미확정은 미지원/검토로 표시; 원본 대비 diff 보고서.

## 산출물

rules schema/seed/importer, docs/graduation_rule_matrix.md, 검증 큐

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 05 — 개설 강의 엑셀 파서 및 DB

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 03,04의 과목 사전
- 요구사항: F04
- 입력 자료: C01, A01/A03

## 구현 지시

헤더 병합/Unnamed/빈행과 학정번호-분반-실습 문자열 보존을 처리한다. C01의 학기·캠퍼스·학년·종별·시간·교수·강의실·원격·언어·평가·폐강·UIC 조건을 파싱하고 원본 값과 정규화 값 보존. 과목명 변경/학정번호 중복은 검토 큐. 학년 표기가 추천인지 제한인지 확인. 동일 파일 upsert 멱등성을 구현한다.

## 검증 및 완료 기준

실제 C01 사용 가능 시 70개 유효 분반·폐강 1 검증; 01/00 보존; 폐강 추천 제외; 미기재 정원은 NULL; 시간표/캠퍼스/중복 검증; 재입력 중복 없음.

## 산출물

catalog importer, typed schema, migration, synthetic fixtures, parse report

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 06 — 수업계획서 PDF 파서

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 05
- 요구사항: F04,F05,F07,F08
- 입력 자료: C02~C11, C01

## 구현 지시

계획서 텍스트/레이아웃 추출로 학정번호·분반·수정일·내용·수업목표·평가 비율·팀플/과제·선수과목·시험·주차별 계획 파싱. 출력 학생 정보와 불필요 연락처 제거. 표/본문 불일치 및 합계 이상 감지; 최신 수정 버전과 근거 위치 보존. 선수 필수/추천, 중복수강 제한을 구분. OCR/수동 확인은 텍스트 추출 실패 시 허용된 로컬 환경에서만.

## 검증 및 완료 기준

계량경제학 Group Project, 미시경제학 선수 요구, R 수강 제한, 금융공학 추천 선수, 미분적분학 평가 상충 fixture 테스트; 10개 자료별 성공/실패 필드 보고; 개인정보 미출력.

## 산출물

syllabus parser, schema/fixtures, docs/syllabus_parse_report.md

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 07 — 연세포탈 공통 강의 자동 수집기

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 00 권한 검토,05,06
- 요구사항: F04,F11
- 입력 자료: C01/C02~11, G01/G02, 공식 조회 화면

## 구현 지시

학기/학과 discovery, 개설 강의 및 계획서 fetch/parse/validate/persist/report를 분리하고 Playwright 공통 어댑터를 만든다. 허가된 실제 DOM에서 locator 검증(승인 없으면 synthetic HTML). permission gate·rate limit·수집 중단·인증 오류/429/CAPTCHA 대응·스냅샷 해시·재시도·stale 알림을 구현한다. 개인 계정 자동 로그인 없음. 공식 정원/과거 배정 접근 가능성은 확인만 하고 Phase 26에서 구현.

## 검증 및 완료 기준

mock DOM 수집→DB 멱등성, 페이지 이동/빈 결과/실패/중단 테스트; live OFF 기본 및 권한 없는 호출 차단; 실제 PoC가 허용될 때 소량 검증 결과 기록; 미승인 시 PARTIAL/BLOCKED.

## 산출물

collectors/yonsei, common collector contract, runbook, collection tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 08 — 개인 학사정보 업로드 및 파싱

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 03
- 요구사항: F01
- 입력 자료: B01/B02 (비공개), A10, 개인정보 정책

## 구현 지시

사용자 인증·private storage 또는 로컬 일시 처리, PDF/CSV/XLSX/이미지 업로드 검증을 구현한다. 이수 현황과 전체 이력, 학기·과목·성적·학점·재수강/수강중·인증을 구조화. 학생 이름/전체 학번은 파싱 후 제거하고 사용자가 미리보기 수정·확정. 파일 중복, 불명 컬럼, 파싱 신뢰도, 삭제 및 보관기한 정책 제공. 파일 원본을 외부 LLM에 전송하지 않음.

## 검증 및 완료 기준

B01/B02 기반 로컬 대조 또는 비식별 fixture; 변형 PDF/빈파일/잘못된 형식/다른 사용자 업로드 접근 거부; 확인 전 이력 반영 금지; 원본 삭제 및 중복 검증.

## 산출물

import API, upload/review UI, parser tests, private storage policy

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 09 — 학점·GPA·재수강 계산기

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 04,08
- 요구사항: F02
- 입력 자료: A10, G01/G02, B02

## 구현 지시

학점 상태 및 평점 환산 규칙을 버전별 엔진으로 만든다. F/NP, P/S/U, 철회, 재수강 최종 인정, 재수강 후 F, 성적상한/횟수, 계절학기, 예측 GPA를 구분한다. Decimal 연산, 이수 완료/수강중/예상 분리, raw grade 보존. 불명 규칙은 판정 보류. 학점계산 UI와 API 제공.

## 검증 및 완료 기준

0.5학점, 중복·재수강 후 F, 평점 산입 제외, 0 denominator, 이전 성적 보존, 예상값 미확정 표시. 공식 출력값 대조 및 불일치 보고.

## 산출물

credit engine/API/UI, unit tests, grade policy fixtures

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 10 — 학번별 졸업요건 판정 엔진

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 04,09
- 요구사항: F03
- 입력 자료: 검증된 룰팩, 과목/인증/학점 이력

## 구현 지시

요구사항 트리 evaluator와 학점 할당 로직 구현. total/category/required/choose_n/area/count/cert/level/recognition 제약, 중복 허용 여부, 완료·예상·미확인·미지원 상태를 처리한다. 부족 학점과 필요한 과목, source locator, rule_version 제공. 충돌 규정 및 미지원 전공 유형에서 졸업 가능 확정 금지. 프론트 대시보드 구성.

## 검증 및 완료 기준

2023~24/25~26 코호트, 택1 양쪽 이수, 교차·대체/면제, 채플·RC·영어, 고학년 단위, 수강중 가정, 중복 금지 테스트; 결정론적 결과.

## 산출물

graduation evaluator/API/UI, rules fixtures, unit tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 11 — 연세포탈 결과와 교차 검증

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 08~10
- 요구사항: F03,F11
- 입력 자료: B01/B02, A13 공식 규칙

## 구현 지시

원본 학생 자료는 로컬 보호 환경에서만 사용해 포탈 학점취득현황과 엔진 결과를 영역별 비교한다. 합성 회귀 fixture로 일반화. 확정/수강중/부족/대체·교차·일반선택 수치의 의미를 확인한다. 공식 포탈에서 놓칠 수 있는 학과 특수조건을 별도 평가. 차이를 파서/규칙/자료상 불명으로 분류.

## 검증 및 완료 기준

모든 검증된 규칙의 계산 불일치 원인 기록; 실제 검증값과 합성값 구분; unresolved가 있으면 사용자에게 노출; 차이 수정 후 회귀 테스트.

## 산출물

docs/audit_validation_report.md, sanitized regression fixtures, verification UI

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 12 — YBIGTA 기반 에타 수집 PoC

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 00,03,05
- 요구사항: F05,F11
- 입력 자료: D01/D04/D06~D08, YBIGTA README/코드

## 구현 지시

기존 Selenium/Kotlin 요청·파서·모델·repository 분리 구조를 분석하고 독립 Python Playwright PoC 설계. 공개 저장소 라이선스 확인, 승인된 DOM/fixture 기반 검색 및 상세 페이지 파싱; 개요/개별 리뷰/스크롤 추가 로딩 형태 조사. 로그인 세션 우회·비공개 API 추측/인증정보 공유 금지. live permission scope 및 중단 제어. 화면 자료는 필드 설계에만 활용.

## 검증 및 완료 기준

허용된 소량 실제 PoC 또는 fixture 검증을 명시; 검색→상세→추가 로딩 흐름의 실패/중복/중단 테스트; 접근 승인 부재 시 라이브 결과 미확인.

## 산출물

collectors/everytime PoC, docs/ybigta_reference.md, permission checklist, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 13 — 에타 구조화 평가·개별 리뷰 수집

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 12
- 요구사항: F05,F11
- 입력 자료: D06~D08 및 허용된 HTML

## 구현 지시

평점/평가 수/별점분포/성적·조모임·과제 비율 및 개별 별점·수강학기·본문·추천 수(허용 시)를 별도 스키마로 파싱. 누적 스냅샷과 개별 리뷰 구분. 안정적 ID/해시 중복 제거 및 삭제/수정 처리. 비율 합의 반올림 오차 검증, 날짜 없는 평가 표시, raw review 권한·보존 정책 적용. 대량 실행은 별도 승인.

## 검증 및 완료 기준

3개 유형 샘플 화면에 맞춘 합성 fixture; 빈 평가/오래된 학기/중복/비율 오류/파서 변경; 개별 및 누적 중복 카운트 금지; live OFF 테스트.

## 산출물

review collector/parser, review schema migration, tests, collection report

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 14 — 에타 시간표 등록 인원 자동 수집

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 12,05
- 요구사항: F09,F11
- 입력 자료: E01~E03, C01

## 구현 지시

학기 선택·분반 검색·학정번호/실습/등록 인원 파싱을 구현하고 시각별 스냅샷 저장. 관측 단계(신청 전/후/변경기 등) 분리. 과거 학기 지원 여부는 허용된 실험으로 확인. 등록 인원을 실제 신청 수와 동일시하지 않음. 캠퍼스·분반 매칭 검수.

## 검증 및 완료 기준

분반 식별자 leading zero 보존; 등록 0 vs null; 같은 시간 스냅샷 중복 금지; 학기/단계 및 as_of 보존; 승인 없는 자동 실행 차단.

## 산출물

demand collector, timetable_demand migration, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 15 — 에타 학업 게시판 분석

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 12
- 요구사항: F05,F09,F11
- 입력 자료: F01~F04, permission scopes

## 구현 지시

허용된 검색 범위에서 교수/강의 추천, 증원, 마일리지 경험 정보 구조화. 질문·경험 주장·공식근거 후보·비방/무관 분류. 과목/교수/학기 추정 및 불명, 증원 규모/시점, 마일리지 컷 주장과 검증 상태. 개인 식별정보 제거, 근거 없는 소문 추천 제외, 원문 저장/외부 AI 전송 각각 승인. 실제 게시글 무단 학습 금지.

## 검증 및 완료 기준

질문을 증원 사실로 오인하지 않음; 과목 동명이인/학기 불명/개인정보/프롬프트 인젝션 테스트; 공식 자료 대조 이전에는 claim 상태.

## 산출물

community collector/structurer, validation queue, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 16 — 연세포탈-에타 강의 데이터 매칭

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 05,06,13,14,15
- 요구사항: F04,F05,F11
- 입력 자료: course/section/review/demand/community schemas

## 구현 지시

대학+학기+학정번호+분반+실습+캠퍼스의 정확 매칭, 리뷰는 과목+교수 단위로 연결. 교수 동명이인, 이름 변경, 공동강의, 교차개설·언어 차이, 과거 학기 매칭 처리. 후보 fuzzy/임베딩 유사도는 검수 대상으로만. 수동 승인/거절·버전·근거 및 매칭 precision 평가.

## 검증 및 완료 기준

정확 코드 연결, 동일 과목 다른 교수 분리, 학기/분반 혼동 금지; unresolved 자동 추천 금지; 이전 승인 변경 감사; 재실행 멱등.

## 산출물

matching service, mapping schema, admin review UI, precision report

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 17 — 강의평 전처리 및 대표 문장 구축

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 13,16 및 데이터 이용 권한
- 요구사항: F05
- 입력 자료: YBIGTA 방법론, 허용된 리뷰 또는 synthetic

## 구현 지시

텍스트 정규화·중복 제거·문장 분리·개인정보 삭제/격리. 동일 리뷰 그룹 유지. 학점·팀플·과제·시험·강의력·수업내용·출결 등 주제별 긍정/중립/부정/불명 대표문장 및 라벨 가이드 제작. 모호한 부정문·반어·조건 표현 포함. LDA/BERTopic은 주제 발견 보조로만 계획. 사용권한별 데이터셋 분리.

## 검증 및 완료 기준

실제 원문 미승인 시 합성 텍스트만 사용; 라벨 가이드에 unknown 명시; 리뷰 ID 보존 및 중복 검증; 데이터 출처/권한/버전 기록.

## 산출물

ml/preprocess, annotation guide, anchor sentences, dataset manifest, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 18 — 코사인 유사도 후보 선별 및 GPT 라벨링

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 17
- 요구사항: F05
- 입력 자료: anchor dataset, permitted text, LLM config

## 구현 지시

임베딩과 cosine 유사도 기반 후보 추출, 무작위/희소/경계 표본 섞기. LLM structured output으로 topics, grade_score, teamwork_presence/score, assignment_score, evidence, confidence, unknown 생성. 금지된 외부 전송·비용 초과 방지. 사람 검수 워크플로우, 오류 재검수 및 리뷰 단위 집계. 라벨/프롬프트/모델 버전 기록.

## 검증 및 완료 기준

유사도가 긍정/부정을 결정하지 않음; 다중 주제/부정/미언급 null/반어 테스트; JSON schema 및 비용 제한; 승인 전 mock 라벨러; 골드셋 검수 차이 기록.

## 산출물

ml/labeling pipeline, prompts/schema, annotation report, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 19 — KoBERT 계열 파인튜닝 및 성능 검증

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 18 및 충분한 권한 확인 데이터
- 요구사항: F05
- 입력 자료: 검수 라벨 dataset, model candidates

## 구현 지시

KoBERT/KLUE-RoBERTa 등 사전학습 후보를 비교해 multi-label 주제 및 지표별 방향/유무 예측을 학습. 리뷰 그룹/시간 holdout으로 train/val/test 분리, 필요시 강의·교수 그룹 분리. baseline(LLM 또는 단순 classifier)과 비교. micro/macro F1, 클래스별 precision/recall, 혼동행렬, calibration 및 불명 검출. 데이터셋/seed/hyperparams/모델 카드 기록. 배포 기준은 검증 결과 및 사용자 승인.

## 검증 및 완료 기준

데이터 누출 검사 및 실제 학습 로그; 데이터 부족/비용/권한 미확보 시 BLOCKED로 표시하고 fallback 유지; 재현 명령과 학습 결과 제공; 모델 파일·원문 Git 제외.

## 산출물

ml/train/evaluate, model card, test split manifest, evaluation report

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 20 — 가중치·최신성·신뢰도 추천 점수

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 13,16,18; 19는 선택적 모델 입력
- 요구사항: F05
- 입력 자료: PRD 6절, review labels/summary, syllabus

## 구현 지시

평점 40 학점 30 팀플 20 과제 10, 사용자 가중치 정규화. 최신 완료 정규학기 기준 반감기 4학기, prior strength 10; 지표별 가중 관측수 및 posterior 계산. 미언급/불명/누적 대체/무관측과 계획서 사실 구분, 리뷰당 한 표본. 동일 자료 중복 금지, 수강 신청 위험 별도. 순위·근거·coverage/recency/source_mode·algorithm_version 제공.

## 검증 및 완료 기준

수식 golden tests(0,2,4,8학기), 오래된 후기/미래학기/null/전체 미관측/별점 범위/0 가중치 합/중복 리뷰; hard 팀플 금지와 불명 처리; 40:30:20:10 정확성.

## 산출물

scoring engine/API, score tests, configurable preferences UI

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 21 — pgvector 및 RAG 검색

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 16,18,20
- 요구사항: F05,F06
- 입력 자료: course/syllabus/authorized review summaries, embedding model config

## 구현 지시

강의·교수·학기·주제별 검색 문서를 생성하고 permission scope와 model version을 붙인다. 벡터 모델 차원 확정 후 DB migration, 정형 필터 후 cosine 검색, 출처·최신성·강의 매칭 상태 유지. 검색/LLM 요약은 분리하고 prompt injection·저작권·개인정보·무관 데이터 차단. 임베딩 갱신/삭제/모델 변경 정책.

## 검증 및 완료 기준

실제 검색 결과 관련성 평가(golden queries); 권한 없는 문서/다른 대학/폐강 필터; 다른 모델 차원 거부; null/검색 실패; API 없는 mock mode.

## 산출물

RAG pipeline, embeddings migration, retrieval evaluation, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 22 — AI 챗봇 및 도구 호출 Agent

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 10,20,21; 23~29는 typed stub
- 요구사항: F06
- 입력 자료: PRD 8절 tool contracts, auth, engines

## 구현 지시

Single Agent + typed tools 구현. 사용자 자연어를 hard/soft/weights/target term으로 구조화, 필요한 도구만 호출, 결과 검증 및 출처를 설명. 미구현 roadmap/enrollment tool은 명확한 unavailable 응답(stub이 실제 결과처럼 표시되지 않음). 실행 횟수/토큰·timeout·취소·오류 및 fallback, 소유자 scope, 저장 전 확인. LangGraph는 필요성 검토 후 사용자 승인.

## 검증 및 완료 기준

가중치 변경, 팀플 절대 금지 vs 선호, 공강, 규정 위반 요청, 데이터 미비, injection, 다른 계정 조회 차단, 저장 미승인 차단; mock tool-call traces 및 응답 근거.

## 산출물

agent API/orchestrator, chat UI, tool registry, E2E tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 23 — 졸업 학기별 로드맵 최적화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 10,20,22
- 요구사항: F07
- 입력 자료: audit results, course catalog, term rules, preferences

## 구현 지시

OR-Tools 기반 과목×학기 선택 및 요구사항 충족 계획. 학기별 수강한도/예외·필수/택1/선수·중복·교양·고학년·인증 등 조건을 실제 지원 규칙으로 적용. 미래 미공개 강의는 예상으로 표시. 졸업 목표 학기, 선호, 필수 과목 우선 및 대안. infeasible 원인/완화 제안만 제공. Agent 도구 연결.

## 검증 및 완료 기준

가능/불가능/남은 1학기/졸업 부족/수강한도/과목 중복/미공개 학기 fixture; 독립 validator가 모든 제약 검증; unknown 규칙 완료 확정 금지.

## 산출물

roadmap solver/API/UI, typed tool, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 24 — 시간표 및 공강 최적화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 05,06,20,23
- 요구사항: F08
- 입력 자료: C01, syllabi, H, G01/G02, preferences

## 구현 지시

요일·교시·시험·대면/실시간/동영상콘텐츠/동영상(중복수강불가) 파싱과 충돌 검사. 신촌/국제 이동 제약과 RC 제한, 목표 학점/공강/선호 언어, 동일 과목 다중 분반 방지. 시간표 조합과 대안, 사용자 선택 및 저장 확인. 시간 미정은 경고, 수업이 비대면이라고 모두 중복 가능 처리 금지.

## 검증 및 완료 기준

중복 허용 동영상 vs 중복불가 동영상, 시험 충돌, 캠퍼스 이동, 폐강, 실습 묶음, 사용자 hard constraints 및 목표 학점 검증.

## 산출물

schedule solver/UI/API, timetable tool, collision tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 25 — 선수과목·교차인정·개설주기 고도화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 04,10,23,24
- 요구사항: F03,F07,F08
- 입력 자료: A13, syllabus, past catalog history

## 구현 지시

필수 선수 vs 권장 선수 구분 및 과목 대체/교차인정, 중복 제한과 제약조건 재검증. 과거 개설학기 이력을 확보한 경우 개설 가능성 추정, 샘플 부족 시 unknown. 공식 규정과 계획서 근거가 다르면 검수. 로드맵 계획의 재계산 및 영향 표시.

## 검증 및 완료 기준

선수 순서 위반/사이클/대체 과목/교차 인정/미확인 규칙/개설주기 자료 부족; 실제 개설과 추정 혼동 금지; 이전 회귀 테스트 통과.

## 산출물

prereq/recognition engine enhancements, offering estimates, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 26 — 과거 마일리지 수집 및 구조화

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 00,07,16
- 요구사항: F10,F11
- 입력 자료: G01/G02, G07~G12, approved portal results

## 구현 지시

학기·분반·신청 단계·정원 그룹·상한·신청인원·최소/평균/성공컷 의미를 구조화. 허용된 조회를 통해 자동 수집기 구현, 캡처는 파싱 fixture용. 개인 신청자 기록은 필요한 경우 로컬 일시 처리 후 비식별 집계만 저장, 소수 집단 억제와 재식별 위험 검토. 규정별 데이터 분리, 중복/스냅샷 관리. 개인정보 및 민감 우선순위 로그 금지.

## 검증 및 완료 기준

과목별 cap 12 같은 예외, 최소 신청점≠성공컷, 동점 성공/실패 구분, 전체/전공/학년별 정원 의미 검증; 실제 수집 미승인 시 fixture only.

## 산출물

mileage collector, history/outcome stats migration, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 27 — 1학년 선착순 및 대기순번 전략

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 14,24,26(정원 데이터)
- 요구사항: F09
- 입력 자료: G01/G02, E demand, section capacity, user priorities

## 구현 지시

진급학년·신청 단계·정원 그룹 확인. 실제 해당 학기에 적용되는 선착순 및 대기순번 초기화 규칙. 잠재수요/공식정원과 실제 경쟁률 분리, 대체 분반 및 필수 과목 중요도·신청 실패 손실 기반 추천 순서. 정원 0/미확인 및 데이터 관측 시각 차이를 처리. 대안과 순서 변경 영향 설명. Phase 28 증원 데이터는 이후 연결.

## 검증 및 완료 기준

정원 미달/초과/0/null, 다른 학년, 과거 수요 관측 시점, 우선순위와 대체 분반, 신청 절차 분기; 근거 없는 성공확률 미출력.

## 산출물

first-come strategy engine/API/UI, Agent tool, tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 28 — 증원 가능성 및 학년별 정원 분석

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 15,26,27
- 요구사항: F09,F10
- 입력 자료: H01~H03, 공식 정원 스냅샷 및 F claims

## 구현 지시

H 엑셀의 물리 수용 인원/강의실 정원/범위 컬럼을 구분. 강의실 코드 정규화와 상충값 검수. 공식 정원 변경 기록 및 학년별/전공별 할당 구조 모델링. 에타 증원 주장은 확인 전 주장 상태 유지. 증원 수치가 없으면 unknown, 좌석 여유를 증원 보장으로 쓰지 않음. 선착순/마일리지 도구에 보조 지표 제공.

## 검증 및 완료 기준

I자A201 상충 수치 fixture, 동일 강의실 다른 시점, 정원 변경 전후, 게시글 질문 vs 사실 주장, 그룹 중첩 처리; 정원 추정치와 공식값 구별.

## 산출물

capacity importer/analysis, admin verification, strategy updates/tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 29 — 마일리지 규칙 및 최적 배분

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 26,28,24,09,22
- 요구사항: F10
- 입력 자료: G01/G02, mileage stats, quotas, preferences, personal context

## 구현 지시

학기별 마일리지 총량·과목별 상한·최대36 사용 개수·최소점/과목수/학점 규칙 구현. G01의 9단계 동점 우선순위와 특수교육/전공/초수강/이수학점 비율, 과목수 최대6, 학년/전공 정원 적용 범위 검증. 정확 배정 재현 불가시 명시. 과거 데이터 충분하면 시간 holdout으로 baseline vs 로지스틱/LightGBM 평가·확률 보정(Brier/calibration). 부족 시 시나리오 기반 정수 최적화만. 안전/균형/도전 배분, 차선 과목 및 위험 설명. 사용자 확인 전 저장 금지.

## 검증 및 완료 기준

상경대 72, cap12, 36×2 위반, 직전학기 비율 상한, 예외 과목수, 동점 비교 순서, 전공/학년 정원, 예산 부족, 데이터 부재/미확인 확률 금지, 난수 동점 재현성. solver 결과 독립 검증.

## 산출물

mileage optimizer/API/UI, rule pack, prediction evaluation(if available), Agent tool/tests

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 30 — 전체 통합·보안·정확도·성능 검증

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 03~29, 차단된 기능은 명시적 비활성화
- 요구사항: F01~F12
- 입력 자료: PRD traceability, migrations, tests, permission records

## 구현 지시

업로드→졸업진단→추천→로드맵→시간표→선착순/마일리지→Agent 저장 확인 E2E. source/version/as_of 및 정량/미확인 표시 검증. RLS/Storage 권한, 개인정보/secret scan, prompt injection, 파일 유효성, 수집 승인·kill switch, 삭제 및 백업 정책, migration upgrade. 성능·비용·오류/timeout 측정, 접근성, stale data·대체 경로. 미구현/미승인 기능은 플래그로 차단.

## 검증 및 완료 기준

lint/typecheck/build/pytest/E2E 실제 실행 및 결과 기록; 학점/정원/마일리지 제약 위반 0(검증 범위); cross-user 접근 차단; no raw/secret; 미통과 P0/P1 해결 또는 출시 차단.

## 산출물

docs/release_readiness.md, test matrix, security/privacy report, bug fixes

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**


---

# Phase 31 — 배포 및 타 학과·타 대학 확장 기반

## 공통 실행 지시

너는 연세대학교 AI 학점계산기 프로젝트의 Codex 개발 에이전트다. 루트 `AGENTS.md`와 `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 먼저 읽고 기존 저장소/테스트/이전 Phase 산출물을 점검해라. 현재 Phase의 범위에서 작업하고, 완료 후 전환은 AGENTS.md §6을 따른다. 이전 요구사항을 삭제·변경하지 말고 변경 제안은 결정 기록에 남긴다. 원본 A~H 자료는 `SOURCE_DATA_DIR`에서 읽기 전용으로 사용하고, 외부 접근/유료 호출/라이브 크롤링/운영 DB/배포는 승인 없이는 실행하지 않는다. 비밀값·개인 원본·허용되지 않은 후기 원문을 저장소에 넣지 않는다. 필요한 모듈이 아직 없다면 안전한 fixture/mock 및 typed stub으로 검증하고 실제 동작과 구분한다. 테스트를 실제 실행하고 실패를 숨기지 않는다.

## 범위

- 의존성: 30 및 사용자 배포 승인
- 요구사항: F12
- 입력 자료: release readiness, config, verified rules

## 구현 지시

Vercel 웹 및 별도 API/worker, Supabase 환경 분리의 배포 설계/스크립트·secret·모니터링/rollback/백업·비용 상한 준비. 실제 배포는 승인 후에만. 연세대 다른 학과/타 대학용 UniversityAdapter와 규칙 팩 schema, 데이터 출처 및 신규 지원 검증 체크리스트. 합성 타대 테스트로 학교별 규칙 독립 검증. 서비스명/비공식 안내, 개인정보 정책 및 이용범위 UI.

## 검증 및 완료 기준

로컬 또는 staging build 검증, 미승인 배포 금지; 이전 데이터 migration/rollback 절차 테스트; 다른 학교 가상 fixture에서 72점/ECO/126학점 하드코딩 미사용; release scope 및 blocked 기능 명시.

## 산출물

deployment/runbook, expansion adapter contract, release notes, final progress

## 종료 지시

해당 Phase의 완료 기준을 실제 검증하고 `docs/PROGRESS.md`에 상태(DONE/PARTIAL/BLOCKED), 변경 파일, 실행 명령과 실제 결과, 근거·미확인 사항, 다음 단계 의존성을 작성해라. PRD/DB와 불일치하는 새 결정은 `docs/DECISIONS.md`에 제안 상태로 기록해라. 답변에는 수행 내용, 변경 파일, 테스트 결과, 차단 요인, 후속 단계 준비 여부를 포함한다. **단일 Phase 요청은 여기서 종료한다. 자율 연속 개발 중에는 AGENTS.md §6의 전환·중단 조건을 적용한다.**
