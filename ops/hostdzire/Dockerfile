# School ERP backend (FastAPI).
# Build from the repository root:
#   docker build -f ops/hostdzire/Dockerfile --build-arg RELEASE_GIT_SHA=<full sha> backend
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

# The commit is part of the image, so /health reports what is running rather than what .env claims.
ARG RELEASE_GIT_SHA
RUN echo "$RELEASE_GIT_SHA" | grep -Eq '^[0-9a-f]{40}$' \
      || { echo "RELEASE_GIT_SHA must be a full commit SHA" >&2; exit 1; } \
 && echo "$RELEASE_GIT_SHA" > /app/.release-sha
LABEL org.opencontainers.image.revision=$RELEASE_GIT_SHA \
      org.opencontainers.image.title="school-erp-backend"

RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /var/lib/instituteera/documents /var/lib/instituteera/data /var/lib/instituteera/backups \
 && chown -R appuser:appuser /app /var/lib/instituteera

USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/health || exit 1

# Set here, after any env_file, so an old RELEASE_GIT_SHA in .env cannot override the image.
CMD ["sh", "-c", "RELEASE_GIT_SHA=$(cat /app/.release-sha) exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
