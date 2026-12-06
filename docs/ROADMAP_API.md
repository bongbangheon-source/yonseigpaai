# 개인별 졸업 로드맵 API

`POST /v1/student/profiles/{profile_id}/roadmaps/preview`는 인증된 해당 프로필 소유자의 공식 규칙과 최신 읽기 전용 카탈로그에서 계획을 계산한다. 현재 학적, 요청한 학기·상한·필수 및 제외 과목, 공식 수강 제약을 적용한다.

기존 `status`, `current`, `target_feasibility`, `alternatives`, `unassigned`의 의미를 보존한다. 아래 필드는 미리보기 응답의 `data`에 추가된다.

| 필드 | 의미 |
|---|---|
| `execution_status`, `plan_status` | 계산 종료 또는 오류, 계획 충족 상태 |
| `evidence_status`, `eligibility_status` | 공식 근거 및 수강 자격의 확인 상태 |
| `solver_status` | 계산에서 발견된 해 및 탐색 한도 상태 |
| `current_graduation_audit` | 현재 학적의 공식 규칙 감사 |
| `best_available_plan`, `alternatives` | 독립 검산한 최선의 계획 및 고유 대안 최대 3개 |
| `remaining_requirements`, `missing_sources`, `conflicting_constraints` | 현재 계획의 부족 요건 및 확인 필요 근거와 제약 |
| `reason_codes`, `recovery_options` | 상태 사유와 별도 시나리오에 사용할 입력 검토 안내. 저장된 사용자 설정에는 영향 없음 |
| `generation_metrics`, `validation_result` | 발견·검산 시간과 반환 계획 검산 결과 |

`ALREADY_SATISFIED`의 대안은 비어 있다. `VERIFIED_PLAN`, `CONDITIONAL_PLAN`, `PARTIAL_PLAN`을 각각 검증 범위의 충족, 계획대로 이수할 때의 충족, 아직 부족한 유효 계획으로 표시한다. 로드맵의 미래 개설·미확인 자격은 조건부에 포함한다. `INFEASIBLE`은 표시된 제약 범위의 입증 결과다. `SEARCH_INCOMPLETE`는 시간 내 해 미확보, `DATA_INSUFFICIENT`는 공식 근거 부족, `INVALID_INPUT`은 상충 입력, `ERROR`는 모델 실행 오류를 뜻한다.

소유자의 기존 계획은 따로 재검산한다. 저장은 미리보기 `plan_id`와 `selection`, 요청 조건의 버전을 사용한다. 버전이 바뀌면 409 또는 저장 계획 재검증으로 이어진다. 현재 공식 분반의 시간 조합을 독립 확인한다. 시간표 연결에서는 시험 및 이동 조건을 추가 확인한다. HTTP 401·404는 기존 권한 경계를 유지하고, 용량이 찬 요청은 `roadmap_search_busy` 503을 반환한다.

[API 경로](../apps/api/personal_roadmap_routes.py) · [상태 계약](../apps/api/roadmap_result.py)


## 최초 계획과 개인화 워크스페이스

`POST /preview`의 기본값은 `INITIAL_PLAN`이며 놓치지 말아야 할 전체 충족 해 하나를 우선 반환한다. `?alternatives=2` 또는 `3`은 기존 복수 대안 계약을 명시적으로 사용한다. 각 경로는 조회 프로필의 사용자 토큰을 요구한다.

| 상대 경로 | 동작 |
|---|---|
| `GET /workspace` | 활성 ID, 선택 리비전과 저장 버전 |
| `POST /{saved_id}/refine` | `message` 또는 `changes`와 최대 8개 `prior_turns` 누적 검산. `request_id`는 저장 재시도 키로 전달 가능 |
| `GET /{saved_id}/compare/{other_id}` | 같은 소유자의 두 배치 및 요건 비교 |
| `POST /` | 독립 검증된 `plan_id`, `selection`, `settings`, `confirmation`으로 버전 저장. 선택적인 `parent_id`·`request_id` |
| `POST /{saved_id}/activate` | `confirmation: true`, `expected_revision`, `expected_plan`으로 명시 선택 또는 복원 |
| `POST /{saved_id}/revalidate` | 현재 학적·규칙·개설로 기존 계획 재검산 |

개인화에서 구조화 확인 필요 및 입력 충돌은 `CLARIFICATION_REQUIRED`·`INPUT_CONFLICT`로 반환한다. 응답에는 기준 계획과 활성 상태, 조건, 새 미리보기 및 비교가 있다. 저장은 활성 상태를 변경하지 않는다. 동일 요청 키와 동일 선택의 재시도는 기존 버전을 반환한다. 기대 상태가 달라지거나 오래된 근거로 활성화를 시도한 경우 409를 반환한다. 선택에서 부분 계획을 허용하려면 부족 요건 확인과 `allow_partial`이 필요하다.

## 서버 전용 검산과 조건 편집

`POST /roadmaps`는 `confirmation`, 현재 설정 및 확인한 선택을 받아 독립 검산 후 버전을 저장한다. 소유자 JWT로 검증한 프로필과 공식 근거 리비전을 DB 저장 함수에서 다시 확인한다. `POST /roadmaps/{id}/activate`는 예상 리비전, 예상 활성 버전, 명시 확인을 받는다. 부분 계획은 `allow_partial` 지시가 필요하다. 저장 조건 또는 공식 근거가 바뀌면 재계산이 필요할 수 있다. `DRAFT`와 `STALE`은 이력에서 조회한다.

`POST /roadmaps/{id}/refine`는 `changes.operations`에 `target`, `action`, 선택적 `value`와 `term`을 받는다. 지원 연산은 `ADD`, `REMOVE`, `SET`, `REPLACE`, `CLEAR`, `RESET`, `KEEP`이다. 학점의 `term: "last"`는 대상 계획의 마지막 학기다. 해석 불명확 또는 충돌의 응답에는 구조화 정보가 포함되며 계산 결과는 비워 둔다. 조건 조회는 BASIC의 `get_roadmap_conditions`를 사용한다.

[수명 주기](FINAL_05_FIX_02_PLAN_VALIDATION_LIFECYCLE.md) · [조건 명세](FINAL_05_FIX_05_CONSTRAINT_OPERATIONS.md)
