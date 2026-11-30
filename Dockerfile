# The review service (service/ + reviewer/) for Cloud Run. Nothing else goes in the image:
# no benchmark cases, results, field-test data or .env (see .dockerignore).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY reviewer/ reviewer/
COPY service/ service/

RUN useradd --system --uid 10001 app
USER app

# Cloud Run sets PORT. The token, key and model come from the environment (Secret Manager
# for the two secrets); the service refuses to start without a token.
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn service.app:app --host 0.0.0.0 --port ${PORT}"]
