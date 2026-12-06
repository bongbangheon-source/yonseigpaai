# 개인 수강 설정 API

`GET /v1/student/profiles/{profile_id}/planning-preferences`는 자기 학사 프로필의 설정과 `revision`을 반환한다. `PUT`은 아래 필드와 직전 응답의 `revision`으로 설정을 교체한다. 최초 프로필 생성 요청도 아래 필드를 받는다.

| 필드 | 의미 |
| --- | --- |
| `admission_semester` | 1, 2 또는 기존 기록의 미확인 상태 `null`. 실제 첫 학기 수강신청 범위에 사용한다. |
| `target_term` | 정규학기 문자열 `YYYY-1` 또는 `YYYY-2`. 입학 학기보다 이르면 오류를 반환한다. |
| `preferred_credits` | 0~30학점 또는 `null`. 계획 입력의 초기값이다. |
| `preferred_campus` | `sinchon`, `international` 또는 `null`. |
| `default_free_days`, `default_preferred_free_days` | 월요일 0부터 일요일 6까지. 필수 공강과 공강 선호는 같은 요일을 공유할 수 없다. |
| `default_avoid_morning` | 오전 수업 회피 선호. |

인증이 없으면 401, 대상 소유자 범위 밖이면 404, 조건이 부정확하면 422, 최신 버전이 달라졌으면 409를 반환한다. 목표 학기가 공식 카탈로그에 없어도 저장된다. 개설 조회는 카탈로그에서 독립적으로 결정한다. 저장을 다시 읽을 때는 GET으로 최신 버전을 가져온다. [화면 흐름](WORKSPACE_UI.md)
