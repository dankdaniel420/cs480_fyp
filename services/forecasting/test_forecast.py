import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import forecast  # noqa: E402

START = pd.Timestamp("2026-05-01T00:00Z")
DAY = 96


def _batch(series: dict[tuple[str, str], list[float]], start: pd.Timestamp = START) -> bytes:
    """A cleaned batch, as ingestion_cleaning publishes it. series: (host, metric) -> values."""
    rows = [
        ((start + pd.Timedelta(minutes=15 * i)).isoformat(), host, metric, value)
        for (host, metric), values in series.items()
        for i, value in enumerate(values)
    ]
    return pd.DataFrame(rows, columns=["event_time", "host_id", "metric_name", "value"]).to_csv(index=False).encode()


def _flat(levels: dict[str, float]):
    """A stand-in model: each metric's deciles sit at its level, +-1 per decile, in the history's column order."""

    def forecast_fn(contexts):
        return np.stack(
            [np.broadcast_to(level + np.arange(-4, 5, dtype=np.float32), (forecast.FORECAST_STEPS, 9)) for level in levels]
        )

    return forecast_fn


def _run(history, per_series):
    """forecast_all with a stand-in that forecasts each series at per_series[(host, metric)]."""
    order = [col for col in history.frame.columns if history.frame[col].notna().sum() >= forecast.MIN_HISTORY]
    return forecast.forecast_all(history, _flat([per_series[c] for c in order]))


def _spiky(n: int, base: float, spike: float, every: int = 50) -> list[float]:
    """Mostly base, with a spike every `every` buckets: a percentile line above the base."""
    return [spike if i % every == 0 else base + (i % 7) for i in range(n)]


def test_exceed_prob_brackets_the_threshold():
    deciles = np.broadcast_to(np.arange(10, 100, 10, dtype=np.float32), (1, 1, 9))  # 10..90
    prob = lambda t: forecast.exceed_prob(deciles, np.array([t], dtype=np.float32))[0, 0]  # noqa: E731

    assert abs(prob(50) - 0.5) < 1e-6
    assert prob(5) > 0.9 and prob(95) < 0.1
    assert prob(1) > prob(5) and prob(99) < prob(95)


def test_a_restarted_seed_drops_the_readings_it_overtook():
    history = forecast.History()
    seed = _batch({("h", "Avg_CPU"): [10.0] * (2 * DAY)})
    history.add_batch(seed)
    history.add_batch(_batch({("h", "Avg_CPU"): [99.0] * 5}, start=START + pd.Timedelta(minutes=15 * 2 * DAY)))
    assert history.frame.index[-1] == START + pd.Timedelta(minutes=15 * (2 * DAY + 4))

    history.add_batch(seed)  # the replay starts over
    one = START + pd.Timedelta(minutes=15 * 2 * DAY)
    history.add_batch(_batch({("h", "Avg_CPU"): [11.0]}, start=one))

    assert history.frame.index[-1] == one
    assert history.frame[("h", "Avg_CPU")].iloc[-1] == 11.0


def test_history_keeps_every_metric_merges_batches_and_caps_the_window():
    history = forecast.History(context=10)

    assert history.add_batch(_batch({("a", "Avg_CPU"): [1.0] * 6, ("a", "LoadAvg"): [2.0] * 6})) == 12
    # Overlaps the last two buckets and runs past the cap: newer values win, oldest drop off.
    history.add_batch(_batch({("a", "Avg_CPU"): [9.0] * 8, ("b", "Avg_CPU"): [5.0] * 8}, start=START + pd.Timedelta(hours=1)))

    frame = history.frame
    assert len(frame) == 10 and history.hosts == ["a", "b"]
    assert list(frame.columns) == [("a", "Avg_CPU"), ("a", "LoadAvg"), ("b", "Avg_CPU")]
    assert frame[("a", "Avg_CPU")].iloc[-1] == 9.0 and frame[("a", "Avg_CPU")].iloc[0] == 1.0


