"""
The /ingest cycle in app.py, with the incoming service, Azurite and Service Bus
replaced by in-memory fakes. What matters is the order: a file is only acked
at the source once it is both archived and published, so any failure leaves
it there to be pulled again.
"""

import asyncio
import io
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from azure.core.exceptions import ResourceExistsError
from fastapi import HTTPException

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "infra" / "local"))  # the image ships infra/local/messaging as `messaging`

import app as ingestion  # noqa: E402

RAW = b"_time,Avg_CPU: 9001.tst.domain.net\n2026-05-01T00:01:00Z,50\n2026-05-01T00:08:00Z,60\n"


class Response:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code, self.content = status_code, content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class Container:
    def __init__(self, events: list, fail: bool = False):
        self.events, self.fail, self.blobs = events, fail, {}
        self.metadata: dict[str, dict] = {}

    def upload_blob(self, name, data, overwrite):
        if self.fail:
            raise RuntimeError("azurite is down")
        self.events.append(("upload", name))
        self.blobs[name] = data

    def list_blobs(self, include=None):
        assert include == ["metadata"]
        return [SimpleNamespace(name=name, metadata=self.metadata.get(name, {})) for name in self.blobs]

    def get_blob_client(self, name):
        container = self

        class BlobClient:
            def set_blob_metadata(self, metadata):
                container.metadata[name] = metadata

        return BlobClient()


@pytest.fixture
def events():
    return []


@pytest.fixture
def incoming(monkeypatch, events):
    """The incoming service's pending files: GET hands them out as a zip, DELETE acks one."""
    pending: dict[str, bytes] = {}

    def get(url, timeout):
        if not pending:
            return Response(404)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as bundle:
            for name, content in pending.items():
                bundle.writestr(name, content)
        return Response(200, buffer.getvalue())

    def delete(url, timeout):
        name = url.rsplit("/", 1)[1]
        events.append(("ack", name))
        pending.pop(name)

    monkeypatch.setattr(ingestion.requests, "get", get)
    monkeypatch.setattr(ingestion.requests, "delete", delete)
    return pending


@pytest.fixture
def container(monkeypatch, events):
    container = Container(events)
    monkeypatch.setattr(ingestion, "get_container_client", lambda: container)
    return container


@pytest.fixture
def published(monkeypatch, events):
    def publish(blob_name: str):
        events.append(("publish", blob_name))

    monkeypatch.setattr(ingestion, "publish", publish)


def test_nothing_pending_archives_nothing(incoming, container, published, events):
    assert ingestion.ingest() == {"archived": 0, "files": []}
    assert events == []


def test_a_file_is_cleaned_archived_and_published_before_it_is_acked(incoming, container, published, events):
    incoming["feed.csv"] = RAW

    result = ingestion.ingest()

    blob = result["files"][0]
    assert result["archived"] == 1 and blob.endswith("/feed.csv")
    assert events == [("upload", blob), ("publish", blob), ("ack", "feed.csv")]
    cleaned = container.blobs[blob].decode().splitlines()
    assert cleaned[0] == "event_time,host_id,metric_name,value"
    assert "9001.tst.domain.net,Avg_CPU,55.0" in cleaned[1]
    assert incoming == {}


def test_a_failed_publish_leaves_the_file_to_be_pulled_again(incoming, container, monkeypatch, events):
    incoming["feed.csv"] = RAW

    def publish(blob_name):
        raise TimeoutError("broker unreachable")

    monkeypatch.setattr(ingestion, "publish", publish)

    with pytest.raises(HTTPException) as failure:
        ingestion.ingest()

    assert failure.value.status_code == 500 and "Failed to publish feed.csv" in failure.value.detail
    assert [kind for kind, _ in events] == ["upload"]
    assert "feed.csv" in incoming


def test_a_failed_upload_stops_before_publishing(incoming, monkeypatch, published, events):
    incoming["feed.csv"] = RAW
    monkeypatch.setattr(ingestion, "get_container_client", lambda: Container(events, fail=True))

    with pytest.raises(HTTPException) as failure:
        ingestion.ingest()

    assert "Failed to upload feed.csv: azurite is down" in failure.value.detail
    assert events == [] and "feed.csv" in incoming


def test_a_file_that_cannot_be_cleaned_stops_the_run_before_anything_is_archived(incoming, container, published, events):
    incoming["feed.csv"] = b"no_time_column\n1\n"

    with pytest.raises(HTTPException) as failure:
        ingestion.ingest()

    assert "Failed to clean feed.csv" in failure.value.detail
    assert events == [] and "feed.csv" in incoming


def test_an_ack_that_fails_is_logged_not_raised(incoming, container, published, monkeypatch, caplog):
    incoming["feed.csv"] = RAW

    def unreachable(url, timeout):
        raise requests.ConnectionError("incoming is down")

    monkeypatch.setattr(ingestion.requests, "delete", unreachable)

    assert ingestion.ingest()["archived"] == 1
    assert "may get re-pulled next run" in caplog.text


def test_the_archive_container_is_created_once_then_reused(monkeypatch):
    class Client:
        def __init__(self):
            self.created = 0

        def create_container(self):
            self.created += 1
            if self.created > 1:
                raise ResourceExistsError("exists")

    client = Client()
    monkeypatch.setattr(ingestion.blob_service_client, "get_container_client", lambda name: client)

    assert ingestion.get_container_client() is client
    assert ingestion.get_container_client() is client
    assert client.created == 2


def test_publish_sends_the_archived_blob_name_as_a_claim_check(monkeypatch):
    sent = []
    monkeypatch.setattr(ingestion.publisher, "publish", lambda container, blob: sent.append((container, blob)))

    ingestion.publish("20260501T000000Z/feed.csv")

    assert sent == [(ingestion.CONTAINER_NAME, "20260501T000000Z/feed.csv")]


def test_startup_waits_for_service_bus_before_serving(monkeypatch):
    waited = []
    monkeypatch.setattr(ingestion.publisher, "wait_for_broker", lambda: waited.append(True))

    async def run():
        async with ingestion.lifespan(ingestion.app):
            assert waited == [True]
            assert ingestion.health() == {"status": "ok"}

    asyncio.run(run())


def test_demo_reset_marks_only_unmarked_inject_blobs(container):
    real = "20260501T000000Z/replay-002700.csv"
    injected = "20260501T001500Z/inject-3f2a.csv"
    marked = "20260501T003000Z/inject-9b1c.csv"
    container.blobs.update({real: RAW, injected: RAW, marked: RAW})
    container.metadata[marked] = {"owner": "demo", "demo_reset": "true"}

    assert ingestion.demo_reset() == {"hidden": 1}

    assert container.metadata[injected] == {"demo_reset": "true"}
    assert marked in container.metadata and container.metadata[marked] == {"owner": "demo", "demo_reset": "true"}
    assert real not in container.metadata
    assert set(container.blobs) == {real, injected, marked}  # hidden, never deleted


def test_demo_reset_keeps_existing_metadata_and_is_idempotent(container):
    injected = "20260501T001500Z/inject-3f2a.csv"
    container.blobs[injected] = RAW
    container.metadata[injected] = {"owner": "demo"}

    assert ingestion.demo_reset() == {"hidden": 1}
    assert ingestion.demo_reset() == {"hidden": 0}
    assert container.metadata[injected] == {"owner": "demo", "demo_reset": "true"}


def test_demo_reset_with_nothing_to_hide_is_a_no_op(container):
    container.blobs["20260501T000000Z/replay-002700.csv"] = RAW

    assert ingestion.demo_reset() == {"hidden": 0}
    assert container.metadata == {}
