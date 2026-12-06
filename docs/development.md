# 로컬 개발

Phase 02 개발 환경은 Node.js 26.7.0, npm 11, Python 3.12, uv 0.12.12를 사용했다. 의존성은 `apps/web/package-lock.json`과 `uv.lock`에서 재현한다.

프로젝트 루트에서 시작한다. PowerShell에서 npm 스크립트 실행이 제한된 환경은 예제의 `npm`을 `npm.cmd`로 실행한다. 이전 감사의 로컬 파일이 루트 `.venv`에 있는 Windows 환경은 `$env:UV_PROJECT_ENVIRONMENT = '.venv/dev'`를 먼저 설정해 개발 환경을 별도로 만든다.

```sh
npm --prefix apps/web ci --ignore-scripts --no-audit --no-fund
uv sync --locked --no-python-downloads
```

웹과 API는 서로 다른 터미널에서 시작한다.

```sh
npm --prefix apps/web run dev
uv run --locked uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

웹은 `http://127.0.0.1:3000`, API는 `http://127.0.0.1:8000`이다. 각 `/health`는 해당 프로세스 응답을 검사한다.

```sh
uv run --locked python scripts/check_health.py
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
uv run --locked ruff check apps/api scripts/check_health.py tests/test_api_health.py
uv run --locked pytest -q
```

로컬 초기 화면과 health 응답은 DB, API 키, 외부 수집 없이 실행된다. 이후 기능에 필요한 변수명은 `.env.example`을 참조하고 실제 값은 Git에서 제외되는 로컬 `.env`에만 둔다. 사용자의 기존 `.env`를 덮어쓰지 않는다. 이 단계의 API 테스트는 합성 입력과 로컬 프로세스를 검사한다.

CI는 잠금 파일로 설치한 뒤 웹 lint·타입·빌드와 Python lint·pytest를 수행한다. 수집기·DB 마이그레이션·모델 디렉터리는 후속 Phase에서 채운다.

## 학사 기록과 진단

Docker Desktop과 Supabase CLI 3.4.0을 사용한다. 아래 명령은 저장소 기준으로 실행한다. 전용 개발 설정은 `.local/supabase-dev`에 저장되고 PostgreSQL·Storage는 Docker 볼륨에 남는다. 마이그레이션은 저장소의 `supabase/migrations`를 사용한다.

~~~sh
uv run --locked python -m scripts.local_supabase start-dev
uv run --locked python -m scripts.local_supabase migrate-dev
uv run --locked python -m scripts.local_supabase seed-dev
uv run --locked python -m scripts.local_supabase connect-dev
~~~

`seed-dev`는 채택 A13 번들을 같은 해시로 재적재할 수 있다. `connect-dev`는 활성 개발 스택과 로컬 학사 REST를 확인한 뒤 `.env`의 학사 URL과 publishable key만 설정한다. 최초 원본은 Git에 포함되지 않는 `.env.01-final-before-development`에 보존한다.

웹과 API는 터미널을 나눠 실행한다.

~~~sh
uv run --locked python -m scripts.local_supabase serve-api
uv run --locked python -m scripts.local_supabase serve-web
~~~

`STUDENT_API_ORIGIN` 기본값은 `http://127.0.0.1:8000`이다. 웹은 `http://127.0.0.1:3000/study`에서 전용 개발 DB의 Auth 계정과 학사 프로필을 사용한다. 처음 방문하면 로그인 화면의 **회원가입**에서 계정을 만든다. 가입 API가 추가되기 전에 켠 FastAPI는 API 터미널에서 다시 기동해야 한다. `stop-dev`와 `start-dev`는 전용 컨테이너와 볼륨을 유지한다. 이 개발 스택의 중지·재개에는 위 스크립트를 사용한다.

UTF-8 CSV의 필수 열은 `term,course_code,course_name,credits,grade,status`다. 선택 열은 `category,attempt_no,rc,english`다. XLSX 단일 시트와 명시적 헤더가 있는 구분형 PDF 표도 같은 열을 쓴다. 확인된 연세포탈 B01/B02 PDF 양식은 별도 파서로 학점취득현황, 수강 이력 및 포탈 집계를 표시한다. 이미지는 확인 후 수동 입력 화면으로 연결한다. 사용자가 확정한 기록만 학사 이력에 반영되며 졸업 진단 후보는 검수 상태를 표시한다.

회귀 테스트는 `start-test`로 기동한 `.venv/phase03-stack`만 사용한다. `test-db`는 해당 스택에서 pgTAP을 실행한다. 아래는 PowerShell 예시다.

