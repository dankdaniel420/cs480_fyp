"""Management analytics over incidents: fixture F's five incidents, windows, splits."""

import time
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from app.domain.analytics import (
    IncidentFact,
    flagged_by,
    incident_rows,
    prediction_report,
    response_report,
    response_totals,
    site_of,
)
from app.schemas import Episode

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
FROM, TO = date(2026, 11, 6), date(2026, 11, 13)


def fact(host="a.ldn.x", at=NOW, ack=None, label=None, resolution=None, resolved_after=None, status=None, **change):
    return IncidentFact(
        **{
            "id": uuid.uuid4(),
            "host": host,
            "status": status or ("resolved" if resolution else "open"),
            "opened_at": at - timedelta(minutes=1),
            "confirmed_at": at,
            "acknowledged_at": at + timedelta(minutes=ack) if ack is not None else None,
            "owner": "Olive Ops" if ack is not None else None,
            "resolved_at": at + timedelta(minutes=resolved_after) if resolved_after is not None else None,
            "resolution": resolution,
            "sources": ["detection"],
            "label": label,
            **change,
        }
    )


def fixture_f():
    """Three acknowledged after 4, 6 and 20 min; one quiet with no owner; one open with no owner."""
    return [
        fact(ack=4, label="real_incident", resolution="manual", resolved_after=30),
        fact(ack=6, label="false_alarm", resolution="manual", resolved_after=50),
        fact(ack=20, label="real_incident"),
        fact(resolution="quiet", resolved_after=30),
        fact(),
    ]


def test_fixture_f_totals():
    totals = response_totals(fixture_f())

    assert (totals.confirmed, totals.acknowledged, totals.median_ack_minutes) == (5, 3, 6)
    assert (totals.closed_unowned, totals.open_unowned) == (1, 1)
    assert (totals.resolved_manual, totals.resolved_quiet, totals.median_resolve_minutes) == (2, 1, 40)
    assert (totals.labelled, totals.labelled_real, totals.labelled_false) == (3, 2, 1)
    assert totals.labelled_share == pytest.approx(0.6)
    assert totals.false_alarm_share == pytest.approx(1 / 3)


def test_nothing_in_the_period_is_null_not_zero_percent():
    totals = response_totals([])

    assert totals.confirmed == 0
    assert (totals.labelled_share, totals.false_alarm_share) == (None, None)
    assert (totals.median_ack_minutes, totals.median_resolve_minutes) == (None, None)


def test_acknowledged_before_confirmed_is_zero_minutes():
    assert response_totals([fact(ack=-10)]).median_ack_minutes == 0


def test_an_unconfirmed_incident_is_counted_apart():
    totals = response_totals([fact(), fact(confirmed_at=None)])

    assert (totals.confirmed, totals.unconfirmed) == (1, 1)


def test_a_person_resolving_without_acknowledging_is_not_unowned():
    totals = response_totals([fact(resolution="manual", resolved_after=10)])

    assert (totals.acknowledged, totals.closed_unowned, totals.resolved_manual) == (0, 0, 1)
    assert totals.median_resolve_minutes == 10


def test_an_incident_with_two_sources_is_in_both_source_rows():
    report = response_report([fact(sources=["detection", "forecasting"], label="false_alarm")], FROM, TO, 1, None, None)

    rows = {r.key: (r.confirmed, r.labelled, r.labelled_false) for r in report.by_source}
    assert rows == {"detection": (1, 1, 1), "prediction": (0, 0, 0), "forecasting": (1, 1, 1)}


def test_site_comes_from_the_second_label_of_the_host():
    assert [site_of("4595.ldn.domain.net"), site_of("srv-ldn-014"), site_of("a..x")] == ["ldn", "unknown", "unknown"]


