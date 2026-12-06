# FINAL 06.5 FIX 2 독립 재현

최종 `REVIEW_FINAL_06_5_FIX_2_REPRODUCIBLE.zip`을 빈 폴더에 풀고 그 폴더에서 실행한다. `MANIFEST.json`은 커밋과 항목별 공유용 해시를 기록한다. `repro-evidence.json`은 ZIP 외부에 두고 실제 검증한 최종 ZIP의 SHA-256과 명령별 종료 코드·결과를 기록한다. 검증 이후 ZIP을 다시 만들면 새 ZIP의 재현 증거가 필요하다.

## 1. 저장 결과 검산

표준 Python만 필요하다. `PORTABLE`에는 과거 실패 목록, 최초 독립 지표와 최종 독립 평가, 실제 API의 합성 표본 기록과 독립 검산기가 있다. 실제 엔진을 다시 실행하는 단계는 아래에 있다.

```text
python -I scripts/validate_final065.py docs/evaluation/final065fix2r10_agent_cases.jsonl artifacts/private/final06-5-fix2/round-010/agent-observed.json agent-verified.json
python -I scripts/validate_final05_fix_language.py docs/evaluation/final065fix2r10_language_cases.jsonl artifacts/private/final06-5-fix2/round-010/language-observed.json language-verified.json
python -m scripts.validate_final065_fix docs/evaluation/final065fix2r10_language_cases.jsonl artifacts/private/final06-5-fix2/round-010/language-observed.json corrected-verified.json
```

## 2. Windows 잠금 환경

Python 3.12.4, uv, Docker Engine, 잠금과 일치하는 Supabase CLI, Node와 npm, 설치된 Edge가 필요하다. 다른 프로젝트의 가상환경이나 `.env`를 복사하지 않는다. 공유용 SQL은 합성 학적만 사용한다.

```powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv/final06-5'
$env:LLM_MODE = 'BASIC'
$env:ENABLE_EXTERNAL_AI_PROCESSING = 'false'
$env:FINAL01_OPENAI_BROWSER = '0'
$env:FINAL065_STACK_SUFFIX = 'fix2review'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_OFFLINE = '1'
$env:NEXT_TELEMETRY_DISABLED = '1'
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
uv sync --locked --python 3.12.4 --group planning --group dev --group collector-test
uv run --no-sync python -m scripts.diagnose_final065
```

설치 파일이 호스트 캐시에 있으면 `uv sync`에 `--offline`을 추가할 수 있다. Windows의 기존 Pillow 파일 잠금이 있으면 빈 폴더에서 전용 경로를 다시 선택한다. Docker 연결 오류는 해당 터미널에서 `docker version`과 `supabase --version`을 확인한다. 다른 로컬 프로젝트와 이름이 겹치면 자신이 사용하는 신규 suffix를 지정한다. 기존 볼륨에는 삭제나 리셋을 수행하지 않는다.

## 3. Linux 잠금 환경

아래 명령은 동일 잠금 파일을 사용한다. Linux 별도 실제 실행 결과가 없는 경우에는 sidecar에서 미검증으로 확인한다. Edge 채널을 실행할 경우 해당 호스트에 설치된 Microsoft Edge가 필요하다.

```bash
export UV_PROJECT_ENVIRONMENT=.venv/final06-5 LLM_MODE=BASIC ENABLE_EXTERNAL_AI_PROCESSING=false
export FINAL01_OPENAI_BROWSER=0 FINAL065_STACK_SUFFIX=fix2review TRANSFORMERS_OFFLINE=1 HF_HUB_OFFLINE=1
export NEXT_TELEMETRY_DISABLED=1
unset OPENAI_API_KEY
uv sync --locked --python 3.12.4 --group planning --group dev --group collector-test
uv run --no-sync python -m scripts.diagnose_final065
```

## 4. 제품 파서·솔버, 합성 API·DB, 웹

같은 환경에서 아래 명령을 순서대로 실행한다.

```text
uv run --no-sync python -m scripts.evaluate_final065 docs/evaluation/final065fix2r10_agent_cases.jsonl agent.json
uv run --no-sync python -m scripts.evaluate_final05_fix_language docs/evaluation/final065fix2r10_language_cases.jsonl language.json
uv run --no-sync python -m scripts.evaluate_final065_roadmaps roadmaps.json
uv run --no-sync python -m scripts.final065_supabase test start
uv run --no-sync python -m scripts.final065_supabase test migrate
uv run --no-sync python -m scripts.final065_supabase test test-db
uv run --no-sync python -m scripts.final065_supabase dev start
uv run --no-sync python -m scripts.final065_supabase dev seed
uv run --no-sync python -m scripts.seed_final065_catalogue
uv run --no-sync python -m scripts.evaluate_final065_fix_api api-smoke.json --smoke
npm --prefix apps/web ci --no-audit --no-fund
uv run --no-sync python -m scripts.evaluate_final065_edge edge.json
```

이 가이드의 기본 로드맵 재현은 공유 가능한 66개 신규 합성 사례를 실행한다. 추가 66개에 사용한 이전 로컬 카탈로그와 보호 학적은 ZIP에 포함하지 않는다. 실제 API 200건을 재실행하려면 `--smoke`를 생략한다. 두 API 수집은 합성 계정과 실제 제품 함수를 사용한다. 저장 결과 검산기는 저장 출력의 일치와 상태 계약을 평가한다. 제품 실행, 데이터베이스, 브라우저는 별도 레벨이다. 공개 배포, 실제 외부 Provider, Linux와 독립 호스트의 성공 여부는 해당 환경의 새 검증이 필요하다.