~~~powershell
uv run --locked python -m scripts.local_supabase start-test
$env:SUPABASE_HOME = (Resolve-Path .local/supabase-cli).Path
$env:STUDENT_TEST_STACK = '1'
$env:STUDENT_TEST_BROWSER = 'msedge'
uv run --locked pytest -q -k 'not development_connection_and_browser'
uv run --locked python -m scripts.local_supabase test-db
uv run --locked python -m scripts.local_supabase stop-test
~~~

실제 개발 환경에 대한 합성 브라우저 검증은 `STUDENT_DEV_BROWSER=msedge`에서 `tests/test_study_browser.py::test_study_development_connection_and_browser`를 명시해 실행한다. 전용 개발 DB를 재시작하여 보존을 확인하는 명령은 `python -m scripts.verify_development_db`다. 두 검증은 각각 생성한 합성 데이터만 제거한다.

로드맵·시간표·마일리지 시나리오의 OR-Tools는 `uv sync --locked`로 설치한다. 기존 `--group planning` 명령도 계속 사용할 수 있다. 격리 계정 테스트에 최적화 API를 포함하려면 `STUDENT_TEST_PLANNING=1`도 지정한다. 사용자가 입력한 시나리오 결과에는 적용 범위와 검증 상태가 표시된다.

## 공식 과목 조회

전용 개발 DB에 이미 확보한 포탈 스냅샷과 A01·H 자료를 통합한다. `--expected-sections`는 실제로 검수한 공식 분반의 고유 키 수다. 대상과 입력 범위를 확인한 뒤 실행한다.

~~~powershell
python -m scripts.local_supabase migrate-dev
python -m scripts.integrate_yonsei_catalogue --expected-sections 590
python -m scripts.verify_integrated_catalogue
~~~

기존 웹의 `/catalogue`에서 학기·캠퍼스·과목명·학정번호·교수명 필터 및 폐강 이력을 조회한다. 응답은 `data`와 `request_id`를 반환한다.

| API | 계약 |
|---|---|
| `GET /v1/catalog/courses` | 공식 과목 정체성 검색. `q`는 코드·현재 제목·과거 제목·영문명에 적용한다. `term`·`campus`·`professor` 조건은 같은 분반에서 만족해야 한다. `department`, `credits`, `level`, `limit`(최대 200), `offset`을 지원한다. |
| `GET /v1/catalog/sections` | 동일 검색 필터로 학기별 분반·실습과 시간·강의실·교수·출처·정원·계획서 상태를 확인한다. 기본은 최신 확인 개설분이다. `history=true`는 폐강 및 재검수 상태를 포함한다. |
| `GET /v1/catalog/courses/{code}` | 과목 한 건과 분반 이력 목록. 선택적 `term`, `limit`, `offset`, `cohort`, `route`를 지원한다. A13 기여 조회는 선택 범위에서 확인된 분반을 기준으로 한 한 과목 가정이다. 개인의 잔여 요건·총학점 판정은 기존 인증된 졸업 진단 API를 사용한다. |

