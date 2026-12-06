# 데이터베이스 설계서 — PostgreSQL / Supabase / pgvector

v1.0 | 논리 설계 및 마이그레이션 명세. 실행 SQL은 Phase 03에서 버전 고정 후 생성·검증한다.

## 1. 공통 규약

PK는 `uuid` (기본 `gen_random_uuid()`), FK는 대상 테이블 PK 참조, 날짜는 `timestamptz` UTC, 학기/입학연도는 서울 기준 별도 필드. 학점 `numeric(6,2)` 또는 동등한 정확한 표현, 평점 `numeric(4,2)`, 정수 정원 및 마일리지, 점수 `numeric(5,2)` (0~100), 비율 `numeric(7,6)` (0~1). NULL=미확인, 0=관측된 0; 의미 혼용 금지. 모든 변경 가능 테이블 `created_at`, `updated_at`, 수집값 `observed_at`, `ingested_at`, `source_id`, `validation_status`; 파생값 `algorithm_version`, `input_snapshot_hash`. 소스 ID FK 및 근거 locator(JSON: 페이지/시트/셀/URL/스냅샷) 보존. 출처 신뢰도(official, portal_snapshot, student_review, community_claim, inferred, synthetic)와 검증 상태(pending, verified, conflict, rejected, stale)를 분리한다. 실제 사용자별 ID는 `auth.users.id` 연결, 전체 학번/성명은 기본 미저장.

## 2. 핵심 ER 관계

```mermaid
erDiagram
  UNIVERSITIES ||--o{ CAMPUSES : has
  UNIVERSITIES ||--o{ DEPARTMENTS : has
  UNIVERSITIES ||--o{ COURSES : has
  UNIVERSITIES ||--o{ TERMS : has
  COURSES ||--o{ COURSE_SECTIONS : offers
  TERMS ||--o{ COURSE_SECTIONS : opens
  COURSE_SECTIONS ||--o{ SECTION_INSTRUCTORS : taught_by
  INSTRUCTORS ||--o{ SECTION_INSTRUCTORS : teaches
  COURSE_SECTIONS ||--o{ SYLLABI : versions
  COURSE_SECTIONS ||--o{ COURSE_SCHEDULES : meets
  COURSE_SECTIONS ||--o{ CAPACITY_HISTORY : changes
  COURSE_SECTIONS ||--o{ TIMETABLE_DEMAND : observed
  COURSE_SECTIONS ||--o{ MILEAGE_HISTORY : history
  MILEAGE_HISTORY ||--o{ MILEAGE_OUTCOME_STATS : aggregates
  DEPARTMENTS ||--o{ GRADUATION_RULES : defines
  GRADUATION_RULES ||--o{ REQUIREMENT_GROUPS : contains
  REQUIREMENT_GROUPS ||--o{ REQUIREMENT_ITEMS : contains
  STUDENT_PROFILES ||--o{ STUDENT_RECORDS : owns
  STUDENT_PROFILES ||--o{ CREDIT_AUDITS : owns
  STUDENT_PROFILES ||--o{ ACADEMIC_ROADMAPS : owns
  COURSES ||--o{ REVIEW_SUMMARIES : evaluated
  COURSES ||--o{ LECTURE_REVIEWS : evaluated
  LECTURE_REVIEWS ||--o{ REVIEW_LABELS : analyzed
```

대학 간 FK 혼입 방지를 위해 주요 테이블 `university_id` 검증(복합 FK 또는 트랜잭션 검증), 캠퍼스별 코드가 중복된다면 catalog namespace 명시. 코스, 분반, 교수별 평가의 단위를 구별한다.

## 3. 테이블 사전

표에서 `*`는 필수(미확인 값 허용 필드 제외), `UQ`는 unique, `FK`는 foreign key. 공통 필드는 위 규약을 적용한다. 실제 물리 스키마에서는 FK 및 NOT NULL을 명시하고 스냅샷 데이터 수정은 새 버전으로 처리한다.

### 3.1 출처·기관·수집

| 테이블 | 필드 및 키 | 제약 / 용도 |
|---|---|---|
| universities | id, code*, name*, country*, timezone* | UQ(code), 서울/타대 확장 |
| campuses | id, university_id FK*, code*, name* | UQ(university_id,code) |
| departments | id, university_id FK*, code*, name*, parent_id FK nullable | UQ(university_id,code), 학부/전공 구별 |
| terms | id, university_id FK*, year*, semester_code*, ordinal nullable, starts_on, ends_on, status* | UQ(university_id,year,semester_code), 정규/계절 구분 |
| data_sources | id, source_type*, title*, uri_or_local_ref*, checksum, version, published_on, effective_from/to, permission_scope jsonb, evidence_status* | 자료 원본/수집 스냅샷 메타, 공개 여부 및 보존 정책 |
| collection_permissions | id, provider*, allowed_scopes jsonb*, status*, approved_at, expires_at, evidence_ref, reviewer | 자동수집/원문/AI 전송/학습/재배포 각각 구분 |
| collection_logs | id, provider*, module*, started_at*, ended_at, status*, requested_count, saved_count, error_code, sanitized_detail, permission_id FK | 개인 데이터/원문/쿠키 로그 금지 |
| import_batches | id, source_id FK*, importer_version*, status*, row_counts jsonb, checksum*, report_ref | UQ(source_id,checksum,importer_version), 재수집/재파싱 멱등성 |
| validation_issues | id, source_id FK, entity_type*, entity_id, issue_code*, severity*, status*, safe_detail, resolved_by, resolved_at | 상충/누락/매칭 수동 검토 |

