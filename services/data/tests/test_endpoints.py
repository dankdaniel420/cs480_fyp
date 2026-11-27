from datetime import datetime, timedelta

from app.api.deps import get_source
from app.main import create_app
from app.sources.blob import BlobMetricsSource
from conftest import NEWEST, FakeContainer, cleaned_csv
from fastapi.testclient import TestClient

HOST = "0236.zur.domain.net"


def test_health_and_readiness(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/ready").json()["status"] == "ready"


def test_hosts_are_the_ones_ingested(client):
    hosts = client.get("/hosts").json()
    assert [h["host"] for h in hosts] == ["0236.zur.domain.net", "4595.ldn.domain.net"]
    assert hosts[0]["site"] == "zur"
    assert datetime.fromisoformat(hosts[0]["last_seen"]) == NEWEST


def test_latest_is_each_hosts_newest_bucket(client):
    latest = {row["host"]: row for row in client.get("/metrics/latest").json()}

    assert datetime.fromisoformat(latest[HOST]["time"]) == NEWEST
    assert latest[HOST]["values"] == {"Avg_CPU": 95.0, "LoadAvg": 1.5}
    assert latest["4595.ldn.domain.net"]["values"] == {"Avg_CPU": 20.0}


def test_default_range_hangs_off_the_newest_bucket_not_the_clock(client):
    points = client.get(f"/hosts/{HOST}/metrics").json()["points"]

    assert len(points) == 9
    assert datetime.fromisoformat(points[-1]["_time"]) == NEWEST


def test_metrics_cover_the_requested_range(client):
    since = NEWEST - timedelta(minutes=30)
    body = client.get(
        f"/hosts/{HOST}/metrics",
        params={"since": since.isoformat(), "until": NEWEST.isoformat()},
    ).json()

    assert body["site"] == "zur"
    assert [p["Avg_CPU"] for p in body["points"]] == [40.0, 40.0, 95.0]


def test_metrics_can_be_narrowed_and_missing_ones_are_omitted(client):
    body = client.get("/hosts/4595.ldn.domain.net/metrics", params={"metrics": "Avg_CPU,LoadAvg"}).json()

    assert body["metrics"] == ["Avg_CPU", "LoadAvg"]
    assert set(body["points"][0]) == {"_time", "Avg_CPU"}


def test_failures_share_one_error_shape(client):
    missing = client.get("/hosts/nope.zur.domain.net/metrics")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert missing.json()["error"]["request_id"]

    invalid = client.get(f"/hosts/{HOST}/metrics", params={"metrics": "Vibes"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_request"

    swapped = client.get(
        f"/hosts/{HOST}/metrics",
        params={"since": NEWEST.isoformat(), "until": (NEWEST - timedelta(hours=1)).isoformat()},
    )
    assert swapped.status_code == 422


def test_responses_carry_a_request_id(client):
    response = client.get("/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["X-Request-ID"] == "abc-123"


def _serving(source) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_source] = lambda: source
    return TestClient(app, raise_server_exceptions=False)


def test_readiness_fails_while_storage_is_unreachable():
    class Unreachable(FakeContainer):
        def get_container_properties(self):
            raise ConnectionError("no route to host")

    source = BlobMetricsSource(container_client=Unreachable({}), window_hours=24, refresh_seconds=0)
    response = _serving(source).get("/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


def test_times_must_carry_a_timezone_and_parse(client):
    naive = client.get(f"/hosts/{HOST}/metrics", params={"since": "2026-04-30T20:00:00"})
    garbled = client.get(f"/hosts/{HOST}/metrics", params={"since": "yesterday-ish"})

    assert naive.status_code == 422 and "timezone" in naive.json()["error"]["message"]
    assert garbled.status_code == 422 and garbled.json()["error"]["message"].startswith("since:")


def test_an_unknown_route_answers_in_the_shared_error_shape(client):
    response = client.get("/nothing-here")

    assert response.status_code == 404 and response.json()["error"]["code"] == "http_error"


def test_an_unexpected_failure_is_a_500_that_leaks_nothing():
    class Broken:
        def __getattr__(self, name):
            raise RuntimeError("password=hunter2 in a stack trace")

    response = _serving(Broken()).get("/hosts")

    assert response.status_code == 500
    error = response.json()["error"]
    assert (error["code"], error["message"]) == ("internal_error", "Internal server error")
    assert "hunter2" not in response.text


def test_demo_reset_hides_marked_injections_and_restores_the_real_readings(client, container):
    injected = "20260501T000500Z/inject-3f2a.csv"
    container.blobs[injected] = cleaned_csv([(NEWEST, HOST, "Avg_CPU", 99.0)])
    assert client.get("/metrics/latest").json()[0]["values"]["Avg_CPU"] == 99.0

    container.metadata[injected] = {"demo_reset": "true"}
    response = client.post("/demo/reset")

    assert response.status_code == 200 and response.json() == {"hidden": 1}
    assert client.get("/metrics/latest").json()[0]["values"]["Avg_CPU"] == 95.0


def test_default_range_stays_24h_however_long_readings_are_kept():
    old = NEWEST - timedelta(days=3)
    container = FakeContainer({"a.csv": cleaned_csv([(old, HOST, "Avg_CPU", 1.0), (NEWEST, HOST, "Avg_CPU", 2.0)])})
    source = BlobMetricsSource(container_client=container, window_hours=168, refresh_seconds=0)
    app = create_app()
    app.dependency_overrides[get_source] = lambda: source
    with TestClient(app) as client:
        body = client.get(f"/hosts/{HOST}/metrics").json()
        wide = client.get(f"/hosts/{HOST}/metrics", params={"since": old.isoformat()}).json()

    assert [p["Avg_CPU"] for p in body["points"]] == [2.0]
    assert len(wide["points"]) == 2
    assert datetime.fromisoformat(body["retained_since"]) == old


def test_retained_since_is_the_oldest_bucket_even_for_an_empty_window(client):
    params = {"since": "2026-04-01T00:00:00+00:00", "until": "2026-04-01T01:00:00+00:00"}
    body = client.get(f"/hosts/{HOST}/metrics", params=params).json()

    assert body["points"] == []
    assert datetime.fromisoformat(body["retained_since"]) == NEWEST - timedelta(hours=2)
