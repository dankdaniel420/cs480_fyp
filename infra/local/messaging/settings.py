"""
Azure Service Bus for the model fan-out: ingestion_cleaning publishes (publisher.py),
detection, prediction and forecasting consume (consumer.py). Replaces infra/local/rabbitmq.

The topology is infra, not code: one topic, one subscription per model service,
declared in infra/azure/mq.tf and, for the local emulator, in
infra/local/servicebus-emulator/config.json.

Messages are claim checks. The cleaned batch is already archived to blob
storage (the data service reads it there), and the replay's seed batch is about
45 MiB against Service Bus's 256 KB message cap, so a message carries only the
blob's name and each consumer downloads the batch itself.
"""

import os

TOPIC = os.getenv("SERVICEBUS_TOPIC", "anomaly-events")


def conn_str() -> str:
    return os.environ["SERVICEBUS_CONN_STR"]
