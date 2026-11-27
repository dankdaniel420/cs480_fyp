"""
The label check: of the incidents operators labelled, which does a model flag?

Labels are read from the judge (read only, one try, short timeout) and a model is
scored on the readings around each incident. Labels check a model; they do not train it.
A false alarm is never inferred: only what a person labelled is counted.
"""

import logging
from datetime import datetime, timedelta, timezone

import httpx
import moe
import pandas as pd

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5
MAX_DAYS = 366  # the judge's longest range
BUCKET = pd.Timedelta(minutes=15)


def fetch(judge_url: str, now: datetime | None = None) -> list[dict]:
    """Every labelled incident the judge holds for the last year. Raises on any failure; the caller decides."""
    to = (now or datetime.now(timezone.utc)).date() + timedelta(days=1)
    response = httpx.get(
        f"{judge_url}/labels", params={"from": str(to - timedelta(days=MAX_DAYS)), "to": str(to)}, timeout=TIMEOUT_SECONDS
    )
    response.raise_for_status()
    return response.json()


def fetch_or_none(judge_url: str | None) -> list[dict] | None:
    """`fetch`, with "unavailable" as None: no URL set, or the judge did not answer."""
    if not judge_url:
        return None
    try:
        return fetch(judge_url)
    except Exception as exc:  # a retrain and a read must finish with the judge down
        logger.warning("Labels unavailable from %s: %s", judge_url, exc)
        return None


def check(bundle: dict, readings: dict[str, pd.DataFrame], rows: list[dict]) -> dict:
    """
    Counts for one bundle. An incident is flagged when any bucket from one before its
    data-time span to one after is. One with no span, an unknown host or no kept data is skipped.
    """
    out = dict.fromkeys(("real", "real_flagged", "false_alarm", "false_flagged", "skipped"), 0)
    features: dict[str, pd.DataFrame] = {}
    for row in rows:
        host, first, last = row["host"], row.get("first_observed_at"), row.get("last_observed_at")
        if first is None or last is None or host not in readings or host not in bundle["scaler"]:
            out["skipped"] += 1
            continue
        if host not in features:
            features[host] = moe.host_features(readings[host], host)[0]
        start, end = pd.to_datetime(first, utc=True) - BUCKET, pd.to_datetime(last, utc=True) + BUCKET
        window = features[host].loc[start:end]
        if window.empty:
            out["skipped"] += 1
            continue
        kind, flagged = ("real", "real_flagged") if row["label"] == "real_incident" else ("false_alarm", "false_flagged")
        out[kind] += 1
        out[flagged] += int(moe.score(bundle, host, window)["flagged"].any())
    return {"incidents": len(rows), **out}