def test_every_metric_is_forecast_but_only_defined_ones_get_a_breach():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): [95.0] * DAY, ("h", "memUsedGB"): [4.0] * DAY, ("h", "Req/S"): [10.0] * DAY}))

    out = _run(history, {("h", "Avg_CPU"): 95.0, ("h", "memUsedGB"): 4.0, ("h", "Req/S"): 10.0})["h"]

    assert set(out) == {"Avg_CPU", "memUsedGB", "Req/S"}
    assert out["Avg_CPU"]["threshold"] == 80.0 and min(out["Avg_CPU"]["breach"].values()) > 0.99
    assert out["memUsedGB"]["breach"] is None and out["Req/S"]["breach"] is None
    assert out["Req/S"]["q"].shape == (forecast.FORECAST_STEPS, 9)


def test_percentile_metrics_use_the_hosts_own_line():
    history = forecast.History()
    load = _spiky(2 * DAY, base=1.0, spike=20.0)
    history.add_batch(_batch({("h", "LoadAvg"): load}))

    line = forecast.threshold_for("LoadAvg", np.array(load, dtype=np.float32))
    calm = _run(history, {("h", "LoadAvg"): 2.0})["h"]["LoadAvg"]
    hot = _run(history, {("h", "LoadAvg"): 40.0})["h"]["LoadAvg"]

    assert 7.0 < line <= 20.0  # above the everyday load, at or below the spikes
    assert calm["threshold"] == line and max(calm["breach"].values()) < 0.01
    assert min(hot["breach"].values()) > 0.99


def test_a_flat_series_has_no_percentile_line():
    # The value it sits at is its 99th percentile, exceeded all the time: not a breach line.
    assert forecast.threshold_for("pgSwapOutGB", np.full(DAY, 3.0, dtype=np.float32)) is None
    assert forecast.threshold_for("Avg Wait", np.zeros(DAY, dtype=np.float32)) is None


def test_a_single_spike_is_not_a_sustained_breach_but_a_later_run_is():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): [30.0] * DAY}))

    def spike_then_run(contexts):
        q = np.broadcast_to(np.float32(30) + np.arange(-4, 5, dtype=np.float32), (len(contexts), 48, 9)).copy()
        q[:, 2] += 60  # one 15-minute step at ~90%: not sustained
        q[:, 30:34] += 60  # 7.5-8.5 h out: sustained for an hour
        return q

    breach = forecast.forecast_all(history, spike_then_run)["h"]["Avg_CPU"]["breach"]
    assert breach[1] < 0.01 and breach[4] < 0.01 and breach[12] > 0.9


def test_a_host_already_over_the_line_counts_from_the_first_forecast_step():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): [30.0] * (DAY - 1) + [95.0]}))

    def first_step_only(contexts):
        q = np.broadcast_to(np.float32(30) + np.arange(-4, 5, dtype=np.float32), (len(contexts), 48, 9)).copy()
        q[:, 0] += 65
        return q

    assert forecast.forecast_all(history, first_step_only)["h"]["Avg_CPU"]["breach"][1] > 0.99


def test_series_without_a_day_of_history_are_not_forecast():
    history = forecast.History()
    history.add_batch(_batch({("new", "Avg_CPU"): [95.0] * 10}))
    assert forecast.forecast_all(history, _flat([95.0])) == {}

    history.add_batch(_batch({("old", "Avg_CPU"): [95.0] * DAY}))
    assert list(_run(history, {("old", "Avg_CPU"): 95.0})) == ["old"]


def test_report_puts_the_forecast_and_the_breach_call_together():
    history = forecast.History()
    history.add_batch(
        _batch({("hot", "Avg_CPU"): [95.0] * DAY, ("hot", "Req/S"): [5.0] * DAY, ("idle", "Avg_CPU"): [20.0] * DAY})
    )
    forecasts = _run(history, {("hot", "Avg_CPU"): 95.0, ("hot", "Req/S"): 5.0, ("idle", "Avg_CPU"): 20.0})

    hot, idle = forecast.report(forecasts, history.frame.index[-1], horizon_h=4, flag_at=0.5)

    assert hot["host"] == "hot" and hot["will_breach"] and hot["breaching_metrics"] == ["Avg_CPU"]
    assert not idle["will_breach"] and idle["breaching_metrics"] == [] and idle["breach_score"] < 0.01
    cpu, req = hot["metrics"]
    assert cpu["metric"] == "Avg_CPU" and set(cpu["breach"]) == {"1h", "4h", "12h"}
    assert req["breach"] is None and req["threshold"] is None and req["sustain"] is None
    assert cpu["sustain"] == forecast.BREACHES["Avg_CPU"].sustain == 2
    assert len(cpu["forecast"]) == forecast.FORECAST_STEPS
    first = cpu["forecast"][0]
    assert first["time"] == (START + pd.Timedelta(minutes=15 * DAY)).isoformat()
    assert first["p10"] < first["p50"] < first["p90"]


