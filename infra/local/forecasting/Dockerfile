FROM python:3.13-slim
WORKDIR /app

# CPU-only torch first: the default wheel pulls several GB of CUDA libraries
# this service can't use. chronos-forecasting then finds it already installed.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.0
COPY services/forecasting/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chronos-2's weights (~460 MB) go into the image, pinned to a revision, so a
# container start never downloads them and the model can't change underneath.
# The service loads the same revision offline.
ENV HF_HOME=/app/hf \
    MODEL_ID=amazon/chronos-2 \
    MODEL_REVISION=29ec3766d36d6f73f0696f85560a422f50e8498c
RUN python -c "import os; from huggingface_hub import snapshot_download; snapshot_download(os.environ['MODEL_ID'], revision=os.environ['MODEL_REVISION'])"
ENV HF_HUB_OFFLINE=1

COPY infra/local/messaging ./messaging
COPY services/forecasting/app.py services/forecasting/forecast.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
