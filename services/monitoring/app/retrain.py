"""
Retraining and promotion. A retrain trains a candidate with the notebook's pipeline
(moe.train) on the clean history before the holdout, scores it and the current model
on the holdout, and stores the candidate beside its scores. Nothing changes for
prediction until someone promotes it.
"""

import logging
from datetime import datetime, timezone

import moe
import pandas as pd

from app import evaluate, labels
from app.blobs import CleanData, ModelStore
from app.config import Settings
from app.storage import Repository

logger = logging.getLogger(__name__)

MIN_TRAIN_ROWS = 96  # a host with under a day of history before the holdout is left out


def new_version() -> str:
    return f"moe_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"


def holdout_summary(bundle: dict, readings: dict[str, pd.DataFrame], since: pd.Timestamp) -> dict:
    """How `bundle` scores the buckets from `since` on. Features come from each host's whole history."""
    predictions, actual = [], []
    for host, frame in readings.items():
        features, _ = moe.host_features(frame, host)
        status = moe.status(features)
        held = features.index >= since
        if not held.any():
            continue
        predictions.append(moe.score(bundle, host, features[held]).rename_axis("time").reset_index().assign(host=host))
        actual.append(status[held].rename_axis("time").reset_index().assign(host=host))
    if not predictions:
        raise ValueError("No holdout buckets to score")
    return evaluate.summary(evaluate.join(pd.concat(predictions), pd.concat(actual)))


def label_check(candidate: dict, current: dict, readings: dict[str, pd.DataFrame], rows: list[dict] | None) -> dict | None:
    """Both models against the same labelled incidents; None when the labels could not be read."""
    if rows is None:
        return None
    try:
        ours, theirs = labels.check(candidate, readings, rows), labels.check(current, readings, rows)
    except Exception:  # the check is evidence, never a reason to lose a trained candidate
        logger.exception("Label check failed")
        return None
    return {
        "incidents": ours["incidents"],
        "skipped": ours["skipped"],
        "real": ours["real"],
        "false_alarm": ours["false_alarm"],
        "candidate": {k: ours[k] for k in ("real_flagged", "false_flagged")},
        "current": {k: theirs[k] for k in ("real_flagged", "false_flagged")},
    }


def run(version: str, clean: CleanData, models: ModelStore, repository: Repository, settings: Settings) -> None:
    """Train and score one candidate. Runs on a background thread; a failure is recorded on its row."""
    repository.save_version({"version": version, "status": "training"})
    try:
        readings, as_of = clean.readings(), clean.newest()
        if as_of is None:
            raise ValueError("No clean data to train on yet")
        holdout_start = as_of - pd.Timedelta(days=settings.holdout_days)
        train_start = holdout_start - pd.Timedelta(days=settings.train_days)
        training = {h: r[(r.index >= train_start) & (r.index < holdout_start)] for h, r in readings.items()}
        training = {h: r for h, r in training.items() if len(r) >= MIN_TRAIN_ROWS}
        if not training:
            raise ValueError(f"No host has {MIN_TRAIN_ROWS} buckets before the holdout ({holdout_start:%Y-%m-%d %H:%M})")

        current = models.current()
        candidate = moe.train(training, version)
        # Both models on the same hosts, so the comparison is like for like.
        shared = {h: readings[h] for h in set(candidate["scaler"]) & set(current["scaler"])}
        holdout = {
            "from": holdout_start.isoformat(),
            "to": as_of.isoformat(),
            "hosts": len(shared),
            "candidate": holdout_summary(candidate, shared, holdout_start),
            "current": {"version": current["version"], **holdout_summary(current, shared, holdout_start)},
            "labelled": label_check(candidate, current, shared, labels.fetch_or_none(settings.judge_url)),
        }
        models.save(candidate)
        repository.save_version(
            {
                "version": version,
                "status": "candidate",
                "trained_from": candidate["trained_from"],
                "trained_to": candidate["trained_to"],
                "holdout": holdout,
            }
        )
        logger.info(
            "Retrained %s on %d hosts; holdout F1 %s vs current %s",
            version,
            len(training),
            holdout["candidate"]["f1"],
            holdout["current"]["f1"],
        )
    except Exception as exc:
        logger.exception("Retrain %s failed", version)
        repository.save_version({"version": version, "status": "failed", "error": str(exc)[:500]})


class PromotionError(Exception):
    pass


def promote(
    version: str, actor: str, models: ModelStore, repository: Repository, max_fpr: float, reason: str | None = None
) -> dict:
    """
    Make a candidate the model prediction serves; the one it replaces is retired. A candidate the gate calls
    Worse needs a reason of at least REASON_MIN characters, which is stored on the version.
    """
    row = repository.get_version(version)
    if row is None:
        raise LookupError(version)
    if row["status"] != "candidate":
        raise PromotionError(f"{version} is {row['status']}; only a candidate can be promoted")
    reason = (reason or "").strip() or None
    if row.get("holdout"):
        gate = evaluate.promote_verdict(row["holdout"], max_fpr)
        if gate["verdict"] == "worse" and (reason is None or len(reason) < evaluate.REASON_MIN):
            raise PromotionError(
                f"{version} scored worse: {'; '.join(gate['reasons'])}. "
                f"Give a reason of at least {evaluate.REASON_MIN} characters to promote it anyway."
            )
    previous = models.current_version()
    models.promote(version)
    repository.save_version({**(repository.get_version(previous) or {"version": previous}), "status": "retired"})
    promoted = {
        **row,
        "status": "current",
        "promoted_at": datetime.now(timezone.utc),
        "promoted_by": actor,
        "promote_reason": reason,
    }
    repository.save_version(promoted)
    return repository.get_version(version)
