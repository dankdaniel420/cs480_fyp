"""The claim-check receive loop, against a fake receiver: no broker, no storage."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # infra/local, as the images lay it out

from messaging import consumer  # noqa: E402


class Message:
    def __init__(self, body: bytes, message_id: str):
        self.body, self.message_id = [body], message_id  # the SDK yields the body in sections


class Receiver:
    def __init__(self, *messages):
        self.messages, self.settled = messages, []

    async def __aiter__(self):
        for message in self.messages:
            yield message

    async def complete_message(self, message):
        self.settled.append(("complete", message.message_id))

    async def abandon_message(self, message):
        self.settled.append(("abandon", message.message_id))

    async def dead_letter_message(self, message, reason):
        self.settled.append((f"dead-letter: {reason}", message.message_id))


def claim(blob_name: str) -> bytes:
    return json.dumps({"container": "data-archive", "blob_name": blob_name}).encode()


def test_the_batch_is_downloaded_and_handed_over_as_the_rabbitmq_message_was(monkeypatch):
    monkeypatch.setattr(consumer, "_download", lambda container, blob: f"{container}/{blob}".encode())
    receiver, seen = Receiver(Message(claim("t/feed.csv"), "a")), []

    async def on_message(delivery):
        seen.append((delivery.body, delivery.headers["batch_id"]))
        await delivery.ack()

    asyncio.run(consumer._receive(receiver, on_message))
    assert seen == [(b"data-archive/t/feed.csv", "t/feed.csv")]
    assert receiver.settled == [("complete", "a")]


def test_reject_dead_letters_unless_asked_to_requeue(monkeypatch):
    monkeypatch.setattr(consumer, "_download", lambda container, blob: b"")
    receiver = Receiver(Message(claim("x.csv"), "dead"), Message(claim("y.csv"), "again"))

    async def on_message(delivery):
        await delivery.reject(requeue=delivery.headers["batch_id"] == "y.csv")

    asyncio.run(consumer._receive(receiver, on_message))
    assert receiver.settled == [("dead-letter: processing_failed", "dead"), ("abandon", "again")]


def test_a_message_whose_batch_cannot_be_fetched_is_dead_lettered_and_the_next_still_arrives(monkeypatch):
    def download(container, blob):
        if blob == "gone.csv":
            raise FileNotFoundError(blob)
        return b"ok"

    monkeypatch.setattr(consumer, "_download", download)
    receiver = Receiver(Message(b"not json", "bad"), Message(claim("gone.csv"), "gone"), Message(claim("ok.csv"), "ok"))

    async def on_message(delivery):
        await delivery.ack()

    asyncio.run(consumer._receive(receiver, on_message))
    assert receiver.settled == [
        ("dead-letter: unreadable_claim_check", "bad"),
        ("dead-letter: unreadable_claim_check", "gone"),
        ("complete", "ok"),
    ]
