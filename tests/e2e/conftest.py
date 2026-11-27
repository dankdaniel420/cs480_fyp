"""
End-to-end tests: the real containers, over HTTP, on the ports docker-compose
publishes. Nothing is mocked and nothing is imported from the services.

Bring the stack up first (cron excluded - these tests drive /ingest
themselves, so a background tick doesn't race them for the input files):

    docker compose up -d --build azurite incoming ingestion_cleaning \\
        data redis judge-postgres judge gateway-postgres gateway
    pytest -q tests/e2e

They are not in the root `testpaths`, so a plain `pytest` run never collects
them. Override any base URL through the env when the stack is somewhere else.

`services/test_data` has to be writable by you - it's the host side of the
incoming service's mount, and docker creates it root-owned if it doesn't exist
when the stack first comes up (`sudo chown -R "$USER" services/test_data`).
"""

import os
import time
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

GATEWAY_URL = os.environ.get("E2E_GATEWAY_URL", "http://localhost:8000")
INGESTION_URL = os.environ.get("E2E_INGESTION_URL", "http://localhost:8001")
JUDGE_URL = os.environ.get("E2E_JUDGE_URL", "http://localhost:8002")
DATA_URL = os.environ.get("E2E_DATA_URL", "http://localhost:8003")
DETECTION_URL = os.environ.get("E2E_DETECTION_URL", "http://localhost:8012")
FORECASTING_URL = os.environ.get("E2E_FORECASTING_URL", "http://localhost:8014")
PREDICTION_URL = os.environ.get("E2E_PREDICTION_URL", "http://localhost:8013")
RCA_URL = os.environ.get("E2E_RCA_URL", "http://localhost:8004")
MONITORING_URL = os.environ.get("E2E_MONITORING_URL", "http://localhost:8015")
# Host side of the incoming service's DATA_DIR mount.
INCOMING_DIR = Path(os.environ.get("E2E_INCOMING_DIR", REPO_ROOT / "services" / "test_data"))

# Matches BOOTSTRAP_ADMIN_USER / BOOTSTRAP_ADMIN_PASSWORD in docker-compose.yml.
ADMIN_USER = os.environ.get("E2E_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("E2E_ADMIN_PASSWORD", "password")


def wait_until(predicate, *, timeout: float = 90.0, interval: float = 1.0, what: str = "condition"):
    """Poll until `predicate` returns something truthy, or fail the test saying what didn't."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except Exception as exc:  # a container still starting refuses connections
            last_error = exc
        time.sleep(interval)
    pytest.fail(f"Timed out after {timeout:.0f}s waiting for {what} (last error: {last_error})")


def wait_for_health(base_url: str, path: str = "/health") -> None:
    wait_until(
        lambda: httpx.get(f"{base_url}{path}", timeout=5.0).status_code == 200,
        what=f"{base_url}{path}",
    )


@pytest.fixture(scope="session")
def data_url() -> str:
    wait_for_health(DATA_URL)
    return DATA_URL


@pytest.fixture(scope="session")
def judge_url() -> str:
    wait_for_health(JUDGE_URL)
    return JUDGE_URL


@pytest.fixture(scope="session")
def gateway_url() -> str:
    wait_for_health(GATEWAY_URL)
    return GATEWAY_URL


@pytest.fixture(scope="session")
def ingestion_url() -> str:
    wait_for_health(INGESTION_URL)
    return INGESTION_URL


@pytest.fixture(scope="session")
def detection_url() -> str:
    wait_until(
        lambda: httpx.get(f"{DETECTION_URL}/health", timeout=5.0).json()["model_loaded"],
        what="the detection model to load",
    )
    return DETECTION_URL


@pytest.fixture(scope="session")
def forecasting_url() -> str:
    # /health only answers once Chronos-2 has loaded, which takes a while on a cold start.
    wait_until(
        lambda: httpx.get(f"{FORECASTING_URL}/health", timeout=5.0).json()["model_loaded"],
        timeout=300.0,
        what="the forecasting model to load",
    )
    return FORECASTING_URL


@pytest.fixture(scope="session")
def prediction_url() -> str:
    # Without a bundle in models/pyod the service stays up but scores nothing.
    wait_until(
        lambda: httpx.get(f"{PREDICTION_URL}/health", timeout=5.0).json()["model_loaded"],
        what="the prediction model to load (is there a bundle at models/pyod/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib?)",
    )
    return PREDICTION_URL


@pytest.fixture(scope="session")
def rca_url() -> str:
    # /health/ready answers once its Postgres does, after the migrations ran.
    wait_for_health(RCA_URL, "/health/ready")
    return RCA_URL


@pytest.fixture(scope="session")
def monitoring_url() -> str:
    # /health/ready answers once its Postgres does, after the migrations ran.
    wait_for_health(MONITORING_URL, "/health/ready")
    return MONITORING_URL


@pytest.fixture(scope="session")
def admin_token(gateway_url: str) -> str:
    """A real access token from the bootstrapped admin, for the proxied routes."""
    response = httpx.post(
        f"{gateway_url}/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        timeout=10.0,
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture(scope="session")
def auth_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


def replay_host(ingestion_url: str, detection_url: str, data_url: str, pick: int = 0) -> tuple[str, dict]:
    """
    A replayed host detection has scored and isn't already flagged, for the demo injector tests.
    Incoming only starts its replay once no dropped test file is pending, so earlier e2e modules
    may not have let it start: ingest until detection has scored replayed hosts.
    """
    for _ in range(5):
        response = httpx.post(f"{ingestion_url}/ingest", timeout=120.0)
        assert response.status_code == 200, response.text
        files = response.json()["files"]
        health = (
            wait_until(
                lambda: (h := httpx.get(f"{detection_url}/health", timeout=5.0).json())["last_batch"] in files and h,
                timeout=180.0,
                what=f"detection to score {files}",
            )
            if files
            else httpx.get(f"{detection_url}/health", timeout=5.0).json()
        )
        skip = set(health["flagged"]) | set(health["over"]) | set(health["unknown_hosts"])

        def candidates():
            # The data service re-lists the archive on an interval, so it can lag detection.
            names = {h["host"] for h in httpx.get(f"{data_url}/hosts", timeout=10.0).json()}
            return found if len(found := sorted(names - skip)) > 1 else None

        found = candidates()
        deadline = time.monotonic() + 75  # one data refresh interval, and then some
        while not found and files and time.monotonic() < deadline:
            time.sleep(2)
            found = candidates()
        if found:
            return found[pick], health
    # The data service's 24 h window hangs off the newest bucket; files the other e2e modules drop are
    # stamped with today's date, so after them the replay (an older export) falls out of the window.
    pytest.skip("the data service lists no replayed hosts: run the demo e2e modules on a stack of their own")
