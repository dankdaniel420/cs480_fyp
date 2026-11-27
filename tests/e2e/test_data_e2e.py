"""
The whole read path, for real: a CSV lands in the incoming service, the
cleaning service cleans and archives it to Azurite, and the data service
serves it back as host metrics.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import INCOMING_DIR, wait_until

HOST = "9001.tst.domain.net"


def _splunk_csv() -> str:
    """Two samples inside one 15-minute bucket, so cleaning has something to average."""
    bucket = (datetime.now(timezone.utc) - timedelta(minutes=20)).replace(minute=0, second=0, microsecond=0)
    rows = [
        f"{(bucket + timedelta(minutes=1)).isoformat()},50,4,10",
        f"{(bucket + timedelta(minutes=8)).isoformat()},60,5,10",
    ]
    header = f"_time,Avg_CPU: {HOST},memUsedGB: {HOST},memTotalGB: {HOST}"
    return "\n".join([header, *rows]) + "\n"


@pytest.fixture(scope="module")
def ingested(ingestion_url: str, data_url: str) -> str:
    """Drop a file in, trigger one cycle, wait for the data service to see the host."""
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    dropped = INCOMING_DIR / f"e2e-{uuid.uuid4().hex[:8]}.csv"
    dropped.write_text(_splunk_csv())

    try:
        response = httpx.post(f"{ingestion_url}/ingest", timeout=60.0)
        assert response.status_code == 200, response.text
        assert response.json()["archived"] >= 1, "cleaning service archived nothing"
    finally:
        dropped.unlink(missing_ok=True)  # the service acks by deleting; be sure either way

    # The data service caches its blob listing (DATA_BLOB_REFRESH_SECONDS).
    wait_until(
        lambda: any(entry["host"] == HOST for entry in httpx.get(f"{data_url}/hosts", timeout=10.0).json()),
        what=f"{HOST} to appear in /hosts",
    )
    return HOST


def test_health_and_readiness(data_url: str):
    assert httpx.get(f"{data_url}/health").json()["status"] == "ok"

    ready = httpx.get(f"{data_url}/health/ready", timeout=10.0)
    assert ready.status_code == 200, ready.text
    assert ready.json()["status"] == "ready"


def test_ingested_host_is_listed_with_its_site(ingested: str, data_url: str):
    hosts = httpx.get(f"{data_url}/hosts", timeout=10.0).json()

    host = next(entry for entry in hosts if entry["host"] == ingested)
    assert host["site"] == "tst"


def test_cleaned_values_survive_the_round_trip(ingested: str, data_url: str):
    since = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    response = httpx.get(
        f"{data_url}/hosts/{ingested}/metrics",
        params={"metrics": "Avg_CPU,memUsedPct", "since": since},
        timeout=10.0,
    )
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["metrics"] == ["Avg_CPU", "memUsedPct"]
    # A metric the feed did not carry for a bucket is left out of that row.
    points = [point for point in body["points"] if "Avg_CPU" in point]
    assert points, "no points came back for the ingested bucket"
    # (50 + 60) / 2, and the derived 4.5/10 utilisation the raw feed never carried.
    assert points[-1]["Avg_CPU"] == pytest.approx(55.0)
    assert points[-1]["memUsedPct"] == pytest.approx(45.0)


def test_latest_reading_includes_the_ingested_host(ingested: str, data_url: str):
    latest = httpx.get(f"{data_url}/metrics/latest", timeout=10.0).json()

    reading = next(entry for entry in latest if entry["host"] == ingested)
    assert reading["values"]["Avg_CPU"] == pytest.approx(55.0)


def test_unknown_host_and_metric_return_the_shared_error_shape(ingested: str, data_url: str):
    missing = httpx.get(f"{data_url}/hosts/nope.xxx.domain.net/metrics", timeout=10.0)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert missing.headers["X-Request-ID"]

    bad_metric = httpx.get(f"{data_url}/hosts/{ingested}/metrics", params={"metrics": "Nope"}, timeout=10.0)
    assert bad_metric.status_code == 422
    assert bad_metric.json()["error"]["code"] == "invalid_request"
