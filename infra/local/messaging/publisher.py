import json
import logging
import time

from azure.servicebus import ServiceBusClient, ServiceBusMessage

from .settings import TOPIC, conn_str

logger = logging.getLogger("messaging.publisher")


def wait_for_broker(attempts: int = 30, interval: float = 2.0) -> None:
    """
    Block until the topic accepts a sender. Locally the emulator takes a while
    to come up after its container starts, and ingestion shouldn't answer
    /health before it can publish.
    """
    for attempt in range(1, attempts + 1):
        try:
            with ServiceBusClient.from_connection_string(conn_str()) as client:
                with client.get_topic_sender(TOPIC) as sender:
                    sender.create_message_batch()  # opens the link
            return
        except Exception as exc:
            if attempt == attempts:
                raise
            logger.info("Service Bus not ready (%s), retrying in %.0f s", exc, interval)
            time.sleep(interval)


def publish(container: str, blob_name: str, topic: str = TOPIC, conn: str | None = None) -> None:
    """
    Fan one archived batch out to every subscription. The blob name is the batch id.
    A consumer that also publishes (prediction, to monitoring) passes its own topic and send key.
    """
    body = json.dumps({"container": container, "blob_name": blob_name})
    with ServiceBusClient.from_connection_string(conn or conn_str()) as client:
        with client.get_topic_sender(topic) as sender:
            sender.send_messages(ServiceBusMessage(body, content_type="application/json", message_id=blob_name))
