FROM python:3.13-slim
WORKDIR /app

# CPU-only torch first: the default wheel pulls several GB of CUDA libraries
# this service can't use. requirements.txt's torch pin then finds it installed.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.0
COPY services/detection/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY infra/local/messaging ./messaging
# The trained model (ml/tranad/tranad.ipynb), 55 KB: weights, scaling and alarm lines.
COPY models/tranad/tranad.pt ./
COPY services/detection/app.py services/detection/tranad.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
