"""
RCA against its own Postgres: an alert is investigated, stored, and read back
through a different request, and a repeated alert returns the stored RCA.
"""

import uuid

import httpx


def test_an_alert_is_investigated_once_and_read_back(rca_url: str):
    alert = {
        "alert_id": f"e2e-{uuid.uuid4().hex[:8]}",
        "host": "9004.tst.domain.net",
        "detected_at": "2026-08-01T02:00:00Z",
        "source_service": "detection",
        "score": 0.95,
        "detail": "raised by the e2e suite",
    }
    # Generous: with no LLM reachable the client retries before the template path.
    first = httpx.post(f"{rca_url}/investigate", json=alert, timeout=150.0)
    assert first.status_code == 201, first.text
    rca = first.json()
    assert rca["alert_id"] == alert["alert_id"]
    assert rca["summary"]
    assert rca["source"] in {"llm", "template"}

    again = httpx.post(f"{rca_url}/investigate", json=alert, timeout=150.0)
    assert again.json()["id"] == rca["id"]

    stored = httpx.get(f"{rca_url}/rca/{rca['id']}", timeout=10.0)
    assert stored.status_code == 200
    assert stored.json()["evidence"] == rca["evidence"]
