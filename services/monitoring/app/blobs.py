"""
Blob storage, the two ways this service uses it.

CleanData reads ingestion_cleaning's archive back (the truth predictions are scored
against, and what a retrain trains on). ModelStore keeps trained bundles and the
pointer to the current one, which the prediction service loads.

Time is the feed's, not the wall clock's: the incoming service replays real
exports, so "now" is the newest bucket archived.
"""

import io
import json
import logging
import threading
import time

import joblib
import moe
import pandas as pd
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

logger = logging.getLogger(__name__)

POINTER_BLOB = "moe/current.json"

# Demo injections (SCRUM-226) are archived under names with this marker; they are never real data.
INJECT_MARKER = "inject-"


class CleanData:
    def __init__(self, container_client, keep_days: int, refresh_seconds: int) -> None:
        self._container = container_client
        self._keep = pd.Timedelta(days=keep_days)
        self._refresh_seconds = refresh_seconds
        self._seen: set[str] = set()
        self._long = pd.DataFrame(columns=["event_time", "host_id", "metric_name", "value"])
        self._readings: dict[str, pd.DataFrame] = {}
        self._refreshed_at: float | None = None
        self._lock = threading.Lock()

    def readings(self) -> dict[str, pd.DataFrame]:
        """host -> its readings, indexed by bucket, one column per cleaned metric name."""
        self.refresh()
        return self._readings

    def newest(self) -> pd.Timestamp | None:
        self.refresh()
        return self._long["event_time"].max() if len(self._long) else None

    # ponytail: re-lists the container each refresh and keeps the window in RAM
    # (~3M rows for 120 days of 24 hosts). Move to a table if hosts or the window grow.
    def refresh(self) -> None:
        with self._lock:
            now = time.monotonic()
            if self._refreshed_at is not None and now - self._refreshed_at < self._refresh_seconds:
                return
            self._refreshed_at = now
            try:
                names = [
                    blob.name
                    for blob in self._container.list_blobs()
                    if blob.name not in self._seen and INJECT_MARKER not in blob.name
                ]
            except ResourceNotFoundError:  # ingestion creates it on its first batch
                names = []
            batches = []
            for name in sorted(names):
                try:
                    batches.append(pd.read_csv(io.BytesIO(self._container.download_blob(name).readall())))
                except Exception as exc:
                    logger.warning("Could not read %s, retrying next refresh: %s", name, exc)
                    continue
                self._seen.add(name)
            if not batches:
                return
            rows = pd.concat([self._long, *batches], ignore_index=True)
            rows["event_time"] = pd.to_datetime(rows["event_time"], utc=True)
            rows["value"] = pd.to_numeric(rows["value"], errors="coerce")
            # A later batch wins for a bucket two carry.
            rows = rows.dropna(subset=["value"]).drop_duplicates(["event_time", "host_id", "metric_name"], keep="last")
            self._long = rows[rows["event_time"] >= rows["event_time"].max() - self._keep]
            wide = self._long.pivot_table(
                index=["host_id", "event_time"], columns="metric_name", values="value", aggfunc="last"
            )
            self._readings = {host: frame.droplevel("host_id") for host, frame in wide.groupby(level="host_id")}
            logger.info("Merged %d clean batch(es); %d hosts", len(batches), len(self._readings))


class ModelStore:
    def __init__(self, container_client, default_path: str) -> None:
        self._container = container_client
        self._default_path = default_path
        self._cache: dict[str, dict] = {}

    def _pointer(self) -> dict | None:
        try:
            return json.loads(self._container.download_blob(POINTER_BLOB).readall())
        except ResourceNotFoundError:
            return None

    def current(self) -> dict:
        """The bundle prediction is serving: the promoted one, else the one baked into its image."""
        pointer = self._pointer()
        if pointer is None:
            if "default" not in self._cache:
                self._cache["default"] = moe.load(self._default_path)
            return self._cache["default"]
        if pointer["version"] not in self._cache:
            bundle = joblib.load(io.BytesIO(self._container.download_blob(pointer["blob"]).readall()))
            bundle["version"] = pointer["version"]
            self._cache[pointer["version"]] = bundle
        return self._cache[pointer["version"]]

    def current_version(self) -> str:
        pointer = self._pointer()
        return pointer["version"] if pointer else self.current()["version"]

    @staticmethod
    def blob_name(version: str) -> str:
        return f"moe/{version}.joblib"

    def save(self, bundle: dict) -> None:
        try:
            self._container.create_container()
        except ResourceExistsError:
            pass
        buffer = io.BytesIO()
        joblib.dump(bundle, buffer)
        self._container.upload_blob(self.blob_name(bundle["version"]), buffer.getvalue(), overwrite=True)
        self._cache[bundle["version"]] = bundle

    def promote(self, version: str) -> None:
        """Point prediction at this version; it loads it on its next batch."""
        pointer = {"version": version, "blob": self.blob_name(version)}
        self._container.upload_blob(POINTER_BLOB, json.dumps(pointer), overwrite=True)