def test_splits_by_site_and_host_and_the_site_filter():
    facts = [fact("a.ldn.x"), fact("a.ldn.x"), fact("b.zur.x"), fact("nodots")]

    report = response_report(facts, FROM, TO, 1, None, None)
    assert [(g.key, g.confirmed) for g in report.by_site] == [("ldn", 2), ("unknown", 1), ("zur", 1)]
    assert report.by_host[0].key == "a.ldn.x"

    ldn = response_report(facts, FROM, TO, 1, "ldn", None)
    assert ldn.totals.confirmed == 2 and [g.key for g in ldn.by_site] == ["ldn"]
    assert response_report(facts, FROM, TO, 1, "ldn", "b.zur.x").totals.confirmed == 0


def test_test_hosts_are_left_out_of_every_figure_and_the_register():
    facts = [fact("a.ldn.x"), fact("run-1.tst.domain.net"), fact("run-2.tst.domain.net")]

    report = response_report(facts, FROM, TO, 1, None, None)
    assert report.totals.confirmed == 1 and [g.key for g in report.by_site] == ["ldn"]
    assert response_report(facts, FROM, TO, 1, "tst", None).totals.confirmed == 0
    assert [row.host for row in incident_rows(facts, FROM, TO, None, None, 50)] == ["a.ldn.x"]


def test_previous_period_is_the_same_length_just_before():
    facts = [
        fact(at=NOW),
        fact(at=NOW - timedelta(days=7)),
        fact(at=NOW - timedelta(days=13)),
        fact(at=NOW - timedelta(days=14)),
    ]

    report = response_report(facts, FROM, TO, 1, None, None)

    assert (report.totals.confirmed, report.previous.confirmed) == (1, 2)


def test_period_is_half_open_in_utc():
    edge = datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc)

    assert response_report([fact(at=edge)], FROM, TO, 1, None, None).totals.confirmed == 0
    assert response_report([fact(at=edge - timedelta(seconds=1))], FROM, TO, 1, None, None).totals.confirmed == 1


def test_weeks_run_oldest_first_and_the_newest_ends_at_to():
    report = response_report([fact(at=NOW)], FROM, TO, 8, None, None)

    assert len(report.weeks) == 8
    assert report.weeks[-1].to_date == TO and report.weeks[-1].from_date == TO - timedelta(days=7)
    assert report.weeks[0].from_date == TO - timedelta(days=56)
    assert [w.confirmed for w in report.weeks] == [0] * 7 + [1]
    assert report.weeks[0].false_alarm_share is None


@pytest.mark.parametrize("args", [(TO, FROM, 8), (FROM, TO, 0), (FROM, TO, 27), (date(2025, 1, 1), TO, 8)])
def test_bad_ranges_are_refused(args):
    with pytest.raises(ValueError):
        response_report([], *args, None, None)


def test_the_register_lists_confirmed_incidents_newest_first_and_matches_the_total():
    older, newer = fact(at=NOW - timedelta(hours=2), ack=3), fact(at=NOW, label="false_alarm")
    facts = [older, newer, fact(confirmed_at=None)]

    rows = incident_rows(facts, FROM, TO, None, None, 50)

    assert [r.id for r in rows] == [newer.id, older.id]
    assert len(rows) == response_report(facts, FROM, TO, 1, None, None).totals.confirmed
    assert (rows[1].owner, rows[1].ack_minutes, rows[0].label, rows[0].site) == ("Olive Ops", 3, "false_alarm", "ldn")
    assert len(incident_rows(facts, FROM, TO, None, None, 1)) == 1


def test_a_quiet_close_has_no_resolve_minutes_in_the_register():
    rows = incident_rows([fact(resolution="quiet", resolved_after=30)], FROM, TO, None, None, 5)

    assert (rows[0].resolution, rows[0].resolve_minutes) == ("quiet", None)


def test_a_thousand_incidents_aggregate_quickly():
    facts = [fact(f"{i % 24}.ldn.x", at=NOW - timedelta(minutes=i), ack=i % 30, label="false_alarm") for i in range(1000)]

    started = time.perf_counter()
    response_report(facts, FROM, TO, 8, None, None)

    assert time.perf_counter() - started < 1


