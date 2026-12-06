# FINAL 07-19 · 독립 재현과 RELEASE PREP 판정

검토 ZIP은 `MANIFEST.json`에 제품 커밋, `apps` 트리, 프로젝트 상대 경로와 파일별 SHA-256을 담는다. 기존 보호 학적과 실사용 DB는 공유본에서 제외한다. 실행 결과는 외부 `repro-evidence.json`에 해당 ZIP의 해시와 계층별 종료 코드를 연결한다. ZIP을 다시 빌드하면 새 파일을 직접 풀어 재검증한다.

## 1. 기준 확인

새 작업 폴더에 REPRODUCIBLE ZIP을 푼다. `review-packages.json`의 ZIP SHA-256과 파일 자체의 SHA-256을 먼저 비교한다. Windows에서는 `Get-FileHash -Algorithm SHA256 <zip>`, Linux에서는 `sha256sum <zip>`을 사용한다. 다음 명령을 압축 해제 폴더에서 실행한다.

```text
python -I scripts/verify_final07_archive.py .
python -I scripts/validate_final065.py evaluation/phase-18/holdout-h3/agent-h3.jsonl evaluation/phase-18/holdout-h3/agent-observed.json agent-verified.json
python -I scripts/validate_final05_fix_language.py evaluation/phase-18/holdout-h3/language-h3.jsonl evaluation/phase-18/holdout-h3/language-observed.json language-verified.json
```

## 2. 제품 엔진 실행

Python 3.12.4, uv, Docker Engine, Supabase CLI 3.4.0, Node.js 및 npm이 필요하다. Edge 검증에는 Microsoft Edge가 필요하다. 압축 해제본에서는 `supabase --version`으로 현재 터미널이 3.4.0을 실행하는지 확인한다. 기존 프로젝트에서 환경 파일, 가상환경, DB 볼륨을 복사할 필요가 없다. 설치 캐시를 보유한 환경에서는 `uv sync`에 `--offline`을 추가할 수 있다.

Windows PowerShell

```powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv/final07-review'
$env:LLM_MODE = 'BASIC'
$env:ENABLE_EXTERNAL_AI_PROCESSING = 'false'
$env:FINAL065_STACK_SUFFIX = 'f07review'
$env:FINAL01_OPENAI_BROWSER = '0'
$env:NEXT_TELEMETRY_DISABLED = '1'
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
uv sync --locked --python 3.12.4 --group planning --group dev --group collector-test
```

Linux

```bash
export UV_PROJECT_ENVIRONMENT=.venv/final07-review LLM_MODE=BASIC ENABLE_EXTERNAL_AI_PROCESSING=false
export FINAL065_STACK_SUFFIX=f07review FINAL01_OPENAI_BROWSER=0 NEXT_TELEMETRY_DISABLED=1
unset OPENAI_API_KEY
uv sync --locked --python 3.12.4 --group planning --group dev --group collector-test
```

두 운영체제에서 다음 명령으로 실제 파서와 CP-SAT을 검증한다.

```text
uv run --no-sync python -m scripts.diagnose_final065
uv run --no-sync python -m scripts.evaluate_final065 evaluation/phase-18/holdout-h3/agent-h3.jsonl agent-replay.json
uv run --no-sync python -m scripts.evaluate_final05_fix_language evaluation/phase-18/holdout-h3/language-h3.jsonl language-replay.json
```

## 3. 합성 DB와 API

`FINAL065_STACK_SUFFIX`는 실행 중인 프로젝트와 겹치지 않게 정한다. CLI의 로컬 상태와 프로젝트 이름을 확인한 후 실행한다.

```text
uv run --no-sync python -m scripts.final065_supabase test start
uv run --no-sync python -m scripts.final065_supabase test migrate
uv run --no-sync python -m scripts.final065_supabase test test-db
uv run --no-sync python -m scripts.final065_supabase test seed
uv run --no-sync python -m scripts.seed_final065_catalogue --kind test
uv run --no-sync python -m scripts.final065_supabase dev start
uv run --no-sync python -m scripts.final065_supabase dev seed
uv run --no-sync python -m scripts.seed_final065_catalogue
uv run --no-sync python -m scripts.evaluate_final065_fix_api api-replay.json
```

## 4. 실제 웹과 사용자 여정

잠금 파일로 프론트 의존성을 설치하고 제품 웹 빌드에 연결된 Edge 시험을 실행한다. 브라우저의 DB는 합성 학적만 사용하는 별도 로컬 프로젝트다.

```text
npm --prefix apps/web ci --no-audit --no-fund
uv run --no-sync python -m scripts.evaluate_final065_edge edge-replay.json
uv run --no-sync python -m scripts.verify_final07_auth_browser auth-replay.json --stack-suffix f07review --journeys journey-replay.json
uv run --no-sync python -m scripts.verify_final07_auth_browser mobile-replay.json --stack-suffix f07review --records --screenshots ui-replay
```

PowerShell 실행 정책으로 `npm` 호출이 막히면 같은 명령의 실행 파일을 `npm.cmd`로 지정한다. 로컬 npm 캐시가 준비된 경우 설치에 `--offline`을 추가할 수 있다.

## 5. 로컬 프로덕션 빌드와 동시 요청

```text
npm --prefix apps/web run build
uv run --no-sync python -m scripts.benchmark_final07_http load-replay.json --stack-suffix f07review --smoke --diagnostic-users 5
```

대표 동시 요청은 새 압축 해제본의 운영 방식 확인에 사용한다. 제품 성능 판정에는 고정된 횟수와 지속 시간을 모두 만족한 별도 부하 결과를 사용한다. Linux, 독립 호스트, 공개 배포, 운영 인프라는 각각 실제 실행 증거가 있는 경우에만 검증 완료로 기록한다.
