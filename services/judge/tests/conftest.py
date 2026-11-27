import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def new_private_key() -> tuple[str, str]:
    """(private PEM, public PEM) for a fresh P-256 key, as the gateway holds."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return private.decode(), public.decode()


# The gateway's signing key for this run; the judge is given only its public half.
GATEWAY_PRIVATE_KEY, GATEWAY_PUBLIC_KEY = new_private_key()
os.environ["JWT_PUBLIC_KEYS"] = json.dumps({"test": GATEWAY_PUBLIC_KEY})

from app.api.deps import get_current_actor, get_forecasts, get_repository  # noqa: E402
from app.core.security import (  # noqa: E402
    ACKNOWLEDGE_PERMISSION,
    FEEDBACK_PERMISSION,
    THRESHOLDS_PERMISSION,
    Actor,
)
from app.main import create_app  # noqa: E402
from app.repositories.latest_forecasts import LatestForecasts  # noqa: E402
from app.repositories.memory import InMemoryJudgeResultRepository  # noqa: E402


@pytest.fixture()
def repository() -> InMemoryJudgeResultRepository:
    return InMemoryJudgeResultRepository()


@pytest.fixture()
def app(repository):
    """The real app with storage swapped for an empty in-memory repository."""
    forecasts = LatestForecasts()
    application = create_app()
    application.dependency_overrides[get_repository] = lambda: repository
    application.dependency_overrides[get_forecasts] = lambda: forecasts
    return application


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def act_as(app):
    """Simulate a verified actor: `act_as(Actor(...))`, or `act_as(None)` to clear."""

    def _act_as(actor: Actor | None) -> None:
        if actor is None:
            app.dependency_overrides.pop(get_current_actor, None)
        else:
            app.dependency_overrides[get_current_actor] = lambda: actor

    return _act_as


@pytest.fixture()
def operator() -> Actor:
    return Actor(id="u-ops-1", name="Olive Ops", permissions=frozenset({FEEDBACK_PERMISSION, ACKNOWLEDGE_PERMISSION}))


@pytest.fixture()
def admin() -> Actor:
    return Actor(
        id="u-admin-1",
        name="Ada Admin",
        permissions=frozenset({FEEDBACK_PERMISSION, ACKNOWLEDGE_PERMISSION, THRESHOLDS_PERMISSION}),
    )


@pytest.fixture()
def viewer() -> Actor:
    return Actor(id="u-view-1", name="Vic Viewer")


def gateway_token(*, key: str = GATEWAY_PRIVATE_KEY, kid: str = "test", algorithm: str = "ES256", **overrides) -> str:
    """An access token as the gateway signs it, with any claim overridden."""
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "sentinel-gateway",
        "aud": "sentinel",
        "sub": str(uuid.uuid4()),
        "username": "olive",
        "name": "Olive Ops",
        "role": "operator",
        "perms": ["alerts:acknowledge", "alerts:feedback", "monitoring:read"],
        "pcr": False,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=15),
        "jti": str(uuid.uuid4()),
        **overrides,
    }
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


def as_user(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