# --- prediction, data time ----------------------------------------------------------------------------------

DATA_DAY = datetime(2026, 5, 30, tzinfo=timezone.utc)
D_FROM, D_TO = date(2026, 5, 24), date(2026, 5, 31)


def episode(outcome, at=DATA_DAY + timedelta(hours=16), lead=None, chance=0.6, host="a.ldn.x", metric="Avg_CPU", peak=None):
    """`at` is the breach, or the warning when there was none; a predicted one was warned `lead` minutes earlier."""
    warned = at - timedelta(minutes=lead) if lead else (at if outcome in ("pending", "no_breach") else None)
    return Episode(
        id=uuid.uuid4(),
        host=host,
        metric=metric,
        outcome=outcome,
        horizon_h=4,
        predicted_at=warned,
        predicted_chance=chance if warned else None,
        peak_chance=peak or chance,
        last_flagged_at=warned,
        breach_at=at if outcome in ("predicted", "not_predicted") else None,
        lead_minutes=lead,
        created_at=NOW,
        updated_at=NOW,
    )


def fixture_f_episodes():
    """Seven episodes: warned of 3 breaches at 210, 60 and 30 min, 1 missed, 2 warnings with no breach, 1 open."""
    return [
        episode("predicted", lead=210, chance=0.75),
        episode("predicted", lead=60, chance=0.95),
        episode("predicted", lead=30, chance=0.60),
        episode("not_predicted"),
        episode("no_breach", chance=0.55),
        episode("no_breach", chance=0.80),
        episode("pending", chance=0.70),
    ]


def test_fixture_f_prediction_totals_and_lead_histogram():
    report = prediction_report(fixture_f_episodes(), D_FROM, D_TO, 1, None, None, None)
    t = report.totals

    assert (t.breaches, t.predicted, t.not_predicted, t.no_breach, t.pending) == (4, 3, 1, 2, 1)
    assert (t.predicted_share, t.median_lead_minutes, t.lead_60_plus, t.lead_minutes_total) == (0.75, 60, 2, 300)
    assert t.no_breach_share == pytest.approx(0.4)
    assert [(b.bin, b.count) for b in report.lead_histogram] == [("<1h", 1), ("1-2h", 1), ("2-3h", 0), ("3-4h", 1), ("4h+", 0)]


def test_when_we_said_groups_by_the_first_chance_and_leaves_out_open_warnings():
    report = prediction_report(fixture_f_episodes(), D_FROM, D_TO, 1, None, None, None)

    assert [(c.bin, c.warnings, c.breached) for c in report.calibration] == [("50-69", 2, 1), ("70-89", 2, 1), ("90-100", 1, 1)]


def test_the_chance_at_first_warning_is_used_not_the_peak():
    report = prediction_report([episode("predicted", lead=60, chance=0.55, peak=0.99)], D_FROM, D_TO, 1, None, None, None)

    assert [(c.bin, c.warnings) for c in report.calibration] == [("50-69", 1), ("70-89", 0), ("90-100", 0)]


def test_a_metric_with_breaches_and_no_warning_has_a_zero_share_and_no_median():
    report = prediction_report(
        [episode("not_predicted", metric="LoadAvg"), episode("not_predicted", metric="LoadAvg")],
        D_FROM,
        D_TO,
        1,
        None,
        None,
        None,
    )

    (row,) = report.by_metric
    assert (row.key, row.breaches, row.predicted, row.predicted_share, row.median_lead_minutes) == ("LoadAvg", 2, 0, 0.0, None)


def test_no_episodes_is_null_not_zero_percent():
    report = prediction_report([], D_FROM, D_TO, 1, None, None, None)

    assert report.totals.breaches == 0
    assert (report.totals.predicted_share, report.totals.median_lead_minutes, report.totals.no_breach_share) == (
        None,
        None,
        None,
    )
    assert report.by_metric == [] and all(b.count == 0 for b in report.lead_histogram)


