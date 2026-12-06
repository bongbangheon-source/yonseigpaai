# OpenAI Provider

FINAL-01의 서비스 모드는 `BASIC`과 `HYBRID_OPENAI`다. 외부 호출을 쓰려면 서버에 `LLM_MODE=HYBRID_OPENAI`, `ENABLE_EXTERNAL_AI_PROCESSING=true`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BUDGET_SCOPE`, `AI_LEDGER_SERVICE_KEY`를 설정한다. 브라우저에는 키를 제공하지 않는다. 실제 호출은 인증·소유권 확인 뒤에 그 요청의 사용자 동의와 공유 원장 예약을 요구한다.

`final01_test`는 숫자 루프백 프로젝트와 승인된 단일 합성 계정 ID `OPENAI_SYNTHETIC_ACCOUNT`만 허용한다. 운영 범위에는 `APP_ENV=production`, 별도 `production` 정책과 운영 동의 처리가 필요하다. 마이그레이션은 운영 범위를 비활성 상태로 둔다. 기본 BASIC은 외부 키를 요구하지 않는다.

| 2026-12-04 실험 이력 | 입력 | 캐시 읽기 / 쓰기 | 출력 |
| --- | ---: | ---: | ---: |
| `gpt-6-luna` | $0.10 | $0.01 / $0.125 | $0.50 |
| `gpt-5.4-mini-2026-03-17` | $0.75 | $0.075 / 별도 확인되지 않음 | $4.50 |

가격 단위는 100만 토큰당 USD이며 표준 처리 기준이다. 당시 두 모델은 Responses API 엄격 구조화 출력을 지원한다. 추론은 `none`으로 설정했다. 추론 토큰은 사용량의 출력 부분에 포함하며 이중 산입하지 않는다. GPT-5.4 nano는 종료 예정이어서 제외했다. [Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) · [5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [종료 일정](https://developers.openai.com/api/docs/deprecations)

공식 Python SDK, 고정 OpenAI HTTPS 호스트, 리디렉션·환경 프록시 미사용, 12초 타임아웃과 자동 재시도 0을 적용했다. `store=false`는 Responses 리소스 저장을 비활성화한다. 제공자의 모든 데이터 보존 의무가 사라지는 설정은 아니다. 원문·수치·학정번호·학생 식별값과 결과는 외부 프롬프트에 넣지 않는다. [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) · [구조화 출력](https://developers.openai.com/api/docs/guides/structured-outputs)

로컬 합성 호출 재현 명령은 `python -m scripts.verify_final01_openai --live-synthetic`다. 호출은 이전 테스트 정산을 보존하는 동일 로컬 원장을 사용한다. 일반 회귀는 BASIC이고 유료 호출은 명시적 합성 실행에서만 선택한다. 이전 Ollama·Gemini 실험 문서와 Mock은 이력으로 보존했다.

## Luna 단일 운영 계약

2026-12-05 이후 활성 모델은 `gpt-6-luna` 한 개다. 다른 모델 ID는 BASIC으로 전환하며 원장도 신규 예약을 거부한다. 이전 모델의 가격과 청구 이력은 보존한다. Luna 표준 단가는 기존 원장 가격 버전과 같다. 출력 128토큰 요청 한도는 서비스 정책이며 모델의 출력 한도는 128,000토큰이다. 모델 추론 설정은 `none`을 사용하며, 사용량 응답의 추론 토큰은 출력에 포함해 별도 중복 과금하지 않는다. [공식 모델 카드](https://developers.openai.com/api/docs/models/gpt-6-luna) · [응답 계약](https://developers.openai.com/api/reference/resources/responses/methods/create)