### 3.2 공식 교육과정 및 규칙

| 테이블 | 필드 및 키 | 제약 / 용도 |
|---|---|---|
| courses | id, university_id FK*, catalog_namespace*, course_code*, name_ko*, name_en, credits, level, description, department_id FK, active_from/to | UQ(university_id,namespace,course_code), 개설 분반과 분리 |
| course_aliases | id, course_id FK*, alias*, alias_kind*, effective_from/to, equivalent_group_id | 이름 변경과 동일교과목 인정 관계는 별도 유형; 동일 명칭만으로 인정 금지 |
| instructors | id, university_id FK*, internal_key*, name*, department_id FK, verified_identity | UQ(university_id,internal_key), 동명이인 가능; 연락처 불필요 |
| graduation_rules | id, university_id FK*, department_id FK*, cohort_from*, cohort_to, admission_type*, major_role*, major_type*, version*, valid_from/to, status*, source_id FK* | 적용 코호트/학기/전공 경로 버전 관리, verified만 계산 |
| requirement_groups | id, rule_id FK*, parent_group_id FK, key*, label*, operator*, required_credits, required_count, required_flag, overlap_policy*, priority, applicability jsonb | UQ(rule_id,key), AND/OR/CHOOSE_N/MIN/CERT, 중복 산입 명시 |
| requirement_items | id, group_id FK*, item_type*, course_id FK, area_key, min_level, min_credits, count, value_bool, predicate jsonb, source_id FK*, locator jsonb | 필수/택1/영역/인증/고학년 단위 |
| credit_recognition_rules | id, rule_id FK*, kind*, from_course_id FK, to_course_id FK, condition jsonb*, credit_effect jsonb*, precedence, source_id FK* | 교차/대체/면제/불인정; 자동 중복 배정 금지 |
| retake_rules | id, university_id FK*, cohort_from/to, term_from/to, grade_cap, counted_attempt_limit, logic jsonb*, source_id FK*, version* | P/NP/F 및 재수강 규칙 버전별 관리 |
| enrollment_rules | id, university_id FK*, term_id FK*, student_type*, admission_type, progression_year, department_id FK, budget, global_cap, max_cap_count, priority_order jsonb*, credit_limit_rules jsonb*, stages jsonb*, source_id FK*, version* | 학기별 버전, 2026 규칙을 미래에 자동 확정 적용 금지 |

### 3.3 개설 강의·시간·정원

D59에 따라 연세포탈의 최신 공식 관측으로 정확히 같은 학기·캠퍼스·학정번호·분반·실습의 운영 상태를 결정한다. `private.portal_collection_snapshots`는 정규화된 상태·교수·개설 정보, 원본 해시, 출처 및 수집 시각을 보존한다. 공식 수강편람은 `resource_key`, `content_sha256`, `source_observation_key`로 관측을 식별한다. 내용이 같아도 새 시점의 관측은 기록하며 동일 관측 재입력은 멱등이다. `private.latest_yonsei_catalogue_sections`는 원본 관측 시각으로 최신 상태를 조회한다. 동일 시각에 서로 다른 관측이 있으면 모두 검수용으로 보존한다.

`private.yonsei_open_catalogue_sections`는 최신 관측이 단일 개설인 분반을 수강 후보로 제공한다. 동일 키의 최신 공식 관측이 폐강이거나 검수가 필요하면 `private.catalog_open_observations`의 C01 과거 개설 행도 후보에서 제외한다. 관리·이력·검증 용도는 기본 테이블 조회로 유지한다. 새 뷰는 `service_role` 읽기 전용이며 기존 공개 테이블·RLS 접근 범위를 따른다. 강의평 연결은 `private.import_batches` 비공개 집계에서 `CANCELLED_SECTION_CANDIDATE`로 운영 상태와 독립해 기록한다. [사용자 확정 정책](DECISIONS.md) · [재판정 및 검증](REMEDIATION_03_DATA_FIX_REPORT.md)

