# FINAL 06.5 · 독립 재현

## 사전 도구

Python 3.12, uv, Node 24 이상 27 미만, npm 11 이상, Supabase CLI 3.4.0, Docker Engine 및 Microsoft Edge를 준비한다. 다른 브라우저 채널은 --channel로 명시한다. 잠금 파일의 wheel 및 이미지가 캐시에 없으면 패키지·이미지 레지스트리 연결이 필요하다. Supabase CLI는 PATH에서 찾을 수 있어야 한다. 원격 또는 연결된 Supabase는 사용할 필요가 없다. [Supabase CLI 3.4.0 설치](https://github.com/supabase/cli/blob/v3.4.0/README.md)

ZIP을 빈 폴더에 푼 뒤 REVIEW_INDEX.md와 MANIFEST.json을 확인한다. 기존 서비스의 .env, 데이터 디렉터리, venv 또는 볼륨을 복사할 필요가 없다.

## Windows PowerShell

~~~powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv/final06-5'
$env:LLM_MODE = 'BASIC'
$env:ENABLE_EXTERNAL_AI_PROCESSING = 'false'
$env:FINAL01_OPENAI_BROWSER = '0'
$env:FINAL065_STACK_SUFFIX = 'review1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_OFFLINE = '1'
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
uv sync --locked --python 3.12 --group planning --group dev --group collector-test
uv run --no-sync python -m scripts.diagnose_final065
uv run --no-sync python -m scripts.evaluate_final065 docs/evaluation/final065_agent_cases.jsonl agent.json
uv run --no-sync python -I scripts/validate_final065.py docs/evaluation/final065_agent_cases.jsonl agent.json agent-score.json
uv run --no-sync python -m scripts.evaluate_final065_roadmaps roadmaps.json
uv run --no-sync python -m scripts.final065_supabase test start
uv run --no-sync python -m scripts.final065_supabase test migrate
uv run --no-sync python -m scripts.final065_supabase test test-db
uv run --no-sync python -m scripts.final065_supabase dev start
uv run --no-sync python -m scripts.final065_supabase dev migrate
uv run --no-sync python -m scripts.final065_supabase dev seed
uv run --no-sync python -m scripts.seed_final065_catalogue
uv run --no-sync python -m scripts.evaluate_final065_api api-200.json
npm.cmd --prefix apps/web ci --no-audit --no-fund
uv run --no-sync python -m scripts.evaluate_final065_edge edge-40.json
~~~

## Linux

~~~sh
export UV_PROJECT_ENVIRONMENT=.venv/final06-5 LLM_MODE=BASIC ENABLE_EXTERNAL_AI_PROCESSING=false
export FINAL01_OPENAI_BROWSER=0 FINAL065_STACK_SUFFIX=review1 TRANSFORMERS_OFFLINE=1 HF_HUB_OFFLINE=1
unset OPENAI_API_KEY
uv sync --locked --python 3.12 --group planning --group dev --group collector-test
uv run --no-sync python -m scripts.diagnose_final065
uv run --no-sync python -m scripts.evaluate_final065 docs/evaluation/final065_agent_cases.jsonl agent.json
uv run --no-sync python -I scripts/validate_final065.py docs/evaluation/final065_agent_cases.jsonl agent.json agent-score.json
uv run --no-sync python -m scripts.evaluate_final065_roadmaps roadmaps.json
uv run --no-sync python -m scripts.final065_supabase test start
uv run --no-sync python -m scripts.final065_supabase test migrate
uv run --no-sync python -m scripts.final065_supabase test test-db
uv run --no-sync python -m scripts.final065_supabase dev start
uv run --no-sync python -m scripts.final065_supabase dev migrate
uv run --no-sync python -m scripts.final065_supabase dev seed
uv run --no-sync python -m scripts.seed_final065_catalogue
uv run --no-sync python -m scripts.evaluate_final065_api api-200.json
npm --prefix apps/web ci --no-audit --no-fund
uv run --no-sync python -m scripts.evaluate_final065_edge edge-40.json
~~~

## 결과 해석

| 수준 | 명령 및 범위 |
|---|---|
| 1 | PORTABLE의 python -I 명령. 기존 저장 결과와 독립 검산기를 함께 제공한다. 실패한 사례가 있는 계약은 검산 점수를 그대로 반환한다. |
| 2 | 실제 제품의 해석기·실행 그래프와 합성 어댑터 1,000건. 별도 로드맵 명령은 실제 솔버와 합성 입력 66개를 사용한다. |
| 3 | 격리된 Supabase Auth와 DB, FastAPI TestClient 및 실제 학사 도구. 합성 카탈로그 64분반 및 공식 규칙을 표현한 합성 인덱스를 사용한다. |
| 4 | 실제 로컬 HTTP 서버, Edge 및 UI의 제품 응답 확인. 브라우저 실행 시 다른 Next 빌드와 작업 디렉터리를 공유하지 않는다. |

보호 학적과 4,230분반 원본의 반복 평가에는 기존 로컬 권한이 필요하다. 공유본의 축소 카탈로그 결과를 해당 원본 검증에 합산하지 않는다. 실제 Provider 호출에는 별도 승인이 필요하다. 런타임 wheel과 Docker 이미지 재배포 권한을 일괄 확인하지 못해 OFFLINE_RUNTIME ZIP은 생략한다. 의존성은 uv.lock과 supabase/supabase.lock, npm 잠금으로 확보할 수 있다.

권한 오류가 생기면 전용 작업 폴더에서 Python 선택과 사용 중인 파일을 확인한다. 기존 환경이나 Docker 볼륨의 삭제·초기화로 해결할 필요는 없다. 독립 폴더에서 같은 호스트의 다운로드 캐시를 쓰는 검증과 별도 OS 검증을 구분한다.
