import threading

from app.schemas import ForecastRecord


class LatestForecasts:
    """
    Each host's newest forecast, in memory: a new batch replaces what it held
    for the hosts it covers. A restart shows none until the next batch.

    ponytail: storing every forecast (a history in Postgres) is a future
    feature; add a repository beside this one when it's picked up.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_host: dict[str, ForecastRecord] = {}

    def replace(self, records: list[ForecastRecord]) -> None:
        with self._lock:
            self._by_host.update({record.host: record for record in records})

    def list(self, host: str | None, limit: int) -> list[ForecastRecord]:
        """Newest first; one host's, or every host's."""
        with self._lock:
            records = [self._by_host[host]] if host in self._by_host else [] if host else list(self._by_host.values())
        return sorted(records, key=lambda record: record.created_at, reverse=True)[:limit]
