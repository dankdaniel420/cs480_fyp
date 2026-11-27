FROM python:3.13-slim
WORKDIR /app
COPY infra/local/messaging ./messaging
COPY services/prediction/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# The committed bundle, so a deployed image scores without a mount. A model
# promoted by the monitoring service (blob models/moe/current.json) replaces it at runtime.
COPY models/pyod/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib /app/models/
# The MoE pipeline itself, imported as `moe`, so scoring matches training.
COPY ml/pyod/moe.py services/prediction/app.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
