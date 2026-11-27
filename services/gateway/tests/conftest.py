"""
Runs the full auth stack against a scratch Postgres database, migrated by
Alembic like the real deploy. TEST_POSTGRES_DSN defaults to the compose
Postgres on localhost; override it for CI.
"""

import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

GATEWAY_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GATEWAY_DIR))

TEST_DSN = os.environ.get(
    "TEST_POSTGRES_DSN",
    "postgresql+psycopg://postgres:postgres@localhost:5432/anomaly_gateway_test",
)
ADMIN_DSN = os.environ.get("TEST_POSTGRES_ADMIN_DSN", "postgresql+psycopg://postgres:postgres@localhost:5432/postgres")
TEST_DB_NAME = "anomaly_gateway_test"


def new_key_pair() -> tuple[str, str]:
    """(private PEM, public PEM) for a fresh P-256 key."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return private.decode(), public.decode()


TEST_PRIVATE_KEY, TEST_PUBLIC_KEY = new_key_pair()

os.environ.setdefault("POSTGRES_DSN", TEST_DSN)
os.environ["JWT_PRIVATE_KEY"] = TEST_PRIVATE_KEY
os.environ["JWT_KEY_ID"] = "test"
os.environ["JWT_PUBLIC_KEYS"] = json.dumps({"test": TEST_PUBLIC_KEY})
os.environ.setdefault("ACCESS_TTL_MIN", "15")
os.environ.setdefault("REFRESH_TTL_DAYS", "7")


@pytest.fixture(scope="session", autouse=True)
def _migrated_database():
    admin_engine = create_engine(ADMIN_DSN, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB_NAME}"))
    admin_engine.dispose()

    alembic_cfg = Config(str(GATEWAY_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(GATEWAY_DIR / "migrations"))
    command.upgrade(alembic_cfg, "head")
    yield

    from app import db as db_module

    db_module.engine.dispose()  # drop the app's own pooled connection first

    admin_engine = create_engine(ADMIN_DSN, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)"))
    admin_engine.dispose()


@pytest.fixture()
def db_session():
    engine = create_engine(TEST_DSN)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = TestingSessionLocal()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables():
    engine = create_engine(TEST_DSN)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE users, refresh_tokens, login_attempts, audit_events, notifier_cursor,"
                " notifications, notification_deliveries, user_preferences CASCADE"
            )
        )
    engine.dispose()
    yield


@pytest.fixture()
def app():
    from app import main as main_module

    return main_module.app


@pytest.fixture()
def client(app):
    with TestClient(app) as tc:
        yield tc


def make_user(db_session, *, username="alice", password="correct-horse-1", role="viewer", **kwargs):
    from app import security
    from app.models import User

    user = User(
        username=username,
        name=kwargs.pop("name", "Alice Example"),
        role=role,
        password_hash=security.hash_password(password),
        **kwargs,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def sign(user=None, *, key: str = TEST_PRIVATE_KEY, kid: str = "test", algorithm: str = "ES256", **overrides) -> str:
    """A token as the gateway would mint it for `user`, with any claim overridden."""
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "sentinel-gateway",
        "aud": "sentinel",
        "sub": str(user.id) if user else str(uuid.uuid4()),
        "username": user.username if user else "ghost",
        "name": user.name if user else "Ghost",
        "role": user.role if user else "viewer",
        "perms": ["monitoring:read"],
        "pcr": False,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=15),
        "jti": str(uuid.uuid4()),
        **overrides,
    }
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client, username: str, password: str = "correct-horse-1") -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return bearer(resp.json()["access_token"])
