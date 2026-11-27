"""
Ingestion contract. Everything above this line works with hosts and readings,
not with whatever produced them.
"""

from datetime import datetime
from typing import Protocol


class MetricsSource(Protocol):
    def hosts(self) -> list[str]: ...

    def latest_bucket(self) -> datetime:
        """The newest bucket the source can answer for."""

    def series(self, host: str, since: datetime, until: datetime, keys: list[str]) -> list[dict]:
        """Tidy panel rows for one host, oldest first."""

    def oldest_bucket(self, host: str) -> datetime | None:
        """The host's oldest retained bucket, None when it has no readings."""

    def latest(self) -> list[tuple[str, datetime, dict]]:
        """(host, bucket, values) for every host at the newest bucket."""

    def healthy(self) -> bool:
        """Whether the underlying feed can currently be reached."""

    def reset(self) -> int:
        """Show the feed as it really is again (re-read it); the number of demo injections hidden."""
