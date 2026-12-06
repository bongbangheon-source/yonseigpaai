# 재학생 마일리지 전략 API

모든 학생 경로는 `/v1/student/profiles/{profile_id}/mileage-strategy`에 있으며 소유자의 Bearer 세션을 사용한다. `GET`과 `DELETE`를 제외하면 JSON 본문을 받는다. 성공 응답의 본문은 `data`에 있다.

| 경로 | 입력 | 용도 |
| --- | --- | --- |
| `POST /availability` | `MileageRequest` | 학생 유형·공식 총량·가용 점수 및 분반별 상한·자격 상태 |
| `POST /preview` | `MileageRequest` | BASIC 기본 계획과 여섯 전략 비교. 최근 계산에 사용한 분반 UUID를 고정·최소값으로 보내면 재배분 |
| `POST /validate` | `{request, allocations}` | 지정 점수, 대상 분반과 기존 확정 분반, 학점 및 시간표를 다시 검증 |
| `POST /recover` | `{request, successful_sections, failed_sections}` | 확정 분반을 유지하고 실패 분반을 제외한 수강변경 시간표. 단계별 좌석, 대기순위, 마일리지 이월은 미확인 |
| `POST /` | `{request, allocations, input_version, confirmation:true}` | 최신 입력 기준으로 재검증한 조건부 조합을 저장 |
| `GET /` | 없음 | 소유자 저장 목록. 결과 사용 전 재검증 필요 |
| `POST /{saved_id}/revalidate` | 없음 | 최신 제약과 저장 값 대조, `inputs_changed` 반환 |
| `DELETE /{saved_id}` | 없음 | 소유자 계획 삭제 |

`MileageRequest`는 기존 `PersonalTimetableRequest`를 `settings`에 받는다. 학기, 학점 최소·목표·최대, 필수·희망·제외 학정번호, 공강, 캠퍼스, 기존 확정 분반, 허용 대체 과목, 로드맵을 포함할 수 있다. `progression_year`, `college`, `entry`, `stage`, `strategy`, `available_budget`, `locks`, `floors`를 지원한다. 배분과 고정·최소점은 분반 UUID에서 정수 1~36으로 매핑한다. 공식 상한이 더 낮으면 해당 값을 적용한다. `available_budget`은 0~72 범위의 계획용 상한이며 이미 사용한 점수를 추정하지 않는다.

상경대학의 2026-1·2 신촌·국제 경제학 대상에서 공식 배분 총량 72, 일반 분반 상한 36, 36점 신청 한 과목 제한을 적용한다. 정규 126학점 과정의 일반 신청 상한은 18학점이며 초과수강 예외는 별도 확인한다. 동점 심사의 최대 6과목은 순위 산정 규칙이다. 현재 해당 세부 자격을 확정할 수 있는 서비스 자료가 없다. 신청 최저점 규정과 학교의 전량 사용 의무는 미확인이다. 양의 정수 1점 시작은 BASIC 계산 가정이다. 가능한 최대 점수를 사용하는 것은 사용자가 확정한 서비스 정책이다.

하드 조건은 `settings.free_days`, `hours`, `max_attendance_days`, `minimum_break_minutes`, `campus_only`와 학점 범위 등으로 전달한다. `preferred_free_days`, `preferred_hours`, `minimize_attendance_days`, `minimize_idle`과 교수·과목 선호를 별도로 전달한다. `constraint_priorities` 배열의 순서는 사용량 최적화 이전에 적용할 소프트 목표 순서다. 값은 `free_days`, `hours`, `attendance`, `instructors`, `courses`, `gaps`다. `pinned_sections`는 신청할 분반을 고정하며, `settings.fixed_sections`는 이미 수강을 확정한 분반이다. `compare_legacy`와 `compare_relaxed_friday`는 선택형 미리보기다.

