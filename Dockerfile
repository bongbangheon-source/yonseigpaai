FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production LLM_MODE=BASIC
RUN python -m pip install --no-cache-dir uv==0.11.25
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --group planning
COPY apps/api ./apps/api
COPY scripts/import_catalog.py ./scripts/import_catalog.py
COPY ml/review_labels.py ./ml/review_labels.py
COPY collectors/yonsei/room_capacity.py ./collectors/yonsei/room_capacity.py
USER 65532:65532
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "25"]
