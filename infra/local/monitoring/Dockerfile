# Monitoring service. Build context is the repo root, for the messaging package
# and the MoE pipeline it shares with prediction:
#   docker build -f infra/local/monitoring/Dockerfile .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY services/monitoring/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY infra/local/messaging ./messaging
# The pipeline retrains and scores with, and the bundle prediction serves until a promotion.
COPY ml/pyod/moe.py ./
COPY models/pyod/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib /app/models/
COPY services/monitoring/alembic.ini services/monitoring/entrypoint.sh ./
COPY services/monitoring/migrations ./migrations
COPY services/monitoring/app ./app

RUN chmod +x entrypoint.sh \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read()"

# entrypoint.sh runs `alembic upgrade head` when DATABASE_URL is set, then uvicorn.
CMD ["./entrypoint.sh"]