def test_alerts_fire_once_per_episode():
    send, over = forecast.alerts({"a": 0.9, "b": 0.2}, active=set(), flag_at=0.5)
    assert send == ["a"] and over == {"a"}

    send, _ = forecast.alerts({"a": 0.95, "b": 0.2}, active={"a"}, flag_at=0.5)
    assert send == []  # still over: already sent

    send, over = forecast.alerts({"a": 0.1}, active={"a"}, flag_at=0.5)
    assert send == [] and over == set()  # dropped back: may fire again next time


def test_restore_skips_cells_that_have_aged_out_of_the_history():
    h = forecast.History(context=DAY)
    h.add_batch(_batch({("hot.tst", "Avg_CPU"): [95.0] * DAY}))
    record: dict = {}
    h.add_batch(_batch({("hot.tst", "Avg_CPU"): [5.0] * DAY}), record)
    assert len(record) == DAY

    h.add_batch(_batch({("hot.tst", "Avg_CPU"): [20.0] * DAY}, START + pd.Timedelta(days=1)))  # the injected day has aged out
    assert h.restore(record) == 0 and record == {}


def test_readings_are_plain_numbers_with_three_significant_figures():
    r = forecast.readable
    assert r(12345.6) == "12,346" and r(1.234e7) == "12,340,000" and r(100) == "100" and r(0) == "0"
    assert r(99.94) == "99.9" and r(8.2) == "8.2" and r(0.0123456) == "0.0123"
    for v in (12345.6, 1.234e7, 5e-5, 99.94, 1e9):
        assert "e" not in r(v)


def _since(values: list[float]):
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): values}))
    since = forecast.forecast_all(history, _flat([30.0]))["h"]["Avg_CPU"]["breached_since"]
    return since, history.frame.index


def test_breached_since_is_the_first_bucket_of_the_run_ending_at_the_newest_reading():
    since, index = _since([30.0] * (DAY - 3) + [100.0, 100.0, 90.0])
    assert since == index[-3]


def test_breached_since_needs_a_sustained_run_ending_now():
    assert forecast.BREACHES["Avg_CPU"].sustain == 2
    assert _since([30.0] * (DAY - 1) + [100.0])[0] is None  # one bucket
    assert _since([30.0] * (DAY - 4) + [100.0, 100.0, 30.0, 30.0])[0] is None  # ended before the origin
    assert _since([30.0] * (DAY - 4) + [100.0, 100.0, 30.0, 100.0])[0] is None  # one bucket since the dip
    assert _since([30.0] * (DAY - 2) + [100.0, float("nan"), 100.0])[0] is None  # a gap ends the run
    since, index = _since([100.0] * DAY)
    assert since == index[0]  # over for the whole history


def test_the_report_carries_breached_since_as_text():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): [30.0] * (DAY - 2) + [100.0, 100.0]}))
    forecasts = forecast.forecast_all(history, _flat([30.0]))
    (host,) = forecast.report(forecasts, history.frame.index[-1], 4, 0.5)
    assert host["metrics"][0]["breached_since"] == history.frame.index[-2].isoformat()


def test_recent_over_counts_the_last_16_readings_at_or_over_the_line():
    observed = np.array([9.0] * 20 + [1.0] * 16, np.float32)
    observed[-16], observed[-8], observed[-1] = 9.0, 9.0, 9.0  # three over; the 20 before the window do not count
    observed[-5] = np.nan  # a missing reading is not over the line
    assert forecast.recent_over(observed, 9.0) == 3  # 9.0 equals the line: counts
    assert forecast.recent_over(observed, 9.5) == 0


def test_recurrence_chance_reads_the_table_and_caps_the_count():
    assert forecast.recurrence_chance("Avg Wait", 3) == {1: 0.384, 4: 0.79, 12: 0.954}
    assert forecast.recurrence_chance("Avg Queue", 40)[4] == 0.956


def test_only_wait_and_queue_have_a_table():
    for metric in ("Avg_CPU", "LoadAvg", "pgSwapOutGB"):
        assert forecast.recurrence_chance(metric, 3) is None