최신 확보 학기, 현재 학기와 수강신청 가능 기간은 개별 필드다. 수강 후보에서 사용할 공개 조건은 `eligible_for_selection`이다. 입학 유형·학번에 따른 수강 자격과 시간 충돌은 후속 도구에서 따로 판정한다. 계획서의 링크·검수 상태·버전과 포탈 교시를 제공한다. 일반 교시는 연세대 안내에 따라 시각으로 변환한다. 동영상 편람 교시와 미편성 시간의 실제 접속 시각은 확인 필요다. 여러 강의실은 해당 포탈 표시를 보존하고 시간대별 방·캠퍼스 배치를 추정하지 않는다. [공식 교시 안내](https://universitycollege.yonsei.ac.kr/uc/notice/student-notice.do?articleNo=11936&attachNo=12036&mode=download#page=49)

후속 05는 과목 상세와 기존 A13 진단 계약을, 06은 분반·실습 키 및 `meeting_blocks`를 사용한다. 07–09의 후기 및 학습 입력은 데이터 이용 범위와 검수된 매핑을 확인한 뒤 기존 비공개 감사 계약에서 가져온다. 10–13의 정원·신청 조회에서는 역사적 분반 정원과 물리적 방 관측을 구분한다. 방 관측과 원본 스냅샷은 서비스 역할 전용인 `private.yonsei_section_room_candidates` 및 `private.yonsei_section_sources`를 사용한다. 학생 API에는 공식 공개 공통값·검수 상태만 반환하며 보호된 후기 집계를 읽지 않는다. [결과 및 범위](REMEDIATION_04_REPORT.md)

## 개인별 수강 로드맵

`/study`의 인증된 학생 프로필에서 로드맵을 사용한다. 과목 정체성과 공식 분반 이력은 `/catalogue/{code}`로 연결한다. 서버는 소유자가 확인한 학생 이력을 읽고 A13 진단 및 공식 개설 공통 API를 조회한다. 원본 B01/B02의 보호된 개발 검증은 `python -m scripts.verify_personal_roadmap`으로 실행한다. 합성 계정과 실제 공통 카탈로그를 연결한 브라우저 검증은 `ROADMAP_BROWSER=msedge`로 `tests/test_roadmap_browser.py`를 실행한다. 저장 마이그레이션은 기존 `migrate-dev` 절차를 따른다.

API 기본 경로는 `/v1/student/profiles/{profile_id}/roadmaps`다. 모든 호출에 기존 학생 Bearer 토큰을 사용한다.

| 메서드·경로 | 계약 |
|---|---|
| `GET /current` | 기존 확정학적 기반 학점·GPA 및 졸업요건. `route`와 `include_in_progress`를 선택할 수 있다. |
| `POST /preview` | 현재 분석과 최대 3개 과목×학기 대안. `target_term`, `terms`의 학기별 상한·희망량·재학 모드 및 희망·필수·제외·캠퍼스 조건을 사용한다. 변경 조건 재계산은 같은 호출을 사용한다. |
| `POST /` | 미리보기에서 선택한 `plan_id`, 기존 `settings`, `confirmation=true`로 저장한다. 서버 재계산에서 선택이 일치하지 않으면 409를 반환한다. |
| `GET /` | 소유자의 저장 계획과 `needs_revalidation` 사유. 한 요청에 최근 30건을 반환한다. |
| `POST /{saved_id}/revalidate` | 기존 과목·학기 배치를 최신 자격·상한·개설·A13로 검증한다. 이전 계획 보존과 수정 후 신규 저장을 지원한다. |
| `DELETE /{saved_id}` | 소유자가 선택한 저장 계획 삭제. |

`portal_pending_total`은 B01 수강중 합계 또는 사용자 확인값이다. 확인된 개별 과목만 요건의 예상량을 계산한다. 선택한 교환·휴학·계절학기는 구분하며 승인된 교환/계절 과목 근거가 없는 상태에서는 해당 학기에 수강과목을 배정하지 않는다. `CONDITIONAL_PLAN`은 이수 가정에 대한 A13 충족 판정, `PARTIAL_PLAN`은 미배정·미확인 요건이 남은 배치다. `INFEASIBLE`은 입력 조건에서 입증한 충돌이며 `INDETERMINATE`는 근거 또는 해 확인 대기다.

### 보완 개발 06 데이터 계약

선택 대안의 `terms[]`에는 `term`, `maximum`, 기존 수강을 반영한 `effective`, `desired`, `mode`가 있다. `settings`에는 하드 희망·제외 및 선호 캠퍼스와 학기 조건을 보존한다. `courses[]`의 `code`, `credits`, `requirements`, `offering`, `section_ids`, `required_prerequisites` 및 `reason`을 다음 단계에서 사용한다. 요건의 공식 선택 과목과 대체 가능성은 독립 진단 트리의 `conditions`와 `needed_courses`를 조회한다. 후속 분반 후보 조회는 `CONFIRMED` 과목의 학기·학정번호와 `section_ids`에 대해 최신 `GET /v1/catalog/sections`의 `eligible_for_selection`을 재확인한다. 미공개 학기의 전망에는 확정 분반이 없다. `unassigned` 슬롯에는 학정번호나 분반 키가 없다. 실제 시간·시험·캠퍼스 이동 충돌은 06에서 검증한다.

## 개인 시간표

`/study`에서 공식 분반을 직접 선택하거나 로드맵의 정규학기를 불러온다. API 기본 경로는 `/v1/student/profiles/{profile_id}/timetables`다. 기존 학생 Bearer 인증을 사용한다.

| 메서드·경로 | 계약 |
|---|---|
| `GET /candidates?term=2026-2` | 공식 학기 범위, 관측 분반, 실습 키, 정규화한 시각·교시, 캠퍼스·강의실·교수, 계획서 시험 정보와 출처를 반환한다. 공식 폐강은 조회에서 보존하며 선택에서 제외한다. |
| `POST /preview` | 목표 `term`과 `PersonalTimetableRequest`를 받는다. 직접 선택 또는 `roadmap_id`·`draft_roadmap` 중 하나를 사용한다. `fixed_sections`를 고정하고 `previous_sections` 대비 변경을 반환한다. 최대 3개가 서로 다른 분반 조합을 제시한다. |
| `POST /validate` | `settings`, `section_ids`의 정확한 분반 조합을 학사 규정·시간 조건으로 독립 검증한다. 충돌은 분반 UUID, 요일, 시각과 확인한 시험 날짜를 반환한다. |
| `GET /`, `POST /` | 최근 30개와 재검증 사유를 조회한다. 저장에는 `settings`, `section_ids`, `input_version`, `confirmation=true`가 필요하다. 이전 저장본의 개정은 선택적 `supersedes_id`로 연결한다. 자료 지문 변경은 409다. |
| `POST /{saved_id}/revalidate`, `DELETE /{saved_id}` | 저장 분반을 최신 자료로 검증하거나 선택한 버전을 삭제한다. 검증 실패 시 기존 고정 조건으로 대안을 탐색한다. 원래 버전은 명시적으로 삭제할 수 있다. |

하드 제약은 필수 과목, 고정·제외 분반, 최소·최대 학점, 허용 시간, 불가 시간, 필수 공강, 확정 충돌 및 적용 가능한 학사 규정이다. 소프트 조건은 목표 학점, 인정 목표, 선호 교수·과목·분반·캠퍼스·시간, 공강, 연강, 점심이다. `minimum`, `maximum`, `target`은 정확한 소수 값으로 받는다. 시간은 KST의 자정부터 경과한 분이다. 요일은 월요일 0부터 일요일 6이다. `travel_minutes`는 사용자 가정이다. `allow_unverified_schedule`을 명시한 경우 시간 미정 후보는 조건부로만 반환한다.

`VERIFIED_TIMETABLE`, `CONDITIONAL_TIMETABLE`, `PARTIAL_TIMETABLE`, `INFEASIBLE`, `INDETERMINATE`, `AWAITING_OFFICIAL_CATALOGUE`를 구분한다. 응답에 솔버 단계·검증 상태·위반·확인 필요·대안의 비교 지표·데이터 버전이 있다. `section_ids` 입력은 최대 24개, 최적화의 실제 유효 후보는 최대 200개다. 규칙 정의와 입력 스키마는 FastAPI OpenAPI가 제공한다.

~~~powershell
python -m scripts.local_supabase migrate-test
python -m scripts.local_supabase test-db
python -m scripts.local_supabase migrate-dev
python -m scripts.verify_personal_timetable
$env:TIMETABLE_BROWSER = 'msedge'
pytest -q tests/test_personal_timetable.py tests/test_timetable_browser.py
~~~

### 후속 공통 계약

- 07은 안정적인 `section.id`와 학기·캠퍼스·분반·실습 키를 사용한다. `review_score`는 선택적으로 불러온 승인 평가 또는 미확인 상태다. 기존 매칭·활용 자격은 D58·D59를 따른다.
- 09·14의 챗봇과 Agent는 위 구조화된 입력과 독립 검증을 사용한다. 시간·분반·수강 가능성은 공식 자료와 응답 상태를 근거로 답한다.
- 10–13은 동일 분반 키로 정원·증원·신청·마일리지 관측을 연결한다. 시간표 적합성, 과거 공통 정원, 물리 수용 인원, 실제 신청 성공 가능성을 개별 값으로 사용한다. `official_registration_status`와 `registration_success`는 자료가 확인될 때 채운다. 시간표 제약은 같은 `validate_timetable`을 호출한다.

## 개인 강의 추천

`/study`에서 4개 가중치를 바꾸고 추천 결과를 다시 계산하거나 설정을 저장할 수 있다. 합계 대신 비율로 정규화한다. 기존 40/30/20/10이 기본값이다. `/catalogue/{code}`는 현재 이용 가능한 검증 평가와 공식 분반의 운영 정보를 제공한다.

| 메서드·경로 | 계약 |
|---|---|
| `GET /v1/catalog/courses/{code}/reviews?term=2026-2` | 공개 가능한 과목 및 분반 지표. 선택적 `instructor`로 검수된 과목·교수 평가를 조회한다. |
| `GET /v1/student/profiles/{profile_id}/recommendations/weights` | 로그인 소유자의 가중치, 적용 비중과 프리셋을 반환한다. |
| `PUT /v1/student/profiles/{profile_id}/recommendations/weights` | 네 가중치를 저장한다. 0만 있는 입력, 음수 및 비유한 값은 거부한다. |
| `POST /v1/student/profiles/{profile_id}/recommendations/rank` | 시간표 `settings`, 임시 `weights`, 선택적 `codes`와 `existing_sections`를 받는다. 공식 분반과 학사 제약을 확인하고 적용 가중치·순위·근거·제외 사유를 반환한다. |

로드맵·시간표의 `review_priority=true`는 저장된 설정 또는 요청의 `review_weights`를 보조 목표에 적용한다. 과목 로드맵은 과목 단위만 사용한다. 실제 시간표에서 승인 평가와 단일 교수 또는 분반이 검증된 경우 더 구체적인 관측을 적용한다. 선택 후 기존 독립 검증을 수행한다. `teamwork_policy`는 `any`, `exclude_confirmed`, `verified_none`이며 해당 학기의 공식 운영 근거를 사용한다.

공통 평가는 `review-evidence-v2` 정책을 적용한다. 확인 지표의 점수, 가중 기여, 시각, `coverage`, `possible_range`, 최근성, 표본·ESS, 원본 척도, 대상과 근거 수준을 제공한다. 종합 점수는 선택한 가중치의 전체 항목이 관측됐을 때 제공한다. 조건부 관측 점수와 정렬에 사용하는 하한을 구분한다. 평가 가능 여부 및 공식 학사 제약은 독립적이다.

### 보완 개발 08·09·14 계약

08의 라벨 한 건은 보호된 `review_key`와 근거 구간, 복수 주제, 주제별 방향, 팀플·과제의 존재와 부담, 시험 부담, 관대함, 강의 스타일, 모델 신뢰도, 검수 상태, 모델·데이터 버전 및 권한을 포함할 수 있다. 미언급은 UNKNOWN이다. 레거시 1,000개 라벨은 `legacy_unverified` 근거다. 같은 후기의 여러 근거는 지표당 최대 한 표본으로 합의한다. 공개 제공 계약으로 넘어가는 단위는 검증된 숫자 집계다.

09·14의 RAG·Agent는 공식 카탈로그, 추천 근거, 소유자 가중치, 로드맵·시간표 API를 호출한다. 한 번의 자연어 선호는 `weights` 임시값으로 전달할 수 있다. 저장은 사용자가 요청해 `PUT /weights`를 호출한 경우에만 반영한다. [실제 자료 및 제한](REMEDIATION_07_REPORT.md)

## 후기 분류 로컬 학습

Python 3.12의 기존 `.venv/dev`에만 설치한다. 검증 조합은 scikit-learn 1.7.2, NumPy 2.5.5, SciPy 1.18.1, PyTorch 2.9.1+cpu, Transformers 4.57.3, safetensors 0.6.2, SentencePiece 0.2.1, psutil 7.2.2다. CPU PyTorch는 공식 CPU wheel을 사용한다. 패키지와 모델 준비 단계에서 실제 후기를 전송하지 않는다. 운영 의존성과 컨테이너는 기존 구성을 유지한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
uv pip install --python $python --index-url https://download.pytorch.org/whl/cpu 'torch==2.9.1+cpu'
uv pip install --python $python 'numpy==2.5.5' 'scipy==1.18.1' 'scikit-learn==1.7.2' 'transformers==4.57.3' 'safetensors==0.6.2' 'sentencepiece==0.2.1' 'psutil==7.2.2'
& $python -m scripts.verify_review_classification
& $python -m scripts.review_classifier train --model linear --output artifacts/private/08-linear
& $python -m scripts.review_classifier train --model kobert --output artifacts/private/08-bert
& $python -m scripts.review_classifier train --model klue-roberta --output artifacts/private/08-roberta
& $python -m scripts.review_classifier train --model linear --split time --output artifacts/private/08-time
& $python -m scripts.review_classifier train --model linear --split course --output artifacts/private/08-course
& $python -m scripts.review_classifier queue --output artifacts/private/08-queue.json
& $python -m scripts.review_classifier infer --bundle artifacts/private/08-linear --output artifacts/private/08-inference.sqlite
& $python -m pytest -q tests/test_review_classifier.py tests/test_review_pipeline.py tests/test_review_recommendations.py
~~~

기본 입력은 합성이다. Transformer 기본 실행은 작은 무작위 초기화 BERT·RoBERTa를 사용한다. 권리 근거가 있는 검수 자료는 `--dataset`, 해시와 목적이 일치하는 `--grant`, 로컬 사전학습 Transformer는 `--encoder`로 지정한다. 실제 사전학습 실행에는 승인된 로컬 safetensors와 호환 토크나이저가 필요하다. `--resume`은 같은 합성 데이터와 분할의 기존 가중치를 초기값으로 사용한다. 최적화 상태를 새로 시작한다. 실행 폴더는 새 경로를 사용한다.

### 08-FINAL 실험 재현

공식 배포 리비전·해시와 인코더 구성은 [모델 카드](review_model_card.md#08-final-공식-인코더-및-이용-범위)에서 확인한다. 다음 명령은 합성 자료를 사용한다. benchmark는 출력 디렉터리가 새 경로여야 하며 기존 번들은 비교 명령에서 다시 사용한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_OFFLINE = '1'
$root = 'artifacts/private/rem08-final-20261204'
& $python -m scripts.benchmark_review_final linear --size 128 --output "$root/models/linear-128"
& $python -m scripts.benchmark_review_final kobert --size 128 --encoder "$root/encoders/kobert" --output "$root/models/kobert-frozen-128"
& $python -m scripts.benchmark_review_final klue-roberta --size 128 --encoder "$root/encoders/klue-roberta" --output "$root/models/klue-roberta-frozen-128"
& $python -m scripts.evaluate_review_final --models "$root/models" --output "$root/comparison.json"
~~~

선형 학습에 `--size 500`, `1000`, `3000`, `5000`을 각각 실행한다. `--split time`과 `--split course`는 500문장 비교에 사용한다. 같은 파일명으로 수치가 준비되면 `scripts.plot_review_final --output-dir $root`로 합성 실험 그래프를 만든다. 사전학습 모델의 `--full --size 64`는 전체 미세조정 CPU 파일럿이다.

`scripts.review_classifier train`의 `--frozen-split`은 기존 데이터셋 해시와 분할을 대조한다. Transformer의 `--checkpoint`는 완료한 에포크의 모델·최적화·학습률 단계·난수 상태를 보호 경로에 저장한다. 같은 자료·분할·설정·인코더·토크나이저에서 새 결과 경로를 지정하고 `--resume-epoch`로 재개한다. `epochs`는 완료한 단계 이상이어야 한다. 체크포인트는 로컬에서 자신이 생성한 파일만 사용한다.

### 보완 개발 08의 추천·RAG 인터페이스

- `review_estimates`는 모델과 자료 버전, 과목, 학기, 후기 그룹, 지표로 묶는다. 같은 후기의 여러 문장은 지표당 한 번 반영한다. 명시적 부재만 부담 없음 후보로 사용할 수 있다. `preview_estimated_score`는 Phase 07의 점수 계산기로 로컬 미리보기를 만들며 `service_available=false`를 반환한다.
- `rag_reference`는 보호된 후기·문장 참조, 과목 코드, 학기, 모델·자료 버전, 분류 및 근거 위치를 반환한다. 검증된 공식 과목·교수·분반 ID는 현재 비어 있다. 향후 소비자는 제공 범위와 공식 매칭 근거를 조회 시점에 확인한다. [라벨 및 권한 계약](REVIEW_LABELING.md)

## 공식 학사자료 검색과 학사 상담

`POST /v1/agent/chat`은 기존 학생 API 인증을 사용한다. 입력은 `message`, 선택 `profile_id`, `context`, `session_id`, `fixed_sections`다. 응답의 `answer_status`, `model_mode`, `llm_called`, `citations`, `tool_calls`, `result`, `uncertainties`, `context`는 화면과 후속 도구 계약이다. 이전 컨텍스트는 세션 또는 같은 브라우저에서만 전달한다. `GET /v1/agent/status`는 생성형 모델 상태를 표시한다. `/v1/agent/sessions`는 선택적 조건 저장, 목록·조회·삭제를 지원한다.

공식 출처는 `intfloat/multilingual-e5-small`을 `artifacts/private/rem09-model/e5-small`에 놓고 실행한다. `ACADEMIC_EMBEDDING_DIR`은 SHA-256이 동일한 로컬 사본을 가리킬 수 있다. 모델 파일이 없으면 어휘 검색을 수행한다. DB 및 E2E는 기존 Supabase와 Edge 환경을 사용한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
& $python -m scripts.local_supabase migrate-test
& $python -m scripts.local_supabase test-db
& $python -m scripts.local_supabase migrate-dev
& $python -m scripts.index_official_knowledge --index
& $python -m scripts.evaluate_official_knowledge
$env:ACADEMIC_CHAT_DEV_TEST = '1'
$env:ACADEMIC_CHAT_BROWSER = 'msedge'
& $python -m pytest -q tests/test_academic_chat.py tests/test_academic_chat_browser.py
~~~

Phase 14는 현재 `search_academic_knowledge`, `get_student_snapshot`, `audit_graduation`, `search_courses`, `rank_courses`, `generate_roadmap`, `generate_timetable`의 읽기·미리보기 및 응답 상태를 재사용한다. 10~13의 정원·증원·신입생·마일리지 배분은 구현된 뒤 권한·학기·정원 종류를 포함한 도구로 연결한다. 학생별 도구는 소유자 인증을 적용한다. [09 결과](REMEDIATION_09_REPORT.md)

## 강의실 수용 및 수강정원 근거

- `GET /v1/catalog/rooms?q=상본&campus=sinchon`은 캠퍼스별 방 표기와 H 관측 범위를 제공한다.
- `GET /v1/catalog/sections/{section_id}/capacity`는 정확한 학기·캠퍼스·분반·실습의 공식 정원, 공식 신청 수요, 방 후보, 변경 이력을 제공한다.
- `GET /v1/catalog/courses/{code}/capacity?term=2025-2`는 분반별 근거와 별도로 적용 대상이 식별된 공지를 반환한다. 군강좌 공지는 정규 분반과 결합하지 않는다.
- 11·12는 위 분반 키와 검증된 공식 관측을 재사용한다. 13에서 신청 요건·마일리지와 점수를 연결할 때는 과거 신청 분포와 배정 하한을 구분한다. 14는 읽기 도구 `get_section_capacity`를 사용한다. 모든 단계는 폐강·미확인 상태를 유지한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
& $python -m scripts.local_supabase migrate-test
& $python -m scripts.local_supabase test-db
& $python -m scripts.local_supabase migrate-dev
& $python -m scripts.verify_capacity_evidence
~~~

공개 UIC First 첨부 XLSX는 출처 URL과 해시를 확인해 로컬에 저장한다. `python -m scripts.import_uic_quota_notice <XLSX> --apply`는 확인된 2026-2 파일 형식을 전용 개발 DB에 적재한다. 공지일과 다운로드 관측 시각을 보존한다. [출처 및 적용 범위](REMEDIATION_10_REPORT.md)

## 공식 과거 마일리지

정상 게스트 편람의 분반 행에서 마일리지 아이콘을 연다. 출력 체크포인트는 `artifacts/private`에 둔다. 동일 명령 재실행 시 수집 완료·폐강·해당 관측에서 공식 미제공이 확인된 항목을 건너뛴다. `--mileage-course`, `--mileage-section`, `--mileage-limit`으로 실제 조회를 좁힐 수 있다. `--also-international`은 신촌 이후 국제캠퍼스를 조회한다. 코드가 집계 분반과 정확히 일치하지 않는 경우 요청을 전송하지 않고 해당 상태를 기록한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
$env:ENABLE_YONSEI_COLLECTION = '1'
$env:ENABLE_LIVE_COLLECTION = '1'
& $python -m collectors.yonsei.live_pilot --approval-record D26 --headed --term 2025-2 --also-international --max-requests 320 --mileage-batch artifacts/private/mileage.json
& $python -m scripts.import_mileage_batch artifacts/private/mileage.json --inventory artifacts/private/mileage-targets.json
& $python -m scripts.import_mileage_batch artifacts/private/mileage.json --apply
~~~

적재 명령은 전용 로컬 개발 DB의 기존 분반 키·운영 상태를 확인한다. 격리 DB 마이그레이션 검증 후 `migrate-dev`를 실행한다. 공개 API, 정원·증원과의 결합, 보완 12~14 입력은 [마일리지 계약](MILEAGE_API.md)에 기록했다.

## 1학년 신청 전략

`/study`에서 *신입생·1학년 수강신청 전략*을 열어 학기·진급학년·의도한 학점·과목·공강과 캠퍼스를 입력한다. 프로젝트 계정에 학사 프로필이 없으면 입학 연도와 학부 유형으로 초기 미리보기를 계산한다. 성공·실패·자동배정을 표시하고 재계산으로 조건을 검증한다. 기존 로드맵과 연계할 수 있다. [API 계약](FRESHMAN_STRATEGY_API.md)

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
& $python -m pytest -q tests/test_freshman_strategy.py
$env:TIMETABLE_BROWSER = 'msedge'
& $python -m pytest -q tests/test_timetable_browser.py
~~~

## 재학생 마일리지 배분

`/study`에서 **재학생 마일리지 배분**을 열고 대상 학기, 진급학년, 소속, 학점 범위, 과목과 필수·선호 시간표 조건을 입력한다. 기존 시간표 충돌 검사와 필수·대체 과목 모형은 공동 최적화에서도 같은 구현을 사용한다. 최대 사용량 및 남은 점수의 증명 범위, 과거 경쟁·상대 평균과 학기, 전략별 대안을 확인한다. 사용자 확인 후 저장하며, 확정·실패 표시로 대체 시간표를 계산한다. [공동 최적화와 재현](MILEAGE_JOINT_OPTIMIZATION.md)

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
$env:SUPABASE_HOME = (Resolve-Path .local/supabase-cli).Path
& $python -m scripts.local_supabase migrate-test
& $python -m scripts.local_supabase test-db
& $python -m pytest -q tests/test_mileage_strategy.py tests/test_mileage_joint.py tests/test_personal_timetable.py
$env:TIMETABLE_BROWSER = 'msedge'
& $python -m pytest -q tests/test_timetable_browser.py
~~~

격리 테스트를 통과한 경우 `migrate-dev`로 전용 로컬 DB의 기존 볼륨을 유지하며 적용한다. 기존 개발 서버는 유지하고 Edge 자동 회귀는 별도 포트를 쓴다. [API와 후속 연동](MILEAGE_STRATEGY_API.md)

## 통합 학사 도우미

전용 로컬 DB가 실행 중인 상태에서 기존 Python 개발 환경으로 다음 검증을 실행한다. Edge는 웹 빌드를 독립 포트에 실행한다. BASIC과 모의 Provider에 외부 키가 필요하지 않다.

~~~powershell
$env:ACADEMIC_CHAT_DEV_TEST = '1'
$env:ACADEMIC_CHAT_BROWSER = 'msedge'
& $python -m pytest -q tests/test_integrated_agent.py tests/test_academic_chat.py tests/test_academic_chat_browser.py
& $python -m scripts.evaluate_integrated_agent
& $python -m scripts.benchmark_integrated_agent
~~~

[API·Provider·보안·보완 15 UI 계약](INTEGRATED_AGENT_API.md)

## 학사관리 화면 검증

`/study#study-overview`에서 기존 프로젝트 계정으로 들어가고, `/catalogue`에서 공식 자료를 확인한다. 기존 웹·API 주소가 사용 중이면 테스트는 별도 루프백 포트에서 진행한다. 전용 개발 DB는 기존 상태로 유지한다.

~~~powershell
$env:ACADEMIC_CHAT_DEV_TEST = '1'
$env:ACADEMIC_CHAT_BROWSER = 'msedge'
& $python -m pytest -q tests/test_academic_chat.py tests/test_academic_chat_browser.py
~~~

브라우저 검증은 일회용 합성 계정을 사용한다. 프로필 초기화, 등록 확인, 목표 GPA, 데이터 격리, 확정 전 저장 여부, 모바일 메뉴와 분반 비교를 기존 흐름과 함께 확인한다. [화면 설계와 보완 16 계약](WORKSPACE_UI.md)

## 보완 16 개인 설정과 신입생 저장

`migrate-test`와 `test-db`로 먼저 검증한 뒤, `migrate-dev`로 전용 로컬 볼륨에 두 마이그레이션을 적용한다. 현재 백엔드에서 새 경로가 조회되면 계속 사용한다. 구 버전 백엔드를 실행 중이면 해당 PowerShell에서 Ctrl+C를 누른 후 `python -m scripts.local_supabase serve-api`로 다시 시작한다. 개발 API는 8000, 웹은 3000 포트를 사용한다. 브라우저 회귀는 별도 포트에서 진행한다. [통합·보안·성능 및 복원 검증](REMEDIATION_16_VERIFICATION.md)

## 로컬 Ollama Agent

기본 BASIC은 Ollama 없이 실행한다. 로컬 모델을 시험할 때 기존 11434의 설치 모델과 검증한 리비전을 사용하고 API PowerShell에서만 모드를 설정한다. 환경변수 예제와 실행 명령은 [로컬 모델 운영 문서](LOCAL_LLM_PROVIDER.md)를 참고한다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
& $python -m scripts.verify_local_agent --freeze --output artifacts/private/rem14-final/frozen.json
& $python -m scripts.verify_local_agent --output artifacts/private/rem14-final/basic.json
$env:LLM_MODE = 'HYBRID'
& $python -m scripts.verify_local_agent --live --sample-per-group 4 --output artifacts/private/rem14-final/hybrid.json
~~~

비교는 기존 전용 로컬 DB의 공식 자료와 일회용 합성 사용자를 사용한다. `REM14_LOCAL_LLM_BROWSER=1`, `ACADEMIC_CHAT_BROWSER=msedge`를 설정하면 실제 HYBRID 표시와 공식 근거를 Edge에서 함께 확인한다. [실측](REMEDIATION_14_FINAL_REPORT.md)
