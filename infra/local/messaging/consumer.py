"""Consuming side, for detection, prediction and forecasting. See settings.py for the design."""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Iterator

from azure.servicebus.aio import AutoLockRenewer, ServiceBusClient
from azure.storage.blob import BlobServiceClient

from .settings import TOPIC, conn_str

logger = logging.getLogger("messaging.consumer")

# Forecasting a 28-day seed can outlast a message lock; the renewer holds the
# lock this long so the batch isn't redelivered mid-run.
MAX_PROCESSING_SECONDS = int(os.getenv("SERVICEBUS_MAX_PROCESSING_SECONDS", "1800"))

_connected = False


def connected() -> bool:
    """Whether this consumer's receiver is open, for the services' /health."""
    return _connected


class Delivery:
    """
    One received batch
    """

    def __init__(self, receiver, message, body: bytes, batch_id: str):
        self.body, self.headers = body, {"batch_id": batch_id}
        self._receiver, self._message = receiver, message

    async def ack(self) -> None:
        await self._receiver.complete_message(self._message)

    async def reject(self, requeue: bool = False) -> None:
        if requeue:
            await self._receiver.abandon_message(self._message)
        else:  # to the subscription's dead-letter queue
            await self._receiver.dead_letter_message(self._message, reason="processing_failed")


def _download(container: str, blob_name: str) -> bytes:
    service = BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"])
    return service.get_blob_client(container, blob_name).download_blob().readall()


def archived_newest_first(container: str) -> Iterator[tuple[str, bytes]]:
    """Each archived .csv blob as (name, body), newest name first, downloaded as it is asked for."""
    service = BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"])
    client = service.get_container_client(container)
    for name in sorted((b.name for b in client.list_blobs() if b.name.endswith(".csv")), reverse=True):
        yield name, client.download_blob(name).readall()


async def _receive(receiver, on_message: Callable[[Delivery], Awaitable[None]]) -> None:
    async for message in receiver:
        try:
            ref = json.loads(b"".join(message.body))
            body = await asyncio.to_thread(_download, ref["container"], ref["blob_name"])
        except Exception:
            logger.exception("Could not fetch the batch for %s, dead-lettering", message.message_id)
            await receiver.dead_letter_message(message, reason="unreadable_claim_check")
            continue
        await on_message(Delivery(receiver, message, body, ref["blob_name"]))


async def consume_forever(on_message: Callable[[Delivery], Awaitable[None]]) -> None:
    """
    Hand each batch on this service's subscription (SERVICEBUS_SUBSCRIPTION) to
    on_message, one at a time, until cancelled; on_message settles it with
    ack() or reject(). Reconnects if the broker drops or isn't up yet.
    """
    global _connected
    subscription = os.environ["SERVICEBUS_SUBSCRIPTION"]
    while True:
        try:
            async with ServiceBusClient.from_connection_string(conn_str()) as client:
                async with AutoLockRenewer(max_lock_renewal_duration=MAX_PROCESSING_SECONDS) as renewer:
                    async with client.get_subscription_receiver(TOPIC, subscription, auto_lock_renewer=renewer) as receiver:
                        _connected = True
                        logger.info("Consuming %s/%s", TOPIC, subscription)
                        await _receive(receiver, on_message)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Service Bus connection failed, retrying in 5 s")
        finally:
            _connected = False
        await asyncio.sleep(5)