| 테이블 | 필드 및 키 | 제약 / 용도 |
|---|---|---|
| course_sections | id, course_id FK*, term_id FK*, campus_id FK*, section_code*, lab_code*, offering_department_id FK, credits*, category, target_years, eligibility jsonb, language, delivery_mode, grading_type, status*, notes, source_id FK* | UQ(course_id,term_id,campus_id,section_code,lab_code); 폐강 보존/추천 제외; `01`,`00` 문자열 |
| section_instructors | section_id FK*, instructor_id FK*, role*, ordinal | PK(section_id,instructor_id), 복수 교수 |
| syllabi | id, section_id FK*, revision*, source_id FK*, published_at, modified_at, objectives, summary, assessment jsonb, assessment_status, teamwork_presence, assignment_details jsonb, prerequisite_notes, weekly_plan jsonb, text_hash*, conflict_flags jsonb | UQ(section_id,revision); 학생 출력 정보 제거, 평가표 합·충돌 검사 |
| course_prerequisites | id, course_id FK*, prerequisite_course_id FK, kind*, condition jsonb, source_id FK*, valid_from/to | required/recommended/equivalence 구분, 사이클 검증 |
| classrooms | id, campus_id FK*, building_code*, room_code*, label | UQ(campus_id,building_code,room_code) |
| course_schedules | id, section_id FK*, day_of_week, periods int[], start_time,end_time, classroom_id FK, activity_type*, blocks_overlap*, date_override, raw_label*, source_id FK* | 동영상 자유/중복불가·실시간·대면·시험 구분 |
| classroom_capacities | id, classroom_id FK*, term_id FK, capacity, metric_type*, source_id FK*, observed_at*, validation_status* | 물리 수용/자료상 강의실정원 구별, 상충값 보존 |
| capacity_history | id, section_id FK*, enrollment_stage*, quota_group_key*, quota_type*, capacity, eligible_group jsonb, observed_at*, source_id FK*, status | 공식 총정원/전공/학년별 정원, 각 그룹 중첩 의미 보존, 0과 null 구별 |

보완 개발 04의 공식 데이터 적재는 `public.courses`·`public.course_sections`의 기본키를 재사용한다. `private.yonsei_section_sources`는 채택 시점의 원본 스냅샷 복합키를 참조한다. 포탈에서 제공한 학정번호·분반·실습과 학기·캠퍼스·대학을 결합해 식별한다. 내부 포탈 식별자가 별도로 확인되면 같은 관측에 추가할 수 있다. 포탈 이전 버전과 C01은 원본 관측 테이블에 남고 `public.syllabi.section_id`는 그대로 연결된다. A01 제목·영문명은 `private.yonsei_course_names`로 과목과 출처를 연결한다. 이름과 학기별 표기 이력에는 변경이 처음 효력을 가진 날짜를 추정하지 않는다.

`private.yonsei_integrated_sections`는 서비스 분반과 출처를 조인하고 최신 상태와 채택 상태의 일치를 반환한다. 수강 후보는 최신 관측이 단일 개설이며 채택본도 일치한 분반이다. 새 관측으로 기존 채택본이 오래되면 이력 조회에 재검수를 표시한다. `private.yonsei_section_schedule_evidence`는 확보된 일정 문자열과 정규화 관측을 출처별로 제공한다. 교수 목록은 분반 관측으로 유지하고 개인 식별자 없이 교수 엔터티를 병합하지 않는다.