def test_the_table_never_falls_with_the_count_or_the_horizon():
    for table in forecast.RECURRENCE.values():
        horizons = sorted(table)
        for row in table.values():
            assert row == sorted(row) and max(row) <= 0.99
        for shorter, longer in zip(horizons, horizons[1:]):
            assert all(a <= b for a, b in zip(table[shorter], table[longer]))


def _burst(n: int, over: list[int], line: float = 9.0) -> list[float]:
    """n readings of 1.0 with the line's value at the listed indices: the line is the 99th percentile, so `line`."""
    return [line if i in over else 1.0 for i in range(n)]


WAIT_3 = _burst(400, [10, 20, 390, 392, 394])  # 3 of the last 16 over the line
WAIT_2 = _burst(400, [10, 20, 30, 390, 392])
QUEUE_5 = _burst(400, [10, 20, 386, 388, 390, 392, 394])  # no two in a row: not a breach in progress


def _chance(series: list[float], metric: str, level: float = 1.0) -> dict:
    history = forecast.History()
    history.add_batch(_batch({("h", metric): series}))
    return _run(history, {("h", metric): level})["h"][metric]


def test_recurrence_lifts_the_wait_chance():
    wait = _chance(WAIT_3, "Avg Wait")
    assert wait["threshold"] == 9.0 and wait["recent_over"] == 3
    assert wait["breach"][4] == 0.79 and wait["forecast_breach"][4] <= 0.1
    assert _chance(WAIT_2, "Avg Wait")["breach"][4] == 0.455
    queue = _chance(QUEUE_5, "Avg Queue")
    assert queue["recent_over"] == 5 and queue["breach"][4] == 0.5


def test_the_forecast_wins_when_it_is_higher():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg Wait"): _burst(400, [10, 20, 30, 40, 50])}))  # nothing recent: count 0
    f = _run(history, {("h", "Avg Wait"): 20.0})["h"]["Avg Wait"]  # the whole forecast band is over the line
    assert f["recent_over"] == 0 and f["breach"][4] == f["forecast_breach"][4] > 0.9
    (host,) = forecast.report({"h": {"Avg Wait": f}}, history.frame.index[-1], 4, 0.5)
    assert host["metrics"][0]["basis"] == "forecast"


def test_metrics_without_a_table_are_untouched():
    spiky = _spiky(400, base=1.0, spike=20.0)
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg_CPU"): [95.0] * 400, ("h", "LoadAvg"): spiky, ("h", "pgSwapOutGB"): spiky}))
    out = _run(history, {("h", "Avg_CPU"): 95.0, ("h", "LoadAvg"): 15.0, ("h", "pgSwapOutGB"): 15.0})["h"]
    (host,) = forecast.report({"h": out}, history.frame.index[-1], 4, 0.5)
    reported = {m["metric"]: m for m in host["metrics"]}
    for metric, f in out.items():
        assert f["breach"] is f["forecast_breach"] and f["recurrence"] is None
        assert reported[metric]["breach"] == {f"{h}h": round(p, 4) for h, p in f["breach"].items()}
        assert reported[metric]["recent_over"] is None and reported[metric]["basis"] == "forecast"
    # Alerts read the forecast's own chance, which for these metrics is the served one.
    assert forecast.host_scores({"h": out}, 4) == forecast.host_scores({"h": out}, 4, "forecast_breach")


def test_report_carries_the_count_and_the_basis():
    history = forecast.History()
    history.add_batch(_batch({("h", "Avg Wait"): WAIT_3, ("h", "Req/S"): [5.0] * 400}))
    forecasts = _run(history, {("h", "Avg Wait"): 1.0, ("h", "Req/S"): 5.0})

    (host,) = forecast.report(forecasts, history.frame.index[-1], 4, 0.5)
    wait, req = host["metrics"]

    assert (wait["recent_over"], wait["basis"], wait["breach"]["4h"]) == (3, "recurrence", 0.79)
    assert (req["recent_over"], req["basis"], req["breach"]) == (None, None, None)
    # The host's call uses the served chance; the alerts' scores keep the forecast's own.
    assert host["will_breach"] and host["breaching_metrics"] == ["Avg Wait"] and host["breach_score"] == 0.79
    assert forecast.host_scores(forecasts, 4, "forecast_breach")["h"][0] <= 0.1
