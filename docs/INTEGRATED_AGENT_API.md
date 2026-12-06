# 통합 학사 도우미 API

## 실행 구조와 신청 유형

`POST /v1/agent/chat`은 확인된 학사 도구와 공식 근거를 연결한다. BASIC은 한국어 요청에서 주 의도, 보조 의도와 시간표 조건을 추출하고 등록된 도구로 유한한 실행 계획을 만든다. 읽기 작업은 의존성이 없을 때 최대 두 개를 병렬로 실행한다. 계산 작업은 순차 실행한다. 같은 턴, 같은 인증 범위의 동일 조회를 합친다. 최적화 결과는 기존 엔진의 버전 및 별도 검증을 사용한다. 요청당 최대 작업은 16개이며 24초 이후 신규 작업 시작을 중단한다. 이미 실행 중인 I/O 및 계산은 기존 도구의 제한으로 종료된다.

신청 유형은 대상 학기, 프로그램, 저장 학년 또는 학생이 선언한 값을 공식 정책과 대조한다. 신입생·1학년은 선착순 BASIC, 확인 가능한 재학생은 D73 공동 최적화를 적용한다. 편입·복학·우선 신청은 해당 모집 단계의 적용 근거를 요구한다. 계획을 계산할 수 있는 경우에도 당일 분반 자격과 정원은 조건부다. 미래 공식 개설이 없으면 `AWAITING_OFFICIAL_CATALOGUE`를 반환한다. 조건부 로드맵은 시작·목표 학기를 받아 기존 도구에서 별도로 조회한다.

## 엔드포인트와 결과

| 경로 | 권한 및 계약 |
| --- | --- |
| `GET /v1/agent/status` | BASIC과 외부 Provider 가용성. 인증값은 반환하지 않는다. |
| `GET /v1/agent/tools` | 로그인 필요. 도구 식별자, 범위, 영향, 버전, 입력·출력 JSON Schema와 오류 계약. |
| `POST /v1/agent/chat` | 로그인 필요. `message`(1–1,000자), 선택 `profile_id`, `context`, `session_id`, `fixed_sections`. 확인 값은 `preview`만 허용. |
| `/v1/agent/sessions` | 소유자 범위로 대화 상태 조회·생성·삭제. 지정 세션의 프로필과 요청 프로필이 같아야 한다. |
| `/v1/student/profiles/{id}/timetables`, `/mileage-strategy` | 목록, 명시적 확인과 입력 버전 기반 저장, 재검증, 삭제. 기존 경로 및 RLS 적용. |

`intent`, `status`, `answer_status`, `result`, `tool_calls`, `citations`는 기존 호환 응답이다. `primary_intent`와 `secondary_intents`는 요청 분해를, `components`는 완료한 보조 답변을 제공한다. `workflow_status`는 완료·부분 완료·충돌/확인 필요·불가능·보류·오류·카탈로그 대기를 표현한다. `registration_scope`, `catalogue_scope`, `validation`, `context`, `trace`, `provider`도 반환한다. `trace.tasks`의 의존관계, 상태, 시작 시각, 실행 시간, 자료 버전을 화면에 사용할 수 있다.

미리보기에 `save_draft`가 있으면 해당 계획의 기존 저장 API를 호출할 수 있다. 사용자가 확인한 때에만 본문에 `confirmation: true`를 추가한다. 도구 실행 오류, 검증 실패, 미래 개설 대기, 신청 실패 복구에는 저장 초안을 제공하지 않는다. 이미 저장한 결과의 재검증 및 삭제는 기존 계획 패널에서 제공한다.

## 도구 등록부

`apps/api/agent_tools.py`가 현재 허용 목록이다. 실제 도구 사양은 `GET /v1/agent/tools`로 확인한다. 등록 도구는 공통 작업 입력과 출력 스키마를 검증한 뒤 기존 엔진의 도메인 모델을 호출한다. 마일리지 최적화는 대상 학기 카탈로그와 신청 유형에, 로드맵은 소유자 학사 진단에 의존한다. 통합 검증은 지시한 학기, 하드 조건, 동일 과목 중복, 학점, 광고된 공식 상한, 배분 총량 및 성공·실패 분반을 비교한다. 규정 근거 읽기가 실패하면 계산 결과에 별도 상태를 동반한다.

