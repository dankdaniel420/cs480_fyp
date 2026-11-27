import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tranad  # noqa: E402

BUNDLE = Path(__file__).resolve().parents[2] / "models" / "tranad" / "tranad.pt"
START = pd.Timestamp("2026-08-01T00:00Z")


def _batch(buckets: dict[str, list[dict[str, float]]], start: pd.Timestamp = START) -> bytes:
    """A cleaned batch, as ingestion_cleaning publishes it. buckets: host -> one {metric: value} per 15 minutes."""
    rows = [
        ((start + pd.Timedelta(minutes=15 * i)).isoformat(), host, metric, value)
        for host, readings in buckets.items()
        for i, reading in enumerate(readings)
        for metric, value in reading.items()
    ]
    return pd.DataFrame(rows, columns=["event_time", "host_id", "metric_name", "value"]).to_csv(index=False).encode()


def _quiet(d: tranad.Detector, host: str, **at: float) -> dict[str, float]:
    """
    Readings 5% of the way through each metric's training range on this host: the committed model
    scores that under 0.02 of the line on every host. at: metric -> multiples of the range instead.
    """
    i = d.hosts[host]
    return {m: float(d.lo[i, j] + at.get(m, 0.05) * d.scale[i, j]) for j, m in enumerate(d.metrics)}


def test_a_spike_goes_over_the_line_and_names_its_metric():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))

    quiet = d.detect(_batch({host: [_quiet(d, host)] * 12}))
    assert [r["host"] for r in quiet] == [host] and quiet[0]["ratio"] < 0.1

    spike = d.detect(_batch({host: [_quiet(d, host, **{"Avg Wait": 20})]}, START + pd.Timedelta(hours=3)))[0]
    assert spike["ratio"] > 10
    assert spike["time"] == START + pd.Timedelta(hours=3)
    assert spike["metrics"][0]["metric"] == "Avg Wait" and spike["metrics"][0]["share"] > 0.5
    assert abs(sum(m["share"] for m in spike["metrics"]) - 1) < 1e-4


def test_nothing_is_scored_until_a_full_window_and_history_is_capped_at_a_day():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))

    assert d.detect(_batch({host: [_quiet(d, host)] * (d.window - 1)})) == []
    assert len(d.detect(_batch({host: [_quiet(d, host)]}, START + (d.window - 1) * pd.Timedelta("15min")))) == 1
    d.detect(_batch({host: [_quiet(d, host)] * 200}, START + pd.Timedelta(days=1)))
    assert len(d.frame) == tranad.HISTORY
    assert d.frame.index[-1] == START + pd.Timedelta(days=1) + 199 * pd.Timedelta("15min")


def test_only_the_newest_bucket_is_scored_and_only_for_hosts_with_a_reading_in_it():
    d = tranad.Detector(BUNDLE)
    a, b = list(d.hosts)[:2]

    # A day in one batch (the replay's seed), b's last reading an hour before the end.
    results = d.detect(_batch({a: [_quiet(d, a)] * 96, b: [_quiet(d, b)] * 92}))
    assert [(r["host"], r["time"]) for r in results] == [(a, START + 95 * pd.Timedelta("15min"))]


def test_a_restarted_feed_starts_the_history_over():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))
    d.detect(_batch({host: [_quiet(d, host)] * 20}, START + pd.Timedelta(days=5)))

    results = d.detect(_batch({host: [_quiet(d, host)] * 12}))
    assert d.frame.index[-1] == START + 11 * pd.Timedelta("15min")
    assert results[0]["time"] == START + 11 * pd.Timedelta("15min")


def test_a_metric_never_reported_says_so():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))
    readings = {m: v for m, v in _quiet(d, host).items() if m != "memUsedPct"}
    result = d.detect(_batch({host: [readings] * 12}))[0]

    assert {m["metric"]: m["reading"] for m in result["metrics"]}["memUsedPct"] == "memUsedPct no reading"


def test_hosts_the_model_does_not_know_are_listed_not_scored():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))
    results = d.detect(_batch({host: [_quiet(d, host)] * 12, "new.host": [{"Avg_CPU": 50.0}] * 12}))

    assert [r["host"] for r in results] == [host]
    assert d.unknown == {"new.host"}


