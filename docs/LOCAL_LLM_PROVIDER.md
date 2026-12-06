# Ollama 로컬 Agent 운영과 응답 계약

이 문서는 `remediation-14-final` 당시 실험의 재현 기록이다. FINAL-01 앱의 활성 경로는 BASIC과 HYBRID_OPENAI이며, 아래 Ollama 실행 설정은 해당 역사 체크포인트에만 적용된다. [현재 Provider](OPENAI_PROVIDER.md)

BASIC은 기존 결정적 도구를 실행한다. HYBRID는 일반 요청에 BASIC을 사용하고 정규화된 해석 후보나 공식 근거 선택이 필요한 경우 로컬 모델을 사용한다. LOCAL_LLM은 지원하는 요청의 의도 선택에 로컬 모델을 사용한다. 화면에는 설정한 모드와 응답마다 적용한 실제 모드를 표시한다.

| 환경변수 | 기본값 또는 범위 |
| --- | --- |
| `LLM_MODE` | `BASIC`, `HYBRID`, `LOCAL_LLM`. 기본 `BASIC` |
| `LLM_BASE_URL` | `http://127.0.0.1:11434`. 숫자 루프백 주소와 포트 |
| `LLM_MODEL` | 기본 `qwen3:4b`. 검증 가능한 `qwen3:1.7b`, `qwen3:8b`도 지정 가능 |
| `LLM_MODEL_DIGEST` | 4B 기본 검증 해시는 기포함. 다른 태그는 검증한 로컬 GGUF 매니페스트 SHA-256 설정 |
| `LLM_TIMEOUT_SECONDS` | 22초, 2~60초 허용 |
| `LLM_MAX_CONTEXT` | 2,048 기본. 4,096 또는 8,192 선택 가능 |
| `LLM_CPU_THREADS`, `LLM_THINKING_ENABLED` | 4, `false` |

API는 설치된 태그의 GGUF 유형과 리비전을 확인하고 동일 루프백 프로세스의 `/api/chat`을 호출한다. 프록시·리디렉션을 자동 추종하지 않는다. 출력은 호출당 32토큰이며 API 프로세스당 로컬 모델 요청은 1개다. 이미 요청 중이면 BASIC으로 응답한다. 외부 생성형 Provider는 비활성 상태다. [Ollama 구조화 출력](https://docs.ollama.com/capabilities/structured-outputs)

설치된 Ollama 프로세스를 재사용한다. 운영자가 앱 전체에서 클라우드 기능도 끄려면 Ollama 설정의 `disable_ollama_cloud` 또는 Ollama 프로세스의 `OLLAMA_NO_CLOUD=1`을 적용하고 재기동 로그를 확인한다. [Ollama Windows 실행](https://docs.ollama.com/windows) · [클라우드 비활성화](https://docs.ollama.com/faq)

## 요청과 도구

프롬프트에는 학사 표현, 학기와 학점 단위, 지원 학정번호 및 서버가 검증한 상태 변경 후보를 투영한다. 인증 토큰, 프로필·세션 ID, 학적 원문, 개인 성적과 비공개 후기 수치는 전달 대상에서 제외한다. 공식 답변은 서버가 고른 공식 근거와 모델이 선택한 근거 ID 또는 검증 문구를 연결한다. 사용자 계산 수치·요건 충족·저장 결정은 서버에서 확정한다.

모델 출력을 파싱한 뒤 허용 선택지와 대조한다. 기존 Registry에서 계획을 만들고 DAG·사용자 인증·RLS를 적용한다. 마일리지와 시간표는 D73 및 기존 결정적 최적화와 검증 경로를 사용한다. 모호한 과목명은 공식 학정번호나 명칭 확인을 요청한다. 모델 출력이 없어도 확인된 필수조건을 적용한다.

Ollama 스트림은 서버에서 구조와 완료 상태를 먼저 확인한다. 브라우저는 그 결과를 렌더링한다. 내부 추론과 미완료 모델 텍스트는 응답에 포함하지 않는다. 오류 코드·토큰 수·지연을 응답 메타데이터에 기록한다. [Agent API](INTEGRATED_AGENT_API.md)

## 실행

기존 `serve-api`와 `serve-web`을 사용한다. API PowerShell에서 모드를 지정하면 별도로 사용자 `.env`를 편집할 필요가 없다.

~~~powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv\dev'
$env:LLM_MODE = 'HYBRID'
uv run --locked python -m scripts.local_supabase serve-api
~~~

Ollama가 꺼지거나 검증 가능한 모델이 없으면 같은 Agent 경로에서 BASIC 결과를 받는다. 요청의 실제 모드와 공식 출처·구조화 결과는 `/study`에서 확인한다. [14-FINAL 결과](REMEDIATION_14_FINAL_REPORT.md)

실측한 경량 1.7B를 선택하려면 같은 API PowerShell에서 `LLM_MODEL=qwen3:1.7b`와 `LLM_MODEL_DIGEST=8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`를 함께 지정한다. 태그가 갱신되면 공식 모델과 다운로드한 로컬 리비전을 대조한 후 검증값을 갱신한다.
