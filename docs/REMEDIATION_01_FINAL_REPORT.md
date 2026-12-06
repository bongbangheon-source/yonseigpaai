# 보완 개발 01-FINAL v2 결과보고서

2026-12-01 KST · 시작 HEAD `7ab2de1` · 검증한 코드 체크포인트 `f6b2d19`

**01-FINAL DONE.** 전용 로컬 개발 DB 연결, 볼륨 보존 재시작, 실제 개발 환경 학사 E2E를 확인했다. 문서와 결과는 후속 문서 체크포인트에 보관한다. Phase 09는 DONE, Phase 08·10·11은 PARTIAL을 유지한다.

## A. 개발 환경 구성

| 구분 | 개발 | 회귀 |
|---|---|---|
| Supabase 프로젝트 ID | `yonsei_planner_development` | `yonsei_planner_phase03_stack` |
| 설정 작업공간 | `.local/supabase-dev` | `.venv/phase03-stack` |
| API·PostgreSQL 포트 | `55321`·`55322` | 확인 시 `21184`·`30933`. 테스트 스택이 정한다. |
| 데이터 | 전용 PostgreSQL·Storage 명명 볼륨 | 별도 회귀 볼륨 및 합성 시드 |
| Studio | 비활성 | 비활성 |

- Supabase CLI 3.4.0과 기존 Docker Desktop을 사용했다. 기존 테스트 스택의 설정과 저장소 마이그레이션을 재사용해 별도 개발 스택을 구성했다. 현재 CLI 설정 파일 형식은 `config.jsonc`다. 개발 설정과 데이터를 가상환경 밖과 Docker 볼륨에 각각 유지한다.
- 개발 게이트웨이와 PostgreSQL의 Docker 포트 및 Windows IPv4·IPv6 리스너를 대조했다. 공개 포트는 두 개이며 둘 다 `127.0.0.1`에 바인딩됐다. Auth·PostgREST·Storage는 그 게이트웨이 내부에 연결된다.
- 개발 컨테이너는 전용 브리지와 프로젝트·작업공간 라벨로 식별한다. `stop-dev`와 `start-dev`로 컨테이너 및 볼륨을 보존한다. 회귀 초기화가 개발 DB를 대상으로 지정하면 래퍼가 실행을 거부한다.
- 기본 `ai` 프로젝트의 컨테이너는 이전과 같은 이름으로 실행 중이었다. 이번 시작·중지·쓰기 명령의 대상은 개발 전용 및 회귀 전용 프로젝트였다. [로컬 개발 절차](development.md#학사-기록과-진단)

## B. DB 연결 및 지속성

- 루트 `.env`의 `STUDENT_SUPABASE_URL`을 개발 스택으로 변경했다. `STUDENT_SUPABASE_PUBLISHABLE_KEY`는 CLI의 최종 개발 값과 일치한다. 기존 값과 동일해 실제 값이 바뀐 변수는 URL 하나다. `STUDENT_API_ORIGIN`은 실제 FastAPI의 기본 포트 `8000`과 일치했고 `SOURCE_DATA_DIR`도 유지됐다. 이전 환경 파일은 Git 제외 경로 `.env.01-final-before-development`에 저장했다.
- 학생 API는 전용 URL과 publishable key를 사용한다. 브라우저는 FastAPI에 접근한다. `DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_SECRET_KEY` 및 Supabase의 `NEXT_PUBLIC_` 변수는 이 앱의 학사 연결에 사용하지 않는다. 관리 검증은 로컬 CLI가 반환한 관리자 권한으로만 실행했다. 웹 소스와 빌드 산출물에서 관리자 키 노출을 발견하지 않았다.
- Auth 설정 HTTP 200, 소유자의 학사 API 정상 조회, 비인증 학사 REST 거부를 확인했다. 학생 프로필·이력·업로드·인증 테이블 4개에 RLS가 적용됐다. `student-imports` 비공개 버킷과 교차 계정 접근 제한도 확인했다.
- 저장소 마이그레이션 14개가 개발 DB 이력과 일치했다. pgvector를 확인했다. 채택 A13과 같은 원본 SHA-256의 비공개 보존 행 1개와 규칙 묶음 19개가 있다. 재적재를 두 번 실행한 뒤에도 1개·19개였다. 개발 시드는 대학 및 지원 학기의 참조 행을 제공한다. 실제 개인 원본은 보호된 경로에서 읽기 전용으로 별도 검증했다.
- 전용 개발 DB를 보존 재시작했다. 전후에 학사 스키마, 14개 마이그레이션 이력, A13, 합성 계정의 로그인·프로필 및 비공개 Storage 파일의 바이트가 일치했다. 생성한 테스트 데이터 정리 후 Auth 사용자, 학생 프로필, 학생 수강기록, Storage 객체 카운트가 모두 0이었다.

## C. 실제 학사 원본 회귀

| 항목 | 결과 |
|---|---|
| 교양 소계 | 포탈 37.5학점, 독립 계산 37.5학점, 차이 0 |
| 전공 소계 | 포탈 12학점, 독립 계산 12학점, 차이 0 |
| 전체 취득 | 52.5학점 일치. 타 학과 과목의 원본 종별을 보존하고 일반선택으로 반영한다. |
| B02 학기별 신청·취득·GPA | 각 5/5 일치 |
| B02 누적 신청·취득·GPA | 3/3 일치 |
| B01 비교 51개 필드 | 일치 18, 불일치 0, 미검증 31, 해당 없음 2, 잠정 0 |

미검증 31개는 B02 대응 자료 없음 7개, 수강중 목록 부족 13개, 비교 정의 미확인 11개다. 확정 수강중 목록, 개인별 교양 영역 명세, RC·지정교양, 부족·잔여 표기 의미, 일부 편입·복수전공 규칙 및 이미지 OCR 개선을 보류했다. 학사 계산 엔진은 01-FIX의 I·J절 기준을 유지했다. [01-FIX 근거와 변경 이력](REMEDIATION_01_FIX_REPORT.md)

## D. 실제 개발 환경 E2E

`STUDENT_DEV_BROWSER=msedge`에서 `test_study_development_connection_and_browser`를 실행했다. 루트 `.env`의 대상과 키가 개발 스택의 상태값과 일치한 뒤 테스트를 진행했다. 최종 실행은 **1개 통과, 실패 0, 건너뜀 0**이다.

| 검증 범위 | 결과 |
|---|---|
| 기동·인증 | FastAPI `/health` 200, Next.js `/study` 200, 합성 계정 로그인 |
| 업로드·저장 | 합성 CSV 업로드, 파싱한 과목명 수정, 학사기록 확정, 중복 발견, 삭제·재업로드 |
| 진단·대조 | 학기별 GPA 4.0 및 누적학점·GPA 표시, 졸업 진단, 합성 PDF와 수동 포탈 비교, 과목별 산입 근거, 수강중 반영 토글 및 확인 필요 표시 |
| 권한 | 합성 A/B의 REST 교차 조회·수정·삭제 제한, 비인증 및 관리자 API 접근 제한, 개인 Storage 읽기·쓰기·목록·삭제 격리 |

## E. 전체 회귀 및 오류 조치

| 실행 | 결과 |
|---|---|
| `python -m pytest -q -r a --tb=short -k 'not development_connection_and_browser'` | 격리 DB·Edge·계획 통합의 **105개 통과**, 실패·건너뜀 0. 개발 E2E 한 건을 별도 실행했다. |
| `python -m scripts.local_supabase test-db` | 격리 DB pgTAP **57개 통과**, 4개 SQL 파일 |
| 변경 Python 파일 `ruff check` 및 `node --check scripts/local_supabase_docker.mjs` | 통과 |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build` | 모두 종료 코드 0 |
| `python -m scripts.verify_development_db` | 실제 개발 DB 보존·정리 검증 통과 |
| `scripts.verify_official_inputs.verify_academics` | 보호된 B01·B02에서 위 학사 회귀값 일치 |

- v3 실험 백엔드의 컨테이너 포트는 루프백에 열렸으나 별도 Windows 호스트 프록시가 전체 인터페이스에 열렸다. 초기 스택을 보존 정지했다. 전용 브리지 기본값을 지정한 일반 백엔드에서도 해당 Docker Desktop의 기본 포트 매핑이 전체 인터페이스에 남았다. 최종 구성은 개발 프로젝트와 볼륨을 확인한 뒤 게이트웨이·DB의 Docker `HostIp`를 명시했다. Docker 설정과 Windows 리스너를 다시 검사했고 개발 스택을 보존 재시작했다.
- 첫 개발 E2E에서 GPA 숫자 4.0의 표시 형식을 테스트 기대값과 맞췄다. 처음 재시작 직후에는 Storage 다운로드가 HTTP 502를 반환했다. Auth·Data API·Storage 준비 응답을 모두 확인한 뒤 재검증했다.
- 격리 회귀 스택은 검증 후 중지했다. 전용 개발 스택은 실행 상태다. 사용량 수치는 확인할 수 없었다.

## F. 후속 개발 준비

- 공통 개설과목은 `public.courses`·`public.course_sections`를 사용한다. 원본·출처와 중복 방지는 `private.portal_collection_snapshots`와 `private.catalog_observations`에 있고, 마이그레이션의 기본 키 및 수집 권한을 확인했다. 수집 적재 권한은 서비스 역할에 있고 학생 역할에는 없다.
- 정규화한 강의계획서용 독립 `syllabi` 테이블은 설계 문서에 있으며 현재 마이그레이션에는 없다. 공통정보 수집기의 활성 DB 쓰기 설정도 아직 없다. 보완 개발 02에서 조회 경로와 자료별 저장 경로를 연결할 수 있도록 전용 개발 DB는 준비했다. [데이터베이스 설계](DATABASE_DESIGN.md) · [수집 운영 기록](yonsei_collection_runbook.md)
- 01-FINAL 완료에 새 클라우드 프로젝트나 사용자 키 발급은 필요 없다. 보완 개발 02는 사용자 지시가 들어오면 시작한다. 이번에 연세포탈·에브리타임 실수집, 원격 변경, 원격 push 및 배포는 실행하지 않았다.