def test_swap_is_read_as_its_increase_per_bucket():
    frame = pd.DataFrame({"pgSwapOutGB": [5.0, 5.0, 8.0, np.nan, 2.0], "Avg_CPU": [1.0, np.nan, 3.0, 4.0, 5.0]})
    x = tranad.prepare(frame, ["Avg_CPU", "pgSwapOutGB"], ["pgSwapOutGB"])

    # A gap carries the last reading forward; a fall (a counter reset) is no increase.
    assert x.tolist() == [[1, 0], [1, 0], [3, 3], [4, 0], [5, 0]]


def test_a_host_alerts_once_per_episode():
    send, kept = tranad.alerts({"a": 2.0, "b": 0.5}, set())
    assert (send, kept) == (["a"], set())

    # Still over: not sent again. c wasn't scored this batch: keeps its state.
    send, kept = tranad.alerts({"a": 3.0, "b": 0.5}, {"a", "c"})
    assert (send, kept) == ([], {"a", "c"})

    # Back under, then over again: a new episode.
    send, kept = tranad.alerts({"a": 0.9}, {"a"})
    assert (send, kept) == ([], set())
    assert tranad.alerts({"a": 1.1}, kept)[0] == ["a"]


def test_the_judge_gets_how_far_over_the_line_and_why():
    result = {
        "host": "h",
        "time": START,
        "ratio": 5.0,
        "metrics": [
            {"metric": "Avg Wait", "share": 0.9, "reading": "Avg Wait 105 ms"},
            {"metric": "pgSwapOutGB", "share": 0.06, "reading": "pgSwapOutGB rose by 3 GB"},
            {"metric": "Avg_CPU", "share": 0.03, "reading": "Avg_CPU 40"},
            {"metric": "LoadAvg", "share": 0.01, "reading": "LoadAvg 1"},
        ],
    }
    body = tranad.submission(result, "x" * 200)

    assert body["score"] == 0.8 and body["source_service"] == "detection" and len(body["source_id"]) == 128
    assert body["observed_at"] == "2026-08-01T00:00:00+00:00"
    # Avg_CPU's 3% is too small a part to name.
    assert body["detail"] == (
        "TranAD's anomaly score for the 2026-08-01 00:00 UTC bucket is 5.0× this host's alarm level. Behind it: "
        "Avg Wait 105 ms (90% of the score); pgSwapOutGB rose by 3 GB (6% of the score)."
    )


def test_readings_are_written_for_people():
    """F20: testers read "Write/S 1.227e+05" in an alert."""
    expected = {122700.4: "122,700", 2624.0: "2,624", 104.9: "105", 48.34: "48.3", 5.0: "5", 0.3: "0.3"}
    expected |= {0.00012: "0.0001", 0.0: "0"}
    assert {v: tranad.readable(v) for v in expected} == expected

    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))
    reading = {m: 1.0 for m in d.metrics} | {"Write/S": 122700.4, "Avg Wait": 48.34, "Avg_CPU": 97.0}
    result = d.detect(_batch({host: [reading] * 12}))[0]
    readings = {m["metric"]: m["reading"] for m in result["metrics"]}
    assert readings["Write/S"] == "Write/S 122,700"
    assert readings["Avg Wait"] == "Avg Wait 48.3 ms" and readings["Avg_CPU"] == "Avg_CPU 97%"
    assert readings["pgSwapOutGB"] == "pgSwapOutGB rose by 0 GB"


def test_a_restore_skips_cells_that_have_aged_out_of_the_history():
    d = tranad.Detector(BUNDLE)
    host = next(iter(d.hosts))
    d.detect(_batch({host: [_quiet(d, host)] * 12}))
    record: dict = {}
    d.detect(_batch({host: [_quiet(d, host, **{"Avg Wait": 20})]}, START + pd.Timedelta(hours=3)), record)
    assert record

    d.detect(_batch({host: [_quiet(d, host)] * 200}, START + pd.Timedelta(days=1)))  # the injected bucket has aged out
    assert d.restore(record) == 0 and record == {}