응답에는 `maximum_feasible_usage`, `maximum_usage_bounds`, `allocated_mileage`, `avoidable_remaining_mileage`, `unavoidable_remaining_mileage`가 있다. 최대 사용량을 증명하지 못하면 확인된 하한·상한만 반환한다. 수동 입력에서 더 배분할 수 있음이 확인되면 `REBALANCE_REQUIRED`다. 추천 자유도, 하드·소프트 조건, 선택 가능한 후보 수, 해결 단계와 최적성 범위, 공개 관측 버전은 응답에서 확인한다. [공동 최적화 모형](MILEAGE_JOINT_OPTIMIZATION.md)

서비스의 `CONDITIONAL`은 기존 학사·시간표와 적용 가능한 배분 제약을 통과한 상태다. `CAP_UNVERIFIED`는 배분 상한이 없어 정규 배분에서 제외된 분반이다. `INELIGIBLE`은 폐강·알려진 학년 제한·시간표 제외 등의 근거가 있다. `FIRST_YEAR_STRATEGY_REQUIRED`, `SEPARATE_WINDOW_UNVERIFIED`, `STUDENT_SCOPE_UNVERIFIED`는 각각 다른 신청 경로나 조건 확인이 필요하다. `AWAITING_OFFICIAL_CATALOGUE`에서는 과거 분반 선택을 생성하지 않는다. 종료 학기에 `historical_window`를 표시한다.

`input_version`은 학사·카탈로그·로드맵·규칙·공개 집계·배분 정책에 사용된 입력의 해시다. 401은 인증 필요, 404는 자신의 프로필·저장 항목을 찾을 수 없음, 409는 저장 직전 기준 변경, 422는 형식 또는 범위 오류다. 학점·시간표·상한 위반은 계산 응답의 `violations`로 전달한다. 편집 후 검증하고 명시적으로 저장한다.

## 보완 14 도구 연결

| 도구 | 호출과 입력 | 확인할 출력 |
| --- | --- | --- |
| `get_mileage_rules`, `get_mileage_history`, `evaluate_course_competition` | 기존 공개 [조회 API](MILEAGE_API.md) | 학기, 캠퍼스, 정원 집단, 신청 집계와 선발 결과의 구분 |
| `get_mileage_budget`, `check_mileage_eligibility`, `get_mileage_prediction_availability` | 본인 `/availability` 및 `MileageRequest` | `eligibility`, `sections`, `mileage_budget`, `advanced_availability` |
| `generate_mileage_strategy`, `compare_mileage_strategies`, `reallocate_mileage` | 본인 `/preview` 및 요청의 `constraint_priorities`, `strategy`, `locks`, `floors` | 공동 시간표, 사용량 상·하한, 점수, solver 상태와 목적함수 경계 |
| `compare_timetable_constraint` | 본인 `/preview`와 `compare_relaxed_friday=true` | 기존 하드 제약을 적용한 추천 및 별도 완화 비교, 후보·최대 사용량 변화 |
| `validate_mileage_allocation` | 본인 `/validate` | 위반 코드, `input_version` |
| `replan_after_mileage_result` | 본인 `/recover`와 사용자가 확인한 분반 UUID | 유지·제외·대체 시간표. 실시간 잔여석 미확인 |

1학년이면 [1학년 전략](FRESHMAN_STRATEGY_API.md)으로 연결한다. 학기와 자격이 불명확하면 공식 적용 범위를 표시한다. 각 점수는 해당 실험 전략의 가중치를 사용하므로 서로 다른 전략의 목적값을 직접 비교할 수 없다. 동일 전략에서 후보와 가정 간 민감도는 비교할 수 있다. 공통 공식 조회와 개인 도구의 인증을 분리한다. 대화 상태에 사용자가 제시한 학기·공강·학점·고정 배분을 유지하며, 계정·합격 여부를 추정하지 않는다.

## 13-FINAL 재개

정원 집단과 신청 단계별 공식 배정 수, 선발 하한, 점수별 신청·선발 수가 같은 분반과 관측 시점으로 연결되어야 한다. 개인별 권한 자료는 별도이며 수집 대상에서 제외한다. 실제 시간 순서 홀드아웃, 신청 이전 특징, 과목·교수 홀드아웃, 확률 보정과 표본·불확실성 검증을 통과한 모델에만 예측을 연결한다. 모델과 기대 학점은 현재 `null`이며 결합 성공 확률도 산출하지 않는다.
