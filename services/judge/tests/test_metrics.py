"""SCRUM-196: the pure daily alert-metrics aggregation."""

from datetime import date, datetime, timezone

import pytest
from app.domain.metrics import AlertRecord, daily_alert_metrics


def _dt(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 1, day, hour, tzinfo=timezone.utc)


def test_daily_buckets_are_zero_filled_and_ordered():
    days = daily_alert_metrics([AlertRecord("a", _dt(2), None)], None, date(2026, 1, 1), date(2026, 1, 4))
    assert [d.date for d in days] == [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)]
    assert days[1].alerts == 1
    assert days[0].alerts == 0 and days[2].alerts == 0


def test_half_open_interval_excludes_to_date():
    days = daily_alert_metrics([AlertRecord("a", _dt(4), None)], None, date(2026, 1, 1), date(2026, 1, 4))
    assert all(d.alerts == 0 for d in days)


def test_false_alarm_rate_uses_labelled_denominator():
    records = [
        AlertRecord("a", _dt(1), "real_incident"),
        AlertRecord("a", _dt(1), "false_alarm"),
        AlertRecord("a", _dt(1), None),  # unlabelled alert
        AlertRecord("a", _dt(1), "real_incident"),
    ]
    day = daily_alert_metrics(records, None, date(2026, 1, 1), date(2026, 1, 2))[0]
    assert day.alerts == 4
    assert day.labelled_real == 2
    assert day.labelled_false == 1
    assert day.labelled_coverage == 3
    assert day.false_alarm_rate == 1 / 3


def test_unlabelled_day_reports_null_rate_not_zero_noise():
    day = daily_alert_metrics([AlertRecord("a", _dt(1), None)], None, date(2026, 1, 1), date(2026, 1, 2))[0]
    assert day.alerts == 1
    assert day.false_alarm_rate is None


def test_host_filter():
    records = [AlertRecord("a", _dt(1), "false_alarm"), AlertRecord("b", _dt(1), "false_alarm")]
    day = daily_alert_metrics(records, "a", date(2026, 1, 1), date(2026, 1, 2))[0]
    assert day.alerts == 1


def test_invalid_ranges_raise():
    with pytest.raises(ValueError):
        daily_alert_metrics([], None, date(2026, 1, 2), date(2026, 1, 1))
    with pytest.raises(ValueError):
        daily_alert_metrics([], None, date(2026, 1, 1), date(2027, 1, 3))
