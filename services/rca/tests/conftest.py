import os

# Tests drive investigations directly; no background poll against a real judge.
os.environ.setdefault("RCA_POLL_SECONDS", "0")

import json
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

# A throwaway gateway key pair: the rating routes verify user tokens as the judge does.
_key = ec.generate_private_key(ec.SECP256R1())
PRIVATE_KEY = _key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
PUBLIC_KEY = (
    _key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
)
os.environ["JWT_PUBLIC_KEYS"] = json.dumps({"test": PUBLIC_KEY})

import pytest  # noqa: E402
from app import api as deps  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import Alert, Evidence  # noqa: E402
from app.storage import MemoryRCARepository  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def repository():
    repo = MemoryRCARepository()
    deps.get_repository.cache_clear()
    deps.get_orchestrator.cache_clear()
    deps.get_rule_source.cache_clear()
    yield repo
    repo.clear()


@pytest.fixture
def client(repository):
    app = create_app()
    app.dependency_overrides[deps.get_repository] = lambda: repository
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def alert():
    return Alert(
        alert_id="det-9001",
        host="4595.ldn.domain.net",
        detected_at=datetime(2026, 8, 1, 2, 0, tzinfo=timezone.utc),
        source_service="prediction",
        score=0.91,
    )


@pytest.fixture
def evidence():
    moment = datetime(2026, 8, 1, 2, 0, tzinfo=timezone.utc)
    return [
        Evidence(
            id="metric-1",
            type="metric",
            reference="Avg_CPU",
            observed_at=moment,
            value="CPU 96.2%, above the 80% threshold",
        ),
        Evidence(
            id="model-1",
            type="model",
            reference="prediction.score",
            observed_at=moment,
            value="Prediction scored 0.91, at or above the 0.80 confirm threshold",
        ),
    ]


def token(perms=("monitoring:read", "alerts:feedback"), sub="op-1", name="Olive Operator", **overrides) -> str:
    """A gateway-signed access token, as the browser forwards it."""
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "sentinel-gateway",
        "aud": "sentinel",
        "sub": sub,
        "name": name,
        "perms": list(perms),
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=15),
        **overrides,
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="ES256", headers={"kid": "test"})


def as_user(value: str) -> dict:
    return {"Authorization": f"Bearer {value}"}


def stored_rca(repository, alert, evidence, alert_id: str, **changes):
    """Store a template RCA for a fresh alert id; `changes` overrides fields such as likely_cause or source."""
    from app.summary import build_template

    rca = build_template(alert.model_copy(update={"alert_id": alert_id}), evidence, [])
    return repository.add(rca.model_copy(update={"id": uuid.uuid4(), **changes}))