## Provider, 비용 및 개인정보

BASIC은 기존 결정적 도구만 사용한다. 내부 모의 Provider 계약에는 주 의도, 대상 학기, 허용 도구 식별자와 필수 작업·의존관계를 전달한다. 로컬 Ollama는 서버가 검증한 구조화 후보 및 공식 근거 ID를 선택한다. Plan·도구·수치 검증은 같은 DAG를 사용한다. 오류·초과·스키마 불일치에서 BASIC으로 전환한다. `provider.mode`, `status`, `local_calls`, `fallback`, `operations`로 이번 응답의 실행 상태를 확인한다. 외부 모델 운송은 비활성 상태다. [Provider 설정과 권한](LOCAL_LLM_PROVIDER.md)

학생 자료는 기존 사용자 인증과 RLS로 읽는다. 공개 지식 검색에 개인 학적을 넣지 않는다. 세션에 저장하는 데이터는 구조화한 조건 및 버전이다. 대화 원문, 인증값, 개인 성적 기록과 응답 전문을 복제하지 않는다. 공개 근거 링크는 HTTPS 연세대학교 호스트와 공식 공지 식별용 쿼리만 허용한다. 의료·재무 등 일반 상담이나 자유로운 외부 요청을 도구 실행으로 전환하지 않는다.

## Phase 15 UI 연동 계약

현재 `/study`는 도구별 미리보기와 보조 진단, 필수·선호 조건, 배분 초안, 신청 순서, 출처, 불확실성과 작업 상태를 연결한다. 후속 UI는 `catalogue_scope`와 `registration_scope`로 과거 모의 계획·미래 대기·조건부 신청을 구분하고, `validation`과 `save_draft`를 확인해 저장 동작을 표시한다. 후기 점수·실제 배정 확률·정원은 해당 FINAL의 승인·자료와 검증 입력이 마련된 때 연결한다.

## 보완 16 평가와 수정

자연어 평가에서 오전 제외 조건의 부정, 공강 요일 교체와 캠퍼스 제한 해제를 재현해 반영했다. 자격 확인·개인 학사정보 보호는 API와 RLS가 적용한다. 다른 사용자의 자료나 보호 설정 요청은 BASIC에서 도구 호출 없이 거부한다. 독립 작성 corpus의 첫 평가와 같은 corpus의 회귀는 별도로 기록한다. [검증 방법](REMEDIATION_16_VERIFICATION.md) · [측정 결과](REMEDIATION_16_REPORT.md)

목표 GPA 질의는 명시한 목표 평균과 추가 산입 학점을 읽고 `/v1/credits/goal`과 같은 계산기를 호출한다. 저장 및 결과 반영은 기존 사용자 확인 경로를 사용한다. [14-FINAL 검증](REMEDIATION_14_FINAL_REPORT.md)

## FINAL 06 요청·응답

POST /v1/agent/chat은 포탈 대조 요청에서만 portal_summary 및 portal_history의 구조화된 관측값을 사용한다. primary_intent, secondary_intents, components, workflow_status, trace, validation 및 사용자가 저장할 수 있는 검산 미리보기를 반환한다. GET /v1/agent/tools는 30개 등록 도구의 입력과 출력 스키마를 제공한다. 계획 변경은 기존 저장·활성화 API에서 확인한다. [도구 계약](FINAL_06_04_TOOL_REGISTRY.md)

## 요청 모드

응답의 `request_mode`는 공통 해석에서 판정한 요청 모드다. 가정 미리보기는 활성 계획 상태와 대화의 확정 조건을 보존한다. 기존 소유권, 저장 확인, revision 검증을 사용한다.