def test_an_episode_is_placed_by_its_breach_or_by_its_warning_when_none_followed():
    late = DATA_DAY + timedelta(hours=23, minutes=45)  # 23:45 on the period's last day, warned 20:15 the same day
    edge = [episode("predicted", at=late, lead=210), episode("no_breach", at=late)]

    this = prediction_report(edge, D_FROM, D_TO, 1, None, None, None).totals
    after = prediction_report(edge, D_FROM + timedelta(days=7), D_TO + timedelta(days=7), 1, None, None, None).totals
    assert (this.breaches, this.no_breach, after.breaches, after.no_breach) == (1, 1, 0, 0)
    # A breach on the next UTC day, warned of the evening before, is counted once, on the day of the breach.
    over = episode("predicted", at=datetime(2026, 5, 31, 0, 30, tzinfo=timezone.utc), lead=180)
    assert prediction_report([over], D_FROM, D_TO, 1, None, None, None).totals.breaches == 0
    assert (
        prediction_report([over], D_FROM + timedelta(days=7), D_TO + timedelta(days=7), 1, None, None, None).totals.breaches
        == 1
    )


def test_prediction_previous_period_and_weeks():
    eps = [
        episode("predicted", lead=60),
        episode("predicted", lead=60, at=DATA_DAY - timedelta(days=7)),
        episode("not_predicted", at=DATA_DAY - timedelta(days=15)),
    ]

    report = prediction_report(eps, D_FROM, D_TO, 8, None, None, None)

    assert (report.totals.breaches, report.previous.breaches) == (1, 1)
    assert len(report.weeks) == 8 and report.weeks[-1].to_date == D_TO
    assert [w.breaches for w in report.weeks] == [0] * 5 + [1, 1, 1]
    assert report.weeks[0].predicted_share is None


def test_prediction_splits_and_filters():
    eps = [
        episode("not_predicted", host="a.ldn.x"),
        episode("not_predicted", host="a.ldn.x"),
        episode("predicted", lead=60, host="b.zur.x", metric="LoadAvg"),
    ]

    report = prediction_report(eps, D_FROM, D_TO, 1, None, None, None)
    assert [(g.key, g.breaches) for g in report.by_site] == [("ldn", 2), ("zur", 1)]
    assert [g.key for g in report.by_metric] == ["Avg_CPU", "LoadAvg"] and report.by_host[0].key == "a.ldn.x"
    assert prediction_report(eps, D_FROM, D_TO, 1, "ldn", None, None).totals.breaches == 2
    assert prediction_report(eps, D_FROM, D_TO, 1, None, None, "LoadAvg").totals.predicted == 1
    assert prediction_report(eps, D_FROM, D_TO, 1, "ldn", "b.zur.x", None).totals.breaches == 0


@pytest.mark.parametrize("args", [(D_TO, D_FROM, 8), (D_FROM, D_TO, 27)])
def test_prediction_refuses_bad_ranges(args):
    with pytest.raises(ValueError):
        prediction_report([], *args, None, None, None)


def test_fifteen_hundred_episodes_aggregate_quickly():
    eps = [episode("predicted", at=DATA_DAY - timedelta(minutes=i), lead=60, host=f"h{i % 24}.ldn.x") for i in range(1500)]
    started = time.perf_counter()
    prediction_report(eps, D_FROM, D_TO, 8, None, None, None)
    assert time.perf_counter() - started < 1


def test_a_fixed_line_monitor_would_have_alerted_once_per_host_and_day():
    next_day = DATA_DAY + timedelta(days=1)
    eps = [
        episode("not_predicted", host="a.ldn.x"),
        episode("predicted", lead=60, host="a.ldn.x"),  # the same host and day: one
        episode("not_predicted", host="b.ldn.x"),
        episode("not_predicted", host="a.ldn.x", at=next_day + timedelta(hours=2)),
        episode("no_breach", host="c.ldn.x"),  # a warning with no breach: nothing to alert on
    ]

    report = prediction_report(eps, D_FROM, D_TO + timedelta(days=1), 1, None, None, None, alert_host_days=2)

    assert report.baseline.breach_host_days == 3 and report.baseline.alert_host_days == 2
    assert prediction_report(eps, D_FROM, D_TO, 1, None, None, None).baseline.alert_host_days is None


