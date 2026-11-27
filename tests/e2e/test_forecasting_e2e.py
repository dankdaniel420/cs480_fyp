"""
The forecasting path, for real: a CSV lands in the incoming service, the
cleaning service publishes it to Service Bus, the forecasting service runs
Chronos-2 on every metric and sends everything downstream to the judge: each
host's forecast with its breach call, which the judge serves, and a verdict
submission for the host it expects to breach.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import INCOMING_DIR, wait_until

HOST = "9003.tst.domain.net"


def _splunk_csv() -> str:
    """
    A day of one host: CPU pinned at 95% (a sustained breach any forecaster should expect to continue),
    plus a request rate, which is forecast but has no breach definition.
    """
    start = (datetime.now(timezone.utc) - timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    rows = [f"{(start + timedelta(minutes=15 * i)).isoformat()},95,{100 + i % 10}" for i in range(96)]
    return "\n".join([f"_time,Avg_CPU: {HOST},Req/S: {HOST}", *rows]) + "\n"


@pytest.fixture(scope="module")
def batch(ingestion_url: str, forecasting_url: str) -> str:
    """Drop the file in, trigger one cycle, return the archived blob name (the batch id)."""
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


def test_the_batch_reaches_the_forecasting_service(batch: str, forecasting_url: str):
    health = wait_until(
        lambda: (h := httpx.get(f"{forecasting_url}/health", timeout=5.0).json())["last_batch"] == batch and h,
        what=f"forecasting to process {batch}",
    )
    assert health["servicebus_connected"]
    assert health["hosts"] >= 1 and health["series"] >= 2


def test_the_judge_serves_the_forecast_with_its_breach_call(batch: str, judge_url: str):
    def served():
        records = httpx.get(f"{judge_url}/forecasts", params={"host": HOST}, timeout=10.0).json()
        return next((r for r in records if r["source_id"] == batch), None)

    host = wait_until(served, what=f"the judge to serve {HOST}'s forecast from {batch}")
    assert host["will_breach"] and host["breaching_metrics"] == ["Avg_CPU"]
    metrics = {m["metric"]: m for m in host["metrics"]}
    assert set(metrics) == {"Avg_CPU", "Req/S"}

    cpu = metrics["Avg_CPU"]
    assert cpu["threshold"] == 80.0 and cpu["breach"]["4h"] >= 0.8
    assert len(cpu["forecast"]) == 48 and cpu["forecast"][0]["p50"] > 80
    assert metrics["Req/S"]["breach"] is None and len(metrics["Req/S"]["forecast"]) == 48


def test_the_expected_breach_reaches_the_judge(batch: str, judge_url: str):
    def forecasting_verdict():
        verdicts = httpx.get(f"{judge_url}/verdicts", timeout=10.0).json()
        return next((v for v in verdicts if v["host"] == HOST and v["source_service"] == "forecasting"), None)

    verdict = wait_until(forecasting_verdict, what=f"a forecasting verdict for {HOST}")
    assert verdict["source_id"] == batch
    assert verdict["verdict"] == "confirmed", verdict["reason"]
    assert "Chronos-2" in verdict["reason"] and "Avg_CPU" in verdict["reason"]
