"""The clean archive read back, the model store, and the retrain's failure paths."""

import json

import pandas as pd
import pytest
from app import retrain
from app.blobs import CleanData, ModelStore
from app.config import settings
from app.storage import MemoryRepository
from conftest import BUNDLE, BUNDLE_PATH, FRAMES, HOSTS, TIMES, FakeContainer, clean_csv


def test_later_batches_win_and_old_buckets_are_pruned():
    first = {HOSTS[0]: FRAMES[HOSTS[0]].iloc[:10]}
    fix = {HOSTS[0]: FRAMES[HOSTS[0]].iloc[9:10] * 2}
    later = {HOSTS[0]: FRAMES[HOSTS[0]].iloc[-1:]}  # ten days on
    container = FakeContainer({"a/1.csv": clean_csv(first), "b/2.csv": clean_csv(fix)})
    clean = CleanData(container, keep_days=1, refresh_seconds=0)

    assert clean.readings()[HOSTS[0]].loc[TIMES[9], "Avg_CPU"] == pytest.approx(fix[HOSTS[0]]["Avg_CPU"].iloc[0])
    container.upload_blob("c/3.csv", clean_csv(later))
    assert clean.newest() == TIMES[-1]
    assert list(clean.readings()[HOSTS[0]].index) == [TIMES[-1]]  # the rest is over a day older


def test_an_unreadable_blob_is_retried_and_a_missing_container_is_empty():
    container = FakeContainer({"a/1.csv": clean_csv(FRAMES)})
    container.unreadable.add("a/1.csv")
    clean = CleanData(container, keep_days=30, refresh_seconds=0)
    assert clean.newest() is None
    container.unreadable.clear()
    assert clean.newest() == TIMES[-1]

    assert CleanData(FakeContainer(exists=False), 30, 0).readings() == {}


def test_refreshes_are_throttled():
    container = FakeContainer()
    clean = CleanData(container, keep_days=30, refresh_seconds=3600)
    assert clean.newest() is None
    container.upload_blob("a/1.csv", clean_csv(FRAMES))
    assert clean.newest() is None  # not re-listed within the hour


def test_the_store_serves_the_promoted_bundle_else_the_baked_in_one():
    container = FakeContainer(exists=False)
    store = ModelStore(container, str(BUNDLE_PATH))
    assert store.current_version() == "moe_w1_005_Standard_prc_p99_min1_v2_joint"

    store.save({**BUNDLE, "version": "moe_b"})
    store.promote("moe_b")
    assert json.loads(container.blobs["moe/current.json"])["blob"] == "moe/moe_b.joblib"
    assert store.current_version() == "moe_b"

    fresh = ModelStore(container, str(BUNDLE_PATH))  # another replica: loads it from blob
    assert fresh.current()["version"] == "moe_b" and set(fresh.current()["scaler"]) == set(BUNDLE["scaler"])


def test_a_retrain_with_no_clean_data_is_recorded_as_failed():
    repository = MemoryRepository()
    empty = CleanData(FakeContainer(), 120, 0)
    retrain.run("moe_x", empty, ModelStore(FakeContainer(), str(BUNDLE_PATH)), repository, settings)
    assert repository.get_version("moe_x")["status"] == "failed"
    assert "No clean data" in repository.get_version("moe_x")["error"]


def test_a_retrain_needs_a_day_of_history_before_the_holdout():
    repository = MemoryRepository()
    short = {h: f.iloc[-100:] for h, f in FRAMES.items()}  # all inside the holdout
    clean = CleanData(FakeContainer({"a.csv": clean_csv(short)}), 120, 0)
    retrain.run("moe_y", clean, ModelStore(FakeContainer(), str(BUNDLE_PATH)), repository, settings)
    assert "before the holdout" in repository.get_version("moe_y")["error"]


def test_holdout_scoring_skips_hosts_with_no_holdout_buckets():
    with pytest.raises(ValueError, match="No holdout buckets"):
        retrain.holdout_summary(BUNDLE, FRAMES, TIMES[-1] + pd.Timedelta(days=1))


def test_a_short_holdout_scores_only_its_own_buckets():
    holdout = retrain.holdout_summary(BUNDLE, FRAMES, TIMES[-96])
    assert holdout["buckets"] == 2 * 96 and holdout["experts"]["load"]["tp"] >= 20


def test_injected_blobs_are_never_downloaded():
    class Recording(FakeContainer):
        def __init__(self, blobs):
            super().__init__(blobs)
            self.downloaded = []

        def download_blob(self, name):
            self.downloaded.append(name)
            return super().download_blob(name)

    container = Recording(
        {
            "a/real.csv": clean_csv({HOSTS[0]: FRAMES[HOSTS[0]].iloc[:10]}),
            "b/inject-3f2a9c.csv": clean_csv({HOSTS[0]: FRAMES[HOSTS[0]].iloc[10:20] * 0 + 1000}),
        }
    )
    clean = CleanData(container, keep_days=30, refresh_seconds=0)

    assert clean.newest() == TIMES[9]
    assert container.downloaded == ["a/real.csv"]


def _retrain(monkeypatch, rows):
    from app import labels

    monkeypatch.setattr(labels, "fetch_or_none", lambda url: rows)
    repository = MemoryRepository()
    clean = CleanData(FakeContainer({"a.csv": clean_csv(FRAMES)}), 120, 0)
    retrain.run("moe_z", clean, ModelStore(FakeContainer(), str(BUNDLE_PATH)), repository, settings)
    return repository.get_version("moe_z")


def test_a_retrain_stores_the_label_check_for_both_models(monkeypatch):
    rows = [
        {
            "incident_id": "a",
            "host": HOSTS[0],
            "label": "real_incident",
            "labelled_at": "2026-11-01T00:00:00Z",
            "first_observed_at": TIMES[-20].isoformat(),
            "last_observed_at": TIMES[-10].isoformat(),
        }
    ]
    version = _retrain(monkeypatch, rows)
    assert version["status"] == "candidate", version["error"]
    labelled = version["holdout"]["labelled"]
    assert (labelled["incidents"], labelled["real"], labelled["false_alarm"], labelled["skipped"]) == (1, 1, 0, 0)
    assert labelled["current"]["real_flagged"] == 1 and set(labelled["candidate"]) == {"real_flagged", "false_flagged"}


def test_a_retrain_finishes_with_the_judge_down(monkeypatch):
    version = _retrain(monkeypatch, None)
    assert version["status"] == "candidate", version["error"]
    assert version["holdout"]["labelled"] is None