`private.room_capacity_observations`는 파일 출처·표의 위치별 H 자료를 보존한다. 방 표기 연결은 후보이며 시간·캠퍼스 확인이 필요하다. 공식 정원 및 마일리지는 `private.yonsei_section_mileage`의 정확한 학기·캠퍼스·분반에서만 조회한다. [API·후속 데이터 계약](development.md#공식-과목-조회) · [D60](DECISIONS.md)

### 3.4 개인 데이터 (전부 사용자 소유)

| 테이블 | 필드 및 키 | 제약 / 용도 |
|---|---|---|
| student_profiles | id, user_id FK*, university_id FK*, admission_year*, progression_year, admission_type*, primary_department_id FK*, major_type*, target_graduation_term_id FK | UQ(user_id,university_id), 개인 식별 정보 최소화 |
| student_majors | id, profile_id FK*, user_id FK*, department_id FK*, major_role*, status*, admitted_on | 복수전공/부전공 분리 |
| student_imports | id, profile_id FK*, user_id FK*, storage_object_key, file_hash*, file_type*, parser_version*, status*, confirmed_at, delete_after | UQ(profile_id,file_hash,parser_version), private bucket, 삭제 정책 |
| student_records | id, profile_id FK*, user_id FK*, import_id FK, course_id FK nullable, source_course_code, term_id FK, section_code, course_name_snapshot*, credits*, grade_raw, grade_points, category_raw, status*, retake_group_id, attempt_no, excluded_from_credit, excluded_from_gpa, manual_override, source_locator | 이수/수강중/철회/F/NP/인정/재수강; 원성적 보존; 소유자 일치 FK |
| student_certifications | id, profile_id FK*, user_id FK*, certificate_type*, value, state*, verified_at, source_ref | RC/영어인증/기타 횟수, 미확인 분리 |
| credit_audits | id, profile_id FK*, user_id FK*, import_id FK, rule_id FK, snapshot_hash*, completed_credits, planned_credits, portal_snapshot jsonb, engine_result jsonb, differences jsonb, status* | 공식 자가진단 vs 자체 결과, 개인정보 제외 로그 |
| user_preferences | id, profile_id FK*, user_id FK*, weights jsonb*, hard_constraints jsonb*, soft_preferences jsonb*, revision* | UQ(profile_id,revision), 기본 40/30/20/10, 가중치 정규화 |
| academic_roadmaps | id, profile_id FK*, user_id FK*, rule_version*, target_term_id FK, status*, constraints jsonb*, input_hash*, version*, assumptions jsonb, warnings jsonb | 초안/확정/오래됨, 소유자 확인 후 저장 |
| roadmap_items | id, roadmap_id FK*, user_id FK*, term_id FK*, course_id FK*, section_id FK nullable, credits*, requirement_keys jsonb, offering_status*, alternatives jsonb | 예정/실제 개설 구별 |
| enrollment_strategies | id, profile_id FK*, user_id FK*, term_id FK*, strategy_type*, rule_version*, input_hash*, result jsonb*, confidence_status*, confirmed_at | 신청 실행 없음; 민감 우선순위 원문 미저장 기본 |
| agent_sessions | id, profile_id FK*, user_id FK*, summary_minimized, consent_scope jsonb, expires_at | 대화 원문 저장 기본 OFF, 사용자 삭제 |
| agent_tool_runs | id, session_id FK*, user_id FK*, tool_name*, request_id*, duration_ms, status*, redacted_error_code | 입력 원문/성적/민감 정보 금지, 운영 추적 |

보완 개발 05의 `public.student_roadmaps`는 계획 UUID, 소유자, 학사 프로필 복합 FK, 저장 시각, 규칙 버전과 입력 해시, 사용자 조건 및 선택 계획을 보존한다. RLS는 인증 소유자의 조회·생성·삭제에 적용한다. 생성 시 소유자는 `auth.uid()`에서 설정된다. 응답의 재검증 표시는 학적·최근 업로드·공식 개설·규칙 지문으로 계산한다. 재검증은 저장 내용을 바꾸지 않는다. 신규 계획은 별도 사용자 확인을 거쳐 저장한다. 학생의 성적 기록과 수강중 과목은 기존 테이블에 남는다. [API와 보완 개발 06 계약](development.md#개인별-수강-로드맵)

보완 개발 06의 `public.student_timetables`는 소유자 프로필, 공식 대상 학기, 선택 분반·실습 UUID, 입력 조건, 독립 검증 결과, 학적·분반·룰팩·로드맵 버전 지문 및 생성 시각을 보관한다. 서명은 개인 학적과 공통 개설자료의 변경 탐지에 사용한다. 저장한 행은 소유자의 조회·신규 생성·명시적 삭제를 지원한다. 수정본은 동일 소유자와 프로필의 원본을 `supersedes_id`로 참조하는 새 행이다. 원본 로드맵은 같은 프로필의 소유자가 연결할 수 있으며 삭제된 로드맵 연결은 재검증 상태로 표시한다. 선택과 재검증은 기존 학생 이수내역 및 로드맵 행과 독립적으로 실행한다. [개인 시간표 API](development.md#개인-시간표)

### 3.5 평가·AI·수요·마일리지

| 테이블 | 필드 및 키 | 제약 / 용도 |
|---|---|---|
| external_course_mappings | id, provider*, external_id*, university_id FK*, course_id FK, instructor_id FK, section_id FK nullable, confidence, match_method*, status*, source_id FK* | provider 외부 ID 스코프 UQ, 미검증 매칭 추천 금지 |
| review_summaries | id, mapping_id FK*, course_id FK*, instructor_id FK, observed_at*, rating_avg, review_count, distributions jsonb, source_id FK*, content_hash* | 누적 평점/성적/조모임/과제, UQ(mapping_id,observed_at), 개별과 중복 합산 금지 |
| lecture_reviews | id, mapping_id FK*, course_id FK*, instructor_id FK, external_review_key*, attended_term_id FK nullable, posted_at nullable, rating, redacted_text nullable, content_hash*, source_id FK*, permission_id FK*, review_status* | UQ(mapping_id,external_review_key); 안정 ID 없을 때 해시 검수, 허용된 원문만 |
| review_labels | id, review_id FK*, model_version*, annotation_version*, topics jsonb, grade_score, teamwork_score, assignment_score, teamwork_presence, confidence, evidence_safe jsonb, label_status* | UQ(review_id,model_version,annotation_version); 미언급 null |
| model_versions | id, model_kind*, version*, dataset_hash, parameters jsonb, metrics jsonb, artifact_ref, permission_id FK, status* | 학습·임베딩·평가 모델 카드, 배포 승인 |
| metric_priors | id, university_id FK*, cohort_key*, metric*, mean_score*, strength*, reference_term_id FK, version*, observed_count | 실제 유사군/초기값 구분 |
| review_scores | id, course_id FK*, instructor_id FK, section_id FK nullable, reference_term_id FK*, metric*, score, raw_weighted, observed_count, weighted_count, observed*, coverage, prior_id FK, algorithm_version*, source_mode*, input_snapshot_hash* | 지표 단위, 감쇠/사전평균/계획서 근거 구분; 종합 점수는 사용자 가중치로 계산 |
| course_embeddings | id, course_id FK*, instructor_id FK, section_id FK, term_id FK, topic*, doc_type*, source_id FK*, permission_id FK, embedding_model_version*, content_hash*, redacted_text, embedding vector(d)* | d는 모델 결정 후 migration 고정; 다른 차원/버전 검색 금지 |
| timetable_demand | id, section_id FK*, provider*, observed_at*, saved_count*, source_id FK*, stage_key | UQ(section_id,provider,observed_at), 실수요 아님 |
| community_insights | id, section_id FK nullable, course_id FK nullable, instructor_id FK nullable, claimed_term_id FK, observed_at*, claim_type*, statement_kind*, claim_data jsonb*, evidence_status*, source_id FK*, permission_id FK* | 추천/문의/주장/공식 대조, 작성자 식별자 제외 |
| mileage_history | id, section_id FK*, stage_key*, snapshot_at*, total_quota, participant_count, section_cap, minimum_bid, average_bid, official_success_cut nullable, source_id FK*, rule_version | UQ(section_id,stage_key,snapshot_at), 최소 신청점과 성공컷 구분 |
| mileage_outcome_stats | id, history_id FK*, quota_group_key*, bid, priority_bucket jsonb, success_count*, failure_count*, suppressed*, method_version* | 비식별 집계; 소수 집단 억제·재식별 검토; 신청자 원행 공개/영구보관 금지 |

보완 개발 07의 `private.review_score_observations`는 출처, 인증된 이용권 참조, 계산용 관측 버전, 과목·교수·분반의 근거 단위, 지표, 원점수 척도, 관측일 또는 수강학기, 표본 수와 정규화 값만 보관한다. 출처·관측키 유일 제약으로 같은 입력을 식별하고 원래 관측은 보존한다. 일반 API용 `public.approved_review_evidence`는 검증과 제공 권한의 유효기간, 공식 폐강, 대상 시점, 평가 척도를 확인하고 허용한 집계 열만 반환한다. I의 사적 집계 행은 기존 `local_aggregate_audit`에 속한다.

`public.student_review_preferences`는 학생 프로필 및 소유자 복합 FK와 RLS로 가중치만 관리한다. `save_student_review_weights`는 동일 소유자의 저장을 원자적으로 처리한다. 개인 평가 조합은 요청에서 계산하고 저장 로드맵과 시간표에는 평가 결과 사본을 보관하지 않는다. [추천 API](development.md#개인-강의-추천)

## 4. 인덱스 / 제약 / 접근 제어

- FK 인덱스, course search `(university_id,course_code)` 및 이름 정규화 검색; sections `(term_id,course_id,status)` 및 `(term_id,campus_id)`; 교수 매칭 `(course_id,instructor_id)`.
- source snapshots `(section_id,observed_at DESC)` 또는 `(mapping_id,observed_at DESC)`; reviews `(course_id,instructor_id,attended_term_id)`, labels `(review_id,model_version)`; 룰 `(department_id,cohort_from,major_type,status)`; 사용자별 `(user_id,created_at)`/`(profile_id,term_id)`.
- 점수 0~100, 별점 1~5, 비율 0~1, 학점/정원/인원/마일리지 비음수, 학기·분반 고유성, 적용 구간 유효성 CHECK. 원본 충돌은 validation_issues에 기록하고 검증된 view에서 제외. 배정 예산/여러 행 제약은 엔진/트랜잭션에서 확인.
- pgvector는 실제 임베딩 모델 차원 고정, cosine operator class 및 HNSW/IVFFlat 후보는 데이터 규모와 실측으로 선택. 정형 조건 및 출처 권한 필터 우선. 차원/모델 변경은 새 컬럼/테이블 및 재임베딩 마이그레이션.
- 모든 사용자 테이블 RLS enable. SELECT/UPDATE/DELETE `auth.uid() = user_id`, INSERT WITH CHECK 동일 조건 및 부모 소유자 복합 FK. cross-user update/insertion 차단. private storage도 user prefix와 정책 강제. 사용자 A/B 교차 접근 테스트.
- 공통 공개 데이터는 권한 확인된 요약/공식 뷰에 SELECT만. 원문/수집 로그/permission/ML dataset은 private schema, 서버 전용 최소 권한. 사용자 API는 인증 ID 서버 확인. service-role 키로 무조건 우회하지 말고 도구에서 사용자 범위 검증.
- 삭제 요청 시 원본 파일, 사용자 이력, 대화, 로드맵, 파생 데이터 및 캐시 삭제; 백업 보존 기간 정책 표시. 공통 집계와 개인 데이터 연계 금지.

## 5. API 계약 (초기 제안)

`/v1/imports`, `/v1/imports/{id}/confirm`, `/v1/student/snapshot`, `/v1/credits/calculate`, `/v1/graduation/audit`, `/v1/courses`, `/v1/courses/{section_id}/evidence`, `/v1/recommendations`, `/v1/roadmaps/optimize`, `/v1/timetables/optimize`, `/v1/enrollment/first-come`, `/v1/enrollment/mileage`, `/v1/agent/chat`, `/v1/plans/{id}/confirm`, `/v1/student/data` DELETE. 표준 응답: `data`, `warnings`, `source_refs`, `as_of`, `rule_version`, `algorithm_version`, `request_id`; 오류 `code/message/field`. pagination/limit, typed request/response, 인증 소유자 검증, idempotency key for writes. 실제 FastAPI OpenAPI를 계약으로 저장하고 TS 타입 생성/검증.

## 6. 마이그레이션 및 검수 순서

1. Phase 03: extensions, 기관/학기/출처, 사용자 및 RLS, 공통 도메인 migration skeleton; local DB dry-run 및 synthetic seed.
2. Phase 04~11: 룰/학점/개설 강의/계획서/파서 스키마 및 검증 큐 활성화. A13 수정본·일반/상경계열 분기 원본 대조.
3. Phase 12~21: 매핑, 리뷰, 수요, 게시판, 모델, metric priors, scores, embeddings; permission gate와 데이터 삭제 정책 테스트.
4. Phase 22~29: Agent/계획/전략, 마일리지 및 정원, 시나리오 입력 스냅샷 저장.
5. Phase 30~31: 전체 migration fresh install 및 upgrade 테스트, RLS, 장애/복구, 인덱스, 성능 및 export/delete.

원본은 저장소에 복제하지 않으며 실제 문서에서 추출한 공통 데이터도 허용 범위를 확인한다. 수집 승인 없이 seed는 합성 데이터를 사용한다. Phase 03에서 DDL 및 제약 검증이 완료될 때까지 본 문서의 테이블은 구현 완료가 아니다.

## 후기 분류 모델 로컬 산출물

`multilabel-v1` 검수 행은 후기·문장 식별자와 원문 위치, 주제와 평가 속성, 사용 근거, 검수 상태를 연결한다. 학습 세트, 후보와 추론 결과는 Git 제외 로컬 경로에 보관한다. 추론 SQLite는 (데이터셋 버전, 모델 버전, 문장 ID)를 키로 사용하고 내용 해시가 다른 재처리를 거부한다.

기존 Supabase 후기·집계·권한 계약을 유지한다. 신규 모델의 과목 단위 집계 미리보기는 `MODEL_ESTIMATED` 상태이며 학생 API에서 읽는 추천 점수에 적재하지 않는다. 공식 과목·교수·분반 일치와 공개 이용 범위는 독립적으로 검증한다. [스키마와 사용 권한](REVIEW_LABELING.md)

## 공식 학사자료 검색과 대화 상태

`private.academic_knowledge`는 공식 출처 코드, 검증·권한 범위, 문서 위치, 범위 메타데이터, 자료·텍스트의 해시, 모델 버전, 384차원 벡터를 보존한다. `(evidence_key, model)`의 최신 행은 하나다. 변경판은 이전 행을 비활성화하고 증거를 보존한다. 기존 16차원 합성 검색은 별도 스키마를 사용한다. 검색 RPC는 인증 역할에 필요한 공식 근거만 제공한다.

`public.agent_sessions`는 소유자 RLS 및 학사 프로필 복합 FK를 사용한다. 정규화한 조건과 동시 업데이트 검사용 리비전만 저장한다. 브라우저 대화 원문·개인 답변은 공통 검색과 세션 테이블에 넣지 않는다. [API와 검증 범위](REMEDIATION_09_REPORT.md)

## 정원 근거와 변경 이력

보완 10은 `private.room_capacity_observations`와 포탈 스냅샷을 재사용한다. `private.capacity_room_observations`는 출처에서 확인한 캠퍼스와 방 표기를 묶는다. `query_yonsei_capacity` RPC는 공식 분반 키, 공식 정원 관측, 소수 집계를 억제한 공식 신청 인원, 별도의 물리 수용 후보 및 군강좌 공지만 반환한다. 개인 배정 기록·원본 스냅샷은 공개하지 않는다. 같은 분반의 비교 가능한 시점별 행에서 정원과 방 변경을 계산한다. [근거 및 검증](REMEDIATION_10_REPORT.md)

보완 11은 `private.portal_collection_snapshots`의 `live:yonsei:mileage:<term>|<campus>|<section>`을 기존 `private.yonsei_section_mileage`에 연결한다. 원응답 SHA-256, 관측 시각, 정규화 내용 해시를 남긴다. 동일 분반·정규화 내용은 한 행이며 다른 관측값의 이력은 보존한다. `query_yonsei_mileage`는 최신 관측에 동일 시점 충돌이 있으면 `conflict`를 표시한다. 원본 접근은 열지 않고 신청 인원 1~4명 및 관련 통계를 제외한 검수 필드만 반환한다. 정원 관측과 신청 집계는 기존 정원 RPC에서도 읽는다. UIC First 현인원과 등록 이용률은 같은 UIC First 정원을 분모로 사용한다. [API 및 후속 연동](MILEAGE_API.md)

## 1학년 신청 전략 미리보기

기존 `student_profiles`, 시간표와 로드맵의 소유자 RLS, 공식 카탈로그·마일리지·정원 RPC를 재사용한다. 전략의 후보·실패·성공과 선언형 초기 프로필은 미리보기 입력이다. 응답의 `strategy_id`는 프로필·카탈로그·정책·관측의 검증용 해시다. 챗봇에서 사용자 세션을 사용하면 공식 분반 식별자와 정규화한 조건만 기존 소유 세션에 보존한다. [입력·출력 및 권한](FRESHMAN_STRATEGY_API.md)

## 보완 16 개인 수강 설정과 신입생 계획

- `student_profiles`의 `admission_semester`, `target_term`과 수강 기본값은 소유자 RLS를 따른다. 기존 목표 학기 FK에서 정규학기 값을 이관했다. 미개설 목표는 별도 개설 행 생성 없이 저장한다. `updated_at`으로 동시 수정을 검증한다.
- `student_freshman_strategies`는 프로필·소유자 복합 FK, 정규학기·근거 버전, 입력과 결과 스냅샷, 생성·수정 시각을 갖는다. 사용자 역할은 RLS 소유자 행에서 이름만 수정할 수 있다. 저장·조회·삭제를 같은 소유권 정책으로 제한한다. [저장 API](FRESHMAN_STRATEGY_API.md)

## 재학생 마일리지 전략

`private.yonsei_section_mileage`와 공식 스냅샷은 기존 출처·시각·해시를 유지한다. 공개 단일/일괄 RPC는 동일한 비식별 투영을 사용한다. 1~4명 집계의 신청 수·최소·최대·평균을 반환하지 않는다. 동시 최신 관측이 서로 다르면 충돌 상태만 공개한다.

`public.student_mileage_strategies`는 프로필과 사용자 복합 FK를 사용한다. 데이터는 학기, 학생이 확인한 배분과 입력, 기준 입력 해시, 생성 시점이다. INSERT·SELECT·DELETE는 소유자 RLS로 제한하며 UPDATE는 제공하지 않는다. 최적화 미리보기와 사용자 결과에 따른 복구는 저장을 변경하지 않는다. 저장 전 독립 검증을 수행하며, 목록의 레코드는 최신 규칙을 적용한 재검증 경로를 거쳐 추천에 활용한다. 공식 자료, 개인정보, 후기 원문과 모델 스냅샷을 개인 전략에 복제하지 않는다. [전략 API](MILEAGE_STRATEGY_API.md)

13-FIX는 기존 `settings` JSON에 `saved_policy`를 기록한다. 여기에는 공동 최적화·경쟁·최근성 버전, 사용자 우선순위, 하드·소프트 조건, 최대 사용량 경계가 들어간다. 기존 행은 재검증에서 이전 정책으로 식별한다. 스키마, 복합 FK, 소유권과 공개 자료의 기존 투영은 유지된다. [공동 모형과 재검증](MILEAGE_JOINT_OPTIMIZATION.md)

통합 도우미는 소유자 범위의 기존 `agent_sessions.context`에 최대 4,096바이트의 구조화한 학기·계획 조건을 보존한다. `revision` 비교로 동시에 반영한 상태의 덮어쓰기를 방지한다. 저장할 계획은 별도의 기존 시간표·마일리지 테이블에 명시적 확인 후 기록한다. [통합 인증 및 상태 계약](INTEGRATED_AGENT_API.md)

## 08-FINAL 분류 및 검수 산출물

분류 및 평가 결과는 보호된 로컬 번들에 보관한다. 배치 추론의 SQLite 키는 자료 버전·모델 버전·문장 ID다. 같은 키의 입력 해시가 바뀌면 처리를 멈추고 자료 버전을 확인한다. 모델 집계는 후기·중복 그룹과 지표당 한 표본으로 제한한다. 실제 승인 후기 점수와 임베딩은 해당 조회 승인과 학기·과목·분반 근거를 확인한 뒤 각 서비스 경로에서 관리한다. 08-FINAL에서 스키마와 서비스 행은 변경하지 않았다. [모델 및 연동 계약](REMEDIATION_08_FINAL_REPORT.md)

## 공식 수강 자격 규칙

공개 편람 RPC의 기존 분반 투영에 공식 규칙 버전을 추가한다. 규칙은 전용 private 테이블에 보존하고 승인된 원문 로케이터와 해시를 연결한다. 전공 학적은 기존 소유자 범위를 사용한다. [상세 설계](FINAL_04_A_DATABASE_DESIGN.md)
## 신청학적과 과거 공통정보

학기별 사용자 확인 행은 소유자 프로필의 \`registration_facts\`로 입력한다. 공식 C01은 기존 보관 테이블에서 정규화된 근거만 공개 RPC에 연결한다. [신청 학적](FINAL_04_A_FIX_STUDENT_FACTS.md) · [보관 계약](FINAL_04_A_FIX_RAW_DATA_ARCHITECTURE.md)

## FINAL-04-B-FIX · 공식 학사 근거

private.yonsei_course_equivalences는 방향·유효 학기·근거 해시를 저장한다. 인증된 코드 조회 RPC는 서로 다른 범위가 충돌하면 확인 필요를 반환한다. private.yonsei_exchange_offerings는 학기·캠퍼스·과목·분반·실습의 보충 개설 관측을 보존한다. private.yonsei_curriculum_observations는 학년도·학정번호별 교양 영역과 원문 근거를 보존한다. 공개 카탈로그는 읽기 전용 페이지와 건수·버전 비교를 사용한다. 공식 편람이 이미 같은 분반을 제공하면 해당 편람이 우선한다. 소유자 임포트 확인은 재이수 유형·이전 성적 확정 정보를 원자적으로 보존한다. [운영 연결](FINAL_04_B_FIX_OPERATIONAL_WIRING.md)


## 로드맵 계획 버전과 활성 선택

`student_roadmaps`의 변경 불가 버전에 `version_number`, `parent_id`, `request_id`를 추가했다. `student_roadmap_workspaces`에는 소유자별 활성 계획, 단조 증가 순번과 활성 선택 리비전이 있다. 프로필·사용자 복합 외래 키와 소유자 RLS를 적용한다. 선택 RPC는 호출자와 계획 소유자를 확인하고 기대 리비전 및 기존 선택이 일치할 때 변경한다. 학사·카탈로그·규칙 버전은 저장 시 기록하고, API에서 활성 선택 전에 다시 검산한다. [마이그레이션](../supabase/migrations/20261206000400_student_roadmap_versions.sql)

## FINAL 05 FIX 로드맵 검산 경계

`student_roadmaps`는 사용자 소유 조회·삭제를 유지한다. 일반 인증 역할의 INSERT, UPDATE와 선택 RPC 호출을 제한한다. 검증 완료 상태와 시각은 서비스 전용 저장 함수가 지정한다. `private.roadmap_attestations`는 서버만 쓸 수 있는 검산 증명이다. 본문과 설정, 기본 키, 소유자, 학적·카탈로그·규칙 버전 및 상태를 지문에 묶는다. 프로필 및 공식 자료 리비전은 재검산과 DB 반영의 경쟁을 검사한다. `student_roadmap_workspaces`의 조건부 갱신으로 활성 포인터를 변경한다. legacy 행과 활성 포인터가 보존된다. 새 버전은 선택 전 현재 근거와 저장 증명을 확인한다. [DB 검증과 복구 절차](FINAL_05_FIX_02_PLAN_VALIDATION_LIFECYCLE.md)

## FINAL 06 상담 상태 및 근거

기존 소유자별 상담 세션, 계획 버전, 검산 기록과 리비전을 재사용한다. 상담 중 포탈 대조용으로 전달한 요약값은 해당 요청에서 소비한다. 저장된 상담 상태와 검산의 원본 데이터는 소유자 범위를 유지하고, 요청 안의 읽기 캐시는 응답 후 소멸한다. 추가 마이그레이션은 없다. [상태 관리](FINAL_06_03_CONVERSATION_STATE.md)
