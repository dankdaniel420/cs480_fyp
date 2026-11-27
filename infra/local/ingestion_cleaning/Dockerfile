FROM python:3.13-slim
WORKDIR /app
COPY infra/local/messaging ./messaging
COPY services/ingestion_cleaning/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/ingestion_cleaning/app.py services/ingestion_cleaning/cleaning.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
