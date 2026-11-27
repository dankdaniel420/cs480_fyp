"""
Where evidence comes from, outside this service.

    FileRuleSource            the peer rules in data/peer_rules.json
    fetch_confirmed_verdicts  new alerts: the judge's confirmed verdicts (read only)

There is no log source: UBS logs aren't reachable, and generated ones read as
real. An RCA rests on the host's metrics and the models' results alone.
"""

import json
import logging
from pathlib import Path

import httpx
from pydantic import ValidationError

from app.config import settings
from app.schemas import Alert

logger = logging.getLogger(__name__)


# ======================================================================
# Peer rules file
# ======================================================================
#
# Loads the peer rules produced by app/analysis/peer_risk.py.
#
# The file is read once at startup. Missing file is not an error: the service
# runs without peer warnings, which is the correct behaviour for an estate
# where no rule held up.


class FileRuleSource:
    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._rules: dict[str, dict] = {}
        self._built_at: str | None = None
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            logger.warning(
                "No peer rules at %s - peer warnings are off. Build them with: python -m app.peer_rules <csv> --out %s",
                self._path,
                self._path,
            )
            return
        try:
            payload = json.loads(self._path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            logger.error("Could not read peer rules at %s: %s", self._path, exc)
            return

        self._built_at = payload.get("built_at")
        self._rules = {rule["trigger_host"]: rule for rule in payload.get("rules", [])}
        logger.info(
            "Loaded %d peer rules from %s (built %s)",
            len(self._rules),
            self._path,
            self._built_at,
        )

    def for_host(self, host: str) -> dict | None:
        return self._rules.get(host)

    def built_at(self) -> str | None:
        return self._built_at

    def healthy(self) -> bool:
        # Having no rules is a valid state, so this is always healthy once loaded.
        return True


# ======================================================================
# Judge verdicts
# ======================================================================
#
# RCA is a sibling of the judge: the judge decides whether a flag is real,
# RCA explains why. RCA only reads GET /verdicts; it never writes to the judge.
# A confirmed verdict becomes an Alert, keyed by the verdict id, so the same
# verdict is never investigated twice.

VERDICTS_PER_POLL = 200  # newest first; enough to cover a minute of flags


def fetch_confirmed_verdicts(client: httpx.Client) -> list[Alert]:
    response = client.get(f"{settings.judge_url}/verdicts", params={"limit": VERDICTS_PER_POLL})
    response.raise_for_status()

    alerts = []
    for verdict in response.json():
        if verdict.get("verdict") != "confirmed":
            continue
        # A repeat of an open incident was already investigated with the flag
        # that opened or escalated it; once per incident step, not per cadence.
        if verdict.get("incident_event") == "repeat":
            continue
        try:
            alerts.append(
                Alert(
                    alert_id=str(verdict["id"]),
                    host=verdict["host"],
                    detected_at=verdict["created_at"],
                    source_service=verdict["source_service"],
                    # The flagging model's own score; verdicts from before the judge
                    # stored it fall back to its confidence, which equals it when confirmed.
                    score=verdict["score"] if verdict.get("score") is not None else verdict["confidence"],
                    detail=(verdict.get("reason") or "")[:1000] or None,
                    observed_at=verdict.get("observed_at"),
                )
            )
        except (KeyError, ValidationError) as exc:
            logger.warning("Skipping verdict %s: %s", verdict.get("id"), exc)
    return alerts