def test_by_source_keeps_a_followed_breach_apart_from_a_label_and_never_infers_a_false_alarm():
    real, false, followed, plain = fact(label="real_incident"), fact(label="false_alarm"), fact(), fact()
    suggested = fact(label="real_incident", basis="suggested")

    report = response_report(
        [real, false, followed, plain, suggested], FROM, TO, 1, None, None, frozenset({followed.id, real.id})
    )

    row = {r.key: r for r in report.by_source}["detection"]
    assert (row.confirmed, row.labelled, row.labelled_real, row.labelled_false) == (5, 3, 2, 1)
    # Only an unlabelled alert counts as "breach followed": the labelled one with evidence stays a label.
    assert (row.breach_followed, row.suggested) == (1, 1)
    assert [(w.by_source[0].confirmed, w.by_source[0].breach_followed) for w in report.weeks] == [(5, 1)]


def test_flagged_by_counts_a_verdict_within_an_hour_of_the_breach_once_per_breach():
    at = DATA_DAY + timedelta(hours=16)
    breaches = [episode("predicted", at, lead=60), episode("not_predicted", at, host="b.zur.x"), episode("no_breach")]
    flags = [
        ("a.ldn.x", "detection", at + timedelta(hours=1)),  # on the line: counts
        ("a.ldn.x", "detection", at - timedelta(minutes=5)),  # the same breach again
        ("a.ldn.x", "prediction", at - timedelta(minutes=61)),  # too early
        ("b.zur.x", "prediction", at + timedelta(minutes=61)),  # too late
        ("b.zur.x", "forecasting", at),  # not a flagging model
    ]

    assert {f.key: f.breaches_flagged for f in flagged_by(breaches, flags)} == {"detection": 1, "prediction": 0}
    assert flagged_by(breaches, None) is None


def test_a_prediction_flag_in_the_four_hours_before_a_breach_counts_it_as_warned_of():
    at = DATA_DAY + timedelta(hours=16)
    breaches = [
        episode("not_predicted", at),  # forecasting missed it; prediction flagged 105 min before
        episode("predicted", at, lead=30, host="b.zur.x"),  # forecasting 30 min ahead; prediction earlier still
        episode("not_predicted", at, host="c.zur.x"),  # prediction flagged too early and after: still missed
    ]
    flags = [
        ("a.ldn.x", "prediction", at - timedelta(minutes=105)),
        ("b.zur.x", "prediction", at - timedelta(minutes=90)),
        ("c.zur.x", "prediction", at - timedelta(hours=4, minutes=15)),
        ("c.zur.x", "prediction", at + timedelta(minutes=15)),
        ("c.zur.x", "detection", at - timedelta(minutes=30)),  # detection does not warn
    ]

    report = prediction_report(breaches, D_FROM, D_TO, 1, None, None, None, flags=flags)

    assert (report.totals.breaches, report.totals.predicted, report.totals.not_predicted) == (3, 2, 1)
    assert report.totals.median_lead_minutes == round((105 + 90) / 2)  # the earliest warning per breach
    assert report.totals.forecast_warned == 1  # forecasting's own count, for its no-breach share
    assert {w.key: (w.breaches_warned, w.median_lead_minutes) for w in report.warned_by} == {
        "forecasting": (1, 30),
        "prediction": (2, round((105 + 90) / 2)),
    }


def test_without_flags_the_count_is_forecastings_alone():
    at = DATA_DAY + timedelta(hours=16)
    report = prediction_report([episode("predicted", at, lead=60), episode("not_predicted", at, host="b.zur.x")], D_FROM, D_TO, 1, None, None, None)

    assert report.totals.predicted == 1
    assert {w.key: w.breaches_warned for w in report.warned_by} == {"forecasting": 1, "prediction": 0}
