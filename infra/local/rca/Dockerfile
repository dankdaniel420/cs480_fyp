# RCA service. Build context is services/rca:
#   docker build -f infra/local/rca/Dockerfile services/rca
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini entrypoint.sh ./
COPY migrations ./migrations
COPY app ./app
# The fitted peer rules. Without them the service still runs, with peer
# warnings silently off, so the gap is easy to miss.
COPY data ./data

RUN chmod +x entrypoint.sh \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read()"

# entrypoint.sh runs `alembic upgrade head` when DATABASE_URL is set, then uvicorn.
CMD ["./entrypoint.sh"]
