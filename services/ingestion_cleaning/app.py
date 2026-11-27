"""
Ingestion + cleaning container.

TO-DO:
Triggered by the cron container's POST /run every 30 min.
1. Pulling of raw data (replace fetch_raw_data with your real source)
2. Adding the cleaning logic
3. Archives the cleaned batch to Azurite (Blob Storage emulator), which the
   data service reads
4. Publishes the archived batch's name to Service Bus for the model containers
"""

import asyncio
import io
import logging
import os
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import pandas as pd
import requests
from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient
from cleaning import clean_frame
from fastapi import FastAPI, HTTPException
from messaging import publisher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ingestion")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(publisher.wait_for_broker)
    logger.info("ingestion_cleaning: Service Bus reachable")
    yield


app = FastAPI(lifespan=lifespan)

# --- Config (override via env vars in docker-compose) ---
AZURE_CONN_STR = os.getenv(
    "AZURE_STORAGE_CONNECTION_STRING",
    # Well-known Azurite dev connection string — fine to hardcode as a
    # local-dev fallback, never use this in a real Azure deployment.
    "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
    "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
    "BlobEndpoint=http://azurite:10000/devstoreaccount1;",
)
CONTAINER_NAME = os.getenv("BLOB_CONTAINER_NAME", "data-archive")
INCOMING_SERVICE_URL = os.getenv("INCOMING_SERVICE_URL", "http://incoming:8000")

# === CONNECTIONS ===
"""
Connection to Azurite
"""
blob_service_client = BlobServiceClient.from_connection_string(AZURE_CONN_STR)


def get_container_client():
    container_client = blob_service_client.get_container_client(CONTAINER_NAME)
    try:
        container_client.create_container()
        logger.info("Created container '%s'", CONTAINER_NAME)
    except ResourceExistsError:
        pass
    return container_client


"""
Future connection to Redis for caching
"""


# === INGESTION ===
def fetch_raw_data():
    """
    Fetch raw data from the incoming service
    """
    resp = requests.get(f"{INCOMING_SERVICE_URL}/files/bundle", timeout=30)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()

    fetched = []
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        for filename in zf.namelist():
            fetched.append((filename, zf.read(filename)))
    return fetched


def ack_file(filename):
    """
    Tells the incoming service this file has been consumed, so it isn't re-pulled.
    """
    try:
        requests.delete(f"{INCOMING_SERVICE_URL}/files/{filename}", timeout=10)
    except requests.RequestException as e:
        logger.warning("Failed to ack %s (it may get re-pulled next run): %s", filename, e)


def publish(blob_name):
    """
    Tell detection, prediction and forecasting an archived batch is ready (a claim check, not the batch).
    """
    publisher.publish(CONTAINER_NAME, blob_name)


def process_batch(raw_files):
    """
    Process the current batch of pulled files
    """
    container_client = get_container_client()
    archived = []

    for filename, content in raw_files:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        blob_name = f"{timestamp}/{filename}"

        try:
            container_client.upload_blob(blob_name, content, overwrite=False)
        except Exception as e:
            logger.error("Failed to upload %s: %s", filename, e)
            raise HTTPException(status_code=500, detail=f"Failed to upload {filename}: {e}")

        # Publish before acking: if it fails, the file stays at the source and
        # is re-pulled next run instead of never reaching the models.
        try:
            publish(blob_name)
        except Exception as e:
            logger.error("Failed to publish %s: %s", blob_name, e)
            raise HTTPException(status_code=500, detail=f"Failed to publish {filename}: {e}")

        ack_file(filename)
        archived.append(blob_name)
        logger.info("Archived %s as %s", filename, blob_name)

    return archived


# === ENTRYPOINTS ===
@app.post("/ingest")
def ingest():
    """
    Assumption: we only fetch 1 file per run.
    """
    raw_files = fetch_raw_data()

    if not raw_files:
        logger.info("No new files fetched from incoming service")
        return {"archived": 0, "files": []}

    # Clean and archive the batch of raw files
    to_be_processed = []
    for filename, content in raw_files:
        logger.info("Processing file: %s", filename)
        try:
            raw_data = pd.concat([pd.read_csv(io.BytesIO(content))], ignore_index=True)
            cleaned = clean_frame(raw_data)
            cleaned_bytes = cleaned.to_csv(index=False).encode("utf-8")
            to_be_processed.append((filename, cleaned_bytes))
            logger.info("Cleaned %s into %d rows", filename, len(cleaned))
        except Exception as e:
            logger.error("Failed to clean %s: %s", filename, e)
            raise HTTPException(status_code=500, detail=f"Failed to clean {filename}: {e}")

    # Call the function to process and upload files
    archived = process_batch(to_be_processed)

    return {"archived": len(archived), "files": archived}


# ponytail: lists the whole container each reset. Fine for a demo archive; index by prefix if it grows.
@app.post("/demo/reset")
def demo_reset():
    """
    Hide demo injections from the data service: mark every `inject-` blob
    demo_reset=true (never deleted). Idempotent; returns how many were newly marked.
    """
    container_client = get_container_client()
    hidden = 0
    for blob in container_client.list_blobs(include=["metadata"]):
        metadata = dict(blob.metadata or {})
        if "inject-" not in blob.name or metadata.get("demo_reset") == "true":
            continue
        container_client.get_blob_client(blob.name).set_blob_metadata({**metadata, "demo_reset": "true"})
        hidden += 1
    logger.info("Hid %d demo injection(s)", hidden)
    return {"hidden": hidden}


# To check health
@app.get("/health")
def health():
    return {
        "status": "ok",
    }
