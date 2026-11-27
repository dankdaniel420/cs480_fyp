"""
The detection path, for real: a CSV lands in the incoming service, the cleaning
service publishes it on Service Bus, the detection service scores its newest bucket
with the committed TranAD model and sends the anomalous host to the judge.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import INCOMING_DIR, wait_until

# A host the model was trained on: it only scores those.
HOST = "0236.zur.domain.net"


def _splunk_csv() -> str:
    """Three hours of one host at ordinary levels, then a wait time far past anything seen in training."""
    start = (datetime.now(timezone.utc) - timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
    rows = [
        f"{(start + timedelta(minutes=15 * i)).isoformat()},{40 + i % 5},{1e5 if i == 11 else 0.6},{0.9 + i % 3 / 10}"
        for i in range(12)
    ]
    return "\n".join([f"_time,Avg_CPU: {HOST},Avg Wait: {HOST},LoadAvg: {HOST}", *rows]) + "\n"


@pytest.fixture(scope="module")
def batch(ingestion_url: str, detection_url: str) -> str:
    """Drop the file in, trigger one cycle, and return the archived blob name (the batch id)."""
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    dropped = INCOMING_DIR / f"e2e-{uuid.uuid4().hex[:8]}.csv"
    dropped.write_text(_splunk_csv())
    try:
        response = httpx.post(f"{ingestion_url}/ingest", timeout=60.0)
        assert response.status_code == 200, response.text
        files = response.json()["files"]
        assert len(files) == 1, files
    finally:
        dropped.unlink(missing_ok=True)
    return files[0]


def test_the_spike_is_scored_over_the_line(batch: str, detection_url: str):
    health = wait_until(
        lambda: (h := httpx.get(f"{detection_url}/health", timeout=5.0).json())["last_batch"] == batch and h,
        what=f"detection to score {batch}",
    )
    assert HOST in health["over"] and HOST in health["flagged"], health


def test_the_judge_gets_the_anomalous_host(batch: str, judge_url: str):
    def detection_verdict():
        verdicts = httpx.get(f"{judge_url}/verdicts", timeout=10.0).json()
        return next((v for v in verdicts if v["source_id"] == batch and v["source_service"] == "detection"), None)

    verdict = wait_until(detection_verdict, what=f"a detection verdict for {HOST}")
    assert verdict["verdict"] == "confirmed", verdict["reason"]
    assert "TranAD" in verdict["reason"] and "Avg Wait" in verdict["reason"]
