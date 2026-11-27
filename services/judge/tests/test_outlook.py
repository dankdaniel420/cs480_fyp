"""The risk outlook rule (spec O1, O2, O3, O5), on held forecasts built here."""

import uuid
from datetime import datetime, timedelta, timezone

from app.domain.outlook import build_outlook
from app.schemas import ForecastRecord

ORIGIN = datetime(2026, 5, 30, 12, 30, tzinfo=timezone.utc)


def _steps(p50: list[float], p90: list[float] | None = None) -> list[dict]:
    """One 15-minute step per value, starting one step after the origin."""
    p90 = p90 or p50
    return [
        {"time": ORIGIN + timedelta(minutes=15 * (i + 1)), "p10": low - 5, "p50": low, "p90": high}
        for i, (low, high) in enumerate(zip(p50, p90))
    ]


def _metric(name: str, chance: float | None, p50: list[float], p90: list[float] | None = None, threshold: float | None = 80.0):
    breach = None if chance is None else {"1h": chance, "4h": chance, "12h": chance}
    return {"metric": name, "threshold": threshold, "breach": breach, "forecast": _steps(p50, p90)}


def _record(host: str, *metrics: dict, source_id: str = "batch-1", origin: datetime = ORIGIN) -> ForecastRecord:
    return ForecastRecord(
        id=uuid.uuid4(),
        host=host,
        source_id=source_id,
        origin=origin,
        horizon_h=4,
        flag_score=0.5,
        created_at=datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc),
        will_breach=True,
        breach_score=None,
        metrics=list(metrics),
    )


# The median reaches 80 at the 4th step (13:30).
RISING = [50.0, 60.0, 70.0, 85.0, 90.0]


def test_only_series_at_or_above_the_flag_level_are_listed():
    records = [
        _record("a", _metric("Avg_CPU", 0.9, RISING)),
        _record("b", _metric("Avg_CPU", 0.6, RISING)),
        _record("c", _metric("Avg_CPU", 0.4, RISING)),
    ]

    outlook = build_outlook(records, {}, 50)

    assert [row.host for row in outlook.rows] == ["a", "b"]
    a = outlook.rows[0]
    assert a.chance == 0.9 and a.threshold == 80.0 and a.peak == 90.0
    assert a.expected_at == ORIGIN + timedelta(hours=1) and a.expected_basis == "median"
    assert (outlook.as_of, outlook.horizon_h, outlook.flag_score, outlook.hosts) == (ORIGIN, 4, 0.5, 3)


def test_soonest_first_then_likeliest_then_those_with_no_time():
    soon = [85.0]
    later = [50.0, 50.0, 85.0]
    never = [50.0]
    records = [
        _record("never", _metric("Avg_CPU", 0.99, never)),
        _record("later", _metric("Avg_CPU", 0.95, later)),
        _record("soon-less", _metric("Avg_CPU", 0.6, soon)),
        _record("soon-more", _metric("Avg_CPU", 0.7, soon)),
    ]

    assert [row.host for row in build_outlook(records, {}, 50).rows] == ["soon-more", "soon-less", "later", "never"]
    assert [row.host for row in build_outlook(records, {}, 2).rows] == ["soon-more", "soon-less"]


def test_expected_time_falls_back_to_the_upper_band_then_to_none():
    upper = _metric("Avg_CPU", 0.7, [50.0, 60.0, 70.0], p90=[60.0, 82.0, 90.0])
    # Crosses only after the 4 h horizon (17th step): not inside it.
    beyond = _metric("LoadAvg", 0.7, [10.0] * 16 + [99.0], threshold=20.0)

    rows = {row.metric: row for row in build_outlook([_record("a", upper, beyond)], {}, 50).rows}

    assert rows["Avg_CPU"].expected_at == ORIGIN + timedelta(minutes=30) and rows["Avg_CPU"].expected_basis == "upper"
    assert rows["LoadAvg"].expected_at is None and rows["LoadAvg"].expected_basis is None
    assert rows["LoadAvg"].peak == 10.0


def test_counters_and_metrics_without_a_line_are_never_listed():
    record = _record(
        "a",
        _metric("pgSwapOutGB", 0.98, RISING),
        _metric("Req/S", None, RISING, threshold=None),
        _metric("Avg_CPU", 0.7, RISING),
    )

    assert [row.metric for row in build_outlook([record], {}, 50).rows] == ["Avg_CPU"]


def test_rows_carry_the_hosts_open_incident_and_the_simulated_flag():
    incident = uuid.uuid4()
    records = [
        _record("a", _metric("Avg_CPU", 0.9, RISING)),
        _record("b", _metric("Avg_CPU", 0.9, RISING), source_id="inject-20260530-b"),
    ]

    rows = {row.host: row for row in build_outlook(records, {"a": incident}, 50).rows}

    assert rows["a"].incident_id == incident and not rows["a"].simulated
    assert rows["b"].incident_id is None and rows["b"].simulated


def test_nothing_held_is_an_empty_outlook():
    outlook = build_outlook([], {}, 50)

    assert outlook.rows == [] and outlook.as_of is None and outlook.hosts == 0


def test_history_hours_come_from_the_newest_forecast_and_are_none_when_unreported():
    old = _record("a", _metric("Avg_CPU", 0.1, RISING), origin=ORIGIN - timedelta(hours=2)).model_copy(
        update={"history_h": 10.0}
    )
    new = _record("b", _metric("Avg_CPU", 0.1, RISING)).model_copy(update={"history_h": 36.5})

    assert build_outlook([old, new], {}, 50).history_h == 36.5
    assert build_outlook([_record("b", _metric("Avg_CPU", 0.1, RISING))], {}, 50).history_h is None
    assert build_outlook([], {}, 50).history_h is None


def test_as_of_is_the_newest_origin_held():
    older = ORIGIN - timedelta(hours=2)
    records = [_record("a", _metric("Avg_CPU", 0.1, RISING), origin=older), _record("b", _metric("Avg_CPU", 0.1, RISING))]

    assert build_outlook(records, {}, 50).as_of == ORIGIN


def test_rows_carry_the_count_and_the_basis_the_forecast_sent():
    counted = {**_metric("Avg Wait", 0.79, RISING), "recent_over": 3, "basis": "recurrence"}
    plain = _metric("Avg_CPU", 0.9, RISING)

    rows = {row.metric: row for row in build_outlook([_record("a", counted, plain)], {}, 50).rows}

    assert (rows["Avg Wait"].recent_over, rows["Avg Wait"].basis) == (3, "recurrence")
    assert (rows["Avg_CPU"].recent_over, rows["Avg_CPU"].basis) == (None, None)
