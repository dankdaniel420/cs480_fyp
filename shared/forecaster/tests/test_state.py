import numpy as np
import pandas as pd
import pytest
from forecaster.state import StateStore
from forecasting import REQUIRED_METRICS


def make_long(times, hosts, values=None):
    rows = []
    for host in hosts:
        for time in times:
            for metric in REQUIRED_METRICS:
                rows.append(
                    {
                        "event_time": time,
                        "host_id": host,
                        "metric_name": metric,
                        "value": float(len(rows)) if values is None else values,
                    }
                )
    return pd.DataFrame(rows)


def test_ingest_pivots_to_per_host_frames():
    store = StateStore(max_rows=500, min_rows=96)
    times = [pd.Timestamp("2026-08-01 00:00:00", tz="UTC"), pd.Timestamp("2026-08-01 00:15:00", tz="UTC")]
    long_df = make_long(times, ["h1", "h2"], values=1.0)

    new_keys = store.ingest_long(long_df)

    assert set(store.hosts) == {"h1", "h2"}
    assert new_keys == {(t, h) for h in ("h1", "h2") for t in times}
    for frame in store.hosts.values():
        assert list(frame.columns) == REQUIRED_METRICS
        assert len(frame) == 2


def test_ready_requires_min_rows():
    store = StateStore(max_rows=500, min_rows=96)
    times = pd.date_range("2026-08-01 00:00:00", periods=96, freq="15min", tz="UTC")
    long_df = make_long(times, ["h1"], values=1.0)

    store.ingest_long(long_df)

    assert store.ready("h1")
    assert not store.ready("unknown")


def test_new_keys_only_include_rows_after_previous_max():
    store = StateStore(max_rows=500, min_rows=96)
    first = pd.date_range("2026-08-01 00:00:00", periods=3, freq="15min", tz="UTC")
    second = pd.date_range("2026-08-01 00:30:00", periods=2, freq="15min", tz="UTC")

    store.ingest_long(make_long(first, ["h1"], values=1.0))
    new_keys = store.ingest_long(make_long(second, ["h1"], values=2.0))

    assert new_keys == {(second[1], "h1")}


def test_grid_padding_inserts_missing_slots():
    store = StateStore(max_rows=500, min_rows=96)
    times = [
        pd.Timestamp("2026-08-01 00:00:00", tz="UTC"),
        pd.Timestamp("2026-08-01 00:30:00", tz="UTC"),
    ]
    store.ingest_long(make_long(times, ["h1"], values=1.0))

    frame = store.hosts["h1"]
    assert len(frame) == 3
    assert pd.Timestamp("2026-08-01 00:15:00", tz="UTC") in frame.index
    assert frame.loc[pd.Timestamp("2026-08-01 00:15:00", tz="UTC"), "Avg_CPU"] != 1.0 or np.isnan(
        frame.loc[pd.Timestamp("2026-08-01 00:15:00", tz="UTC"), "Avg_CPU"]
    )


def test_persistence_roundtrip(tmp_path):
    store = StateStore(max_rows=500, min_rows=96)
    times = pd.date_range("2026-08-01 00:00:00", periods=100, freq="15min", tz="UTC")
    store.ingest_long(make_long(times, ["h1", "h2"], values=1.0))
    path = tmp_path / "state.csv"
    store.save(path)

    restored = StateStore.load(path, max_rows=500, min_rows=96)

    assert set(restored.hosts) == {"h1", "h2"}
    assert restored.ready("h1")
    pd.testing.assert_frame_equal(
        restored.to_host_df().sort_values(["_time", "host"]).reset_index(drop=True),
        store.to_host_df().sort_values(["_time", "host"]).reset_index(drop=True),
    )


def test_ingest_rejects_missing_columns():
    store = StateStore()
    with pytest.raises(ValueError):
        store.ingest_long(pd.DataFrame({"event_time": [1]}))


def test_a_metric_the_batch_did_not_carry_is_kept_as_missing():
    store = StateStore()
    long_df = make_long([pd.Timestamp("2026-08-01 00:00:00", tz="UTC")], ["h1"], values=1.0)

    store.ingest_long(long_df[long_df["metric_name"] != "Avg_CPU"])

    assert list(store.hosts["h1"].columns) == REQUIRED_METRICS
    assert np.isnan(store.hosts["h1"]["Avg_CPU"].iloc[0])


def test_timestamps_without_a_zone_are_read_as_utc():
    store = StateStore()

    store.ingest_long(make_long(pd.date_range("2026-08-01 00:00:00", periods=2, freq="15min"), ["h1"], values=1.0))

    assert str(store.hosts["h1"].index.tz) == "UTC"


def test_an_empty_store_saves_loads_and_flattens_to_the_right_shape(tmp_path):
    empty = StateStore()

    assert list(empty.to_host_df().columns) == ["_time", "host"] + REQUIRED_METRICS
    assert list(empty.to_long().columns) == ["_time", "host", "metric", "value"]
    assert StateStore.load(tmp_path / "never-saved.csv").hosts == {}
