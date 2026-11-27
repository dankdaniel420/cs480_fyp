"""
Shared fixtures: blob storage as an in-memory fake, the committed MoE bundle as the
model prediction serves, and access tokens signed with a key made for this run.
"""

import io
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import numpy as np
import pandas as pd
import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

REPO_ROOT = Path(__file__).resolve().parents[3]
BUNDLE_PATH = REPO_ROOT / "models" / "pyod" / "moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib"

_key = ec.generate_private_key(ec.SECP256R1())
PRIVATE_KEY = _key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
PUBLIC_KEY = (
    _key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
)
os.environ["JWT_PUBLIC_KEYS"] = json.dumps({"test": PUBLIC_KEY})
os.environ["MODEL_PATH"] = str(BUNDLE_PATH)

import moe  # noqa: E402
from app import api  # noqa: E402
from app.blobs import CleanData, ModelStore  # noqa: E402
from app.main import create_app  # noqa: E402
from app.storage import MemoryRepository  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

BUNDLE = moe.load(BUNDLE_PATH)
HOSTS = ("4595.ldn.domain.net", "8604.she.domain.net")
CLEANED = {v: k for k, v in moe.RENAME_MAP.items()}


def token(perms=("monitoring:read", "models:view", "models:retrain"), **overrides) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "sentinel-gateway",
        "aud": "sentinel",
        "sub": str(uuid.uuid4()),
        "name": "Ada Admin",
        "perms": list(perms),
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=15),
        **overrides,
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="ES256", headers={"kid": "test"})


def as_user(value: str) -> dict:
    return {"Authorization": f"Bearer {value}"}


class FakeContainer:
    """A blob container as a dict, with the calls the service makes."""

    def __init__(self, blobs: dict[str, bytes] | None = None, exists: bool = True):
        self.blobs = dict(blobs or {})
        self.exists = exists
        self.unreadable: set[str] = set()

    def list_blobs(self):
        if not self.exists:
            raise ResourceNotFoundError("no container")
        return [type("Blob", (), {"name": name})() for name in self.blobs]

    def download_blob(self, name):
        if name not in self.blobs:
            raise ResourceNotFoundError(name)
        if name in self.unreadable:
            raise OSError("flaky read")
        data = self.blobs[name]
        return type("Download", (), {"readall": lambda _: data})()

    def upload_blob(self, name, data, overwrite=False):
        self.blobs[name] = data.encode() if isinstance(data, str) else data

    def create_container(self):
        if self.exists:
            raise ResourceExistsError("exists")
        self.exists = True


def readings(times: pd.DatetimeIndex, host: str, busy: slice = slice(0, 0), seed: int = 0) -> pd.DataFrame:
    """The host's training baseline with a little noise; `busy` rows get a load of 15 per core."""
    rng = np.random.default_rng(seed)
    base = {CLEANED[c]: float(v) for c, v in BUNDLE["baseline"][host].items()}
    frame = pd.DataFrame({m: v * rng.uniform(0.95, 1.05, len(times)) for m, v in base.items()}, index=times)
    frame["memTotalGB"] = base["memTotalGB"]
    frame["pgSwapOutGB"] = base["pgSwapOutGB"]
    frame.iloc[busy, frame.columns.get_loc("LoadAvg")] = 60.0
    return frame


def clean_csv(frames: dict[str, pd.DataFrame]) -> bytes:
    """Hosts' readings as ingestion_cleaning archives them: long format."""
    rows = []
    for host, frame in frames.items():
        long = frame.rename_axis("event_time").reset_index().melt("event_time", var_name="metric_name")
        rows.append(long.assign(host_id=host))
    out = pd.concat(rows)[["event_time", "host_id", "metric_name", "value"]]
    out["event_time"] = out["event_time"].map(lambda t: t.isoformat())
    return out.to_csv(index=False).encode()


def predicted(frames: dict[str, pd.DataFrame], bundle=BUNDLE) -> pd.DataFrame:
    """What the prediction service would publish for these readings."""
    out = []
    for host, frame in frames.items():
        features, _ = moe.host_features(frame, host, moe.seed_state(bundle, host))
        scored = moe.score(bundle, host, features).rename_axis("time").reset_index()
        out.append(scored.assign(host=host, model_version=bundle["version"]))
    return pd.concat(out, ignore_index=True)


def csv_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False)
    return buffer.getvalue().encode()


# Ten days of both hosts; 4595 is overloaded for the last six hours.
TIMES = pd.date_range("2026-08-01", periods=960, freq="15min", tz="UTC")
FRAMES = {HOSTS[0]: readings(TIMES, HOSTS[0], slice(-24, None)), HOSTS[1]: readings(TIMES, HOSTS[1], seed=1)}


@pytest.fixture
def repository():
    return MemoryRepository()


@pytest.fixture
def clean_container():
    return FakeContainer({"20261029T000000Z/feed.csv": clean_csv(FRAMES)})


@pytest.fixture
def clean(clean_container):
    return CleanData(clean_container, keep_days=120, refresh_seconds=0)


@pytest.fixture
def models_container():
    return FakeContainer(exists=False)


@pytest.fixture
def models(models_container):
    return ModelStore(models_container, str(BUNDLE_PATH))


@pytest.fixture
def client(repository, clean, models):
    app = create_app()
    app.dependency_overrides[api.get_repository] = lambda: repository
    app.dependency_overrides[api.get_clean_data] = lambda: clean
    app.dependency_overrides[api.get_model_store] = lambda: models
    api._truth_cache.clear()
    with TestClient(app) as test_client:
        yield test_client
