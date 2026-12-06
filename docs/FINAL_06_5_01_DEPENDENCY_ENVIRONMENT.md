# FINAL 06.5-01 · 잠금 Python 환경

Windows의 현재 실행은 사용자 계정으로 확인했다. 기본 셸 Python은 3.14.7, 전용 프로젝트는 3.12.4다. Python이 다르므로 각 명령에서 UV_PROJECT_ENVIRONMENT=.venv/final06-5를 설정한다. 사용자 보고의 .venv/dev 동기화 실패는 Pillow 네이티브 파일 os error 5다. 기존 가상환경의 ACL과 데이터는 건드리지 않았다.

uv 0.12.12, Node 26.7.0, npm 11.19.0, Docker Engine 29.9.3을 관측했다. Dockerfile의 uv 0.11.25와 잠금 명세는 유지한다. 전용 환경은 uv sync --locked --offline --python 3.12.4 --group planning --group dev --group collector-test로 54개 설치 항목을 검사했다.

OpenAI 2.54.0의 APIError, OR-Tools 9.15.6755의 cp_model, Pillow 13.0.0의 Image, FastAPI 0.165.0, Playwright 1.65.2 및 실제 제품의 Agent·로드맵·시간표·마일리지 import를 확인했다. Pillow 메모리 이미지와 CP-SAT도 실행했다. 기본 BASIC 환경에서 health 200, 비인증 Agent 요청 401을 확인했다. SDK import 과정의 외부 호출은 0회다. [진단 코드](../scripts/diagnose_final065.py) · [uv의 프로젝트 환경](https://docs.astral.sh/uv/concepts/projects/config/#project-environment-path)
