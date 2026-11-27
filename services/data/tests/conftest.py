import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Settings validate at import; tests never build the real client.
os.environ.setdefault("AZURE_STORAGE_CONNECTION_STRING", "UseDevelopmentStorage=true")

from app.api.deps import get_source  # noqa: E402
from app.main import create_app  # noqa: E402
from app.sources.blob import BlobMetricsSource  # noqa: E402

# A replayed export sits in the past, well outside a wall-clock 24h window.
NEWEST = datetime(2026, 4, 30, 23, 45, tzinfo=timezone.utc)


def cleaned_csv(rows: list[tuple[datetime, str, str, float]]) -> str:
    """What ingestion_cleaning archives: long-format rows on a 15-minute grid."""
    return "event_time,host_id,metric_name,value\n" + "".join(
        f"{bucket.isoformat()},{host},{metric},{value}\n" for bucket, host, metric, value in rows
    )


class _Blob:
    def __init__(self, name: str, metadata: dict[str, str]) -> None:
        self.name = name
        self.metadata = metadata


class _Download:
    def __init__(self, text: str) -> None:
        self._text = text

    def readall(self) -> bytes:
        return self._text.encode()


class FakeContainer:
    """The slice of the Azure container client the source actually uses."""

    def __init__(self, blobs: dict[str, str]) -> None:
        self.blobs = blobs
        self.metadata: dict[str, dict[str, str]] = {}
        self.lists = 0

    def list_blobs(self, include=None):
        assert include == ["metadata"]
        self.lists += 1
        return [_Blob(name, self.metadata.get(name, {})) for name in self.blobs]

    def download_blob(self, name: str) -> _Download:
        return _Download(self.blobs[name])

    def get_container_properties(self) -> dict:
        return {}


@pytest.fixture()
def container() -> FakeContainer:
    # Two hosts over the last two hours of the feed; zur runs hot at the end.
    rows = []
    for step in range(9):
        bucket = NEWEST - timedelta(minutes=15 * step)
        rows += [
            (bucket, "0236.zur.domain.net", "Avg_CPU", 95.0 if step == 0 else 40.0),
            (bucket, "0236.zur.domain.net", "LoadAvg", 1.5),
            (bucket, "4595.ldn.domain.net", "Avg_CPU", 20.0),
        ]
    return FakeContainer({"20260501T000000Z/export.csv": cleaned_csv(rows)})


@pytest.fixture()
def client(container):
    source = BlobMetricsSource(container_client=container, window_hours=24, refresh_seconds=0)
    app = create_app()
    app.dependency_overrides[get_source] = lambda: source
    with TestClient(app) as test_client:
        yield test_client
