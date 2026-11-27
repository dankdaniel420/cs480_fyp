"""
The cleaning service's output, read back out of blob storage.

The container is the contract: ingestion_cleaning writes one cleaned CSV per
batch as `<timestamp>/<file>.csv`, this source lists the container and folds
every new blob into an in-memory panel. Nothing above `MetricsSource` knows
storage exists.

Time is the feed's, not the wall clock's: the incoming service replays real
exports, so "now" is the newest bucket ingested and the window hangs off it.
"""

import csv
import logging
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from azure.core.exceptions import ResourceNotFoundError

logger = logging.getLogger(__name__)

# Metadata the ingestion service stamps on a demo injection once it is reset.
# The blob stays in the container; the source just never folds it.
DEMO_RESET = "demo_reset"

# A day of 15-minute buckets. A batch this long that ends before the panel's newest bucket is a
# replay starting over (the seed); a live pull or a demo injection is a handful of buckets.
REWIND_BUCKETS = 96


def parse_cleaned_csv(text: str) -> list[tuple[datetime, str, str, float]]:
    """Long-format rows (event_time, host_id, metric_name, value). Unreadable rows are dropped, not fatal."""
    rows = []
    for row in csv.DictReader(text.splitlines()):
        try:
            bucket = datetime.fromisoformat(row["event_time"])
            rows.append((bucket, row["host_id"], row["metric_name"], float(row["value"])))
        except (KeyError, TypeError, ValueError):
            continue
    return rows


class BlobMetricsSource:
    def __init__(self, container_client, window_hours: int, refresh_seconds: int) -> None:
        self._container = container_client
        self._window = timedelta(hours=window_hours)
        self._refresh_seconds = refresh_seconds
        # host -> bucket -> metric -> value
        self._panel: dict[str, dict[datetime, dict[str, float]]] = defaultdict(dict)
        self._seen: set[str] = set()
        self._refreshed_at: float | None = None
        self._hidden = 0

    def hosts(self) -> list[str]:
        self._refresh()
        return sorted(self._panel)

    def latest_bucket(self) -> datetime:
        self._refresh()
        return self._newest() or datetime.now(timezone.utc)

    def series(self, host: str, since: datetime, until: datetime, keys: list[str]) -> list[dict]:
        self._refresh()
        readings = self._panel.get(host, {})
        # A metric the feed did not carry for a bucket is left out, not sent as null.
        return [
            {"_time": bucket, **{key: readings[bucket][key] for key in keys if key in readings[bucket]}}
            for bucket in sorted(readings)
            if since <= bucket <= until
        ]

    def oldest_bucket(self, host: str) -> datetime | None:
        self._refresh()
        return min(self._panel[host], default=None) if host in self._panel else None

    def latest(self) -> list[tuple[str, datetime, dict]]:
        self._refresh()
        return [(host, max(readings), readings[max(readings)]) for host, readings in sorted(self._panel.items())]

    def reset(self) -> int:
        """Forget every fold and re-read the feed now, so overridden readings come back. Returns the hidden count."""
        self._panel.clear()
        self._seen.clear()
        self._refreshed_at = None
        self._refresh()
        return self._hidden

    def healthy(self) -> bool:
        try:
            self._container.get_container_properties()
            return True
        except ResourceNotFoundError:
            # Ingestion creates the container on its first batch. Until then
            # storage is up with nothing to serve: an empty estate, not an outage.
            return True
        except Exception as exc:
            logger.warning("Blob container unreachable: %s", exc)
            return False

    def _newest(self) -> datetime | None:
        return max((max(readings) for readings in self._panel.values()), default=None)

    # ponytail: re-lists the container each refresh and parses a whole blob
    # into RAM before pruning. Fine for one estate on a 15-minute grid; move to
    # a queue consumer or a table if blobs or the window grow.
    def _refresh(self) -> None:
        now = time.monotonic()
        if self._refreshed_at is not None and now - self._refreshed_at < self._refresh_seconds:
            return
        self._refreshed_at = now

        try:
            published = list(self._container.list_blobs(include=["metadata"]))
        except ResourceNotFoundError:
            published = []

        self._hidden = 0
        for blob in published:
            if (blob.metadata or {}).get(DEMO_RESET) == "true":
                self._hidden += 1
                continue
            if blob.name in self._seen:
                continue
            try:
                text = self._container.download_blob(blob.name).readall().decode()
            except Exception as exc:
                logger.warning("Could not read %s, retrying next refresh: %s", blob.name, exc)
                continue
            self._seen.add(blob.name)
            self._fold(parse_cleaned_csv(text))
            logger.info("Merged %s", blob.name)

        self._prune()

    def _fold(self, rows: list[tuple[datetime, str, str, float]]) -> None:
        """
        Merge one batch into the panel. The replay restarts at its seed position, so a long batch
        that ends before the newest bucket held means the buckets after it belong to an earlier
        pass: drop them first, or "now" stays ahead of the replay and pruning eats the new pass.
        Folding the whole archive in name (arrival) order hits the same rule at each restart.
        """
        buckets = {bucket for bucket, *_ in rows}
        newest = self._newest()
        if len(buckets) >= REWIND_BUCKETS and newest is not None and max(buckets) < newest:
            end = max(buckets)
            for host, readings in list(self._panel.items()):
                for bucket in [bucket for bucket in readings if bucket > end]:
                    del readings[bucket]
                if not readings:
                    del self._panel[host]
        for bucket, host, metric, value in rows:
            self._panel[host].setdefault(bucket, {})[metric] = value

    def _prune(self) -> None:
        newest = self._newest()
        if newest is None:
            return
        cutoff = newest - self._window
        for host, readings in list(self._panel.items()):
            for bucket in [bucket for bucket in readings if bucket < cutoff]:
                del readings[bucket]
            if not readings:
                del self._panel[host]
