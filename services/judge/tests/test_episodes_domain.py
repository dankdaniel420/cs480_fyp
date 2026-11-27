"""Breach episodes (spec T1-T3, T7): the tracking rule, the incident link and the lead-time figures."""

import uuid
from datetime import datetime, timedelta, timezone

from app.domain.episodes import Observation, about_incident, lead_time_summary, observations, track
from app.schemas import Episode, ForecastRecord, Incident, MetricForecast
from app.schemas.forecast import ForecastStep

DAY = datetime(2026, 5, 30, tzinfo=timezone.utc)
NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def at(hour: int, minute: int = 0) -> datetime:
    return DAY + timedelta(hours=hour, minutes=minute)


class Series:
    """One (host, metric) fed batch after batch, as the repository would."""

    def __init__(self) -> None:
        self.episodes: dict[uuid.UUID, Episode] = {}

    def batch(self, origin: datetime, chance: float | None = 0.1, since: datetime | None = None) -> None:
        obs = Observation("a", "Avg_CPU", origin, chance, 80.0, since)
        for e in track(list(self.episodes.values()), obs, source_id=f"b-{origin:%H%M}", horizon_h=4, flag_score=0.5, now=NOW):
            self.episodes[e.id] = e

    def run(self, start: datetime, end: datetime, chance: float) -> None:
        """A batch every 15 minutes, start to end inclusive."""
        while start <= end:
            self.batch(start, chance)
            start += timedelta(minutes=15)

    def summary(self) -> list[tuple]:
        return sorted(((e.outcome, e.predicted_at, e.breach_at, e.lead_minutes) for e in self.episodes.values()), key=repr)

    @property
    def only(self) -> Episode:
        (episode,) = self.episodes.values()
        return episode


def test_a_warning_then_a_breach_is_predicted_with_the_lead_time():
    s = Series()
    s.batch(at(12, 30), 0.74)
    s.run(at(12, 45), at(15, 45), 0.9)
    assert s.only.outcome == "pending" and s.only.predicted_at == at(12, 30) and s.only.peak_chance == 0.9
    s.batch(at(16, 15), 0.95, since=at(16, 0))
    assert (s.only.outcome, s.only.breach_at, s.only.lead_minutes) == ("predicted", at(16), 210)
    assert s.only.predicted_chance == 0.74 and s.only.source_id == "b-1230"


def test_a_breach_with_no_warning_is_not_predicted_and_has_no_lead_time():
    s = Series()
    s.batch(at(16, 15), 0.95, since=at(16, 0))
    assert (s.only.outcome, s.only.predicted_at, s.only.lead_minutes) == ("not_predicted", None, None)


def test_a_warning_in_the_breachs_own_first_bucket_is_not_a_warning_of_it():
    s = Series()
    s.batch(at(16, 0), 0.9)
    s.batch(at(16, 15), 0.95, since=at(16, 0))
    assert (s.only.outcome, s.only.lead_minutes) == ("not_predicted", None)


def test_the_rest_of_a_breach_changes_nothing_and_a_new_warning_opens_a_new_episode():
    s = Series()
    s.batch(at(12, 30), 0.8)
    s.batch(at(16, 15), 0.95, since=at(16, 0))
    before = s.summary()
    s.batch(at(16, 30), 0.95, since=at(16, 0))
    s.batch(at(16, 45), 0.2)  # the breach is over and nothing is warned
    assert s.summary() == before
    s.batch(at(20, 0), 0.7)
    assert sorted(e.outcome for e in s.episodes.values()) == ["pending", "predicted"]


def test_a_warning_whose_horizon_passes_with_no_breach_is_a_false_alarm():
    s = Series()
    s.run(at(12, 30), at(13, 0), 0.8)
    s.run(at(13, 15), at(17, 0), 0.1)  # four hours after the last flag: still open
    assert s.only.outcome == "pending"
    s.batch(at(17, 15), 0.1)
    assert (s.only.outcome, s.only.breach_at, s.only.lead_minutes) == ("no_breach", None, None)


def test_a_warning_still_flagged_after_four_hours_stays_pending():
    s = Series()
    s.run(at(12, 30), at(16, 45), 0.6)
    assert s.only.outcome == "pending" and s.only.last_flagged_at == at(16, 45)


def test_the_same_batches_twice_leave_the_same_episodes():
    s = Series()

    def feed():
        s.batch(at(12, 30), 0.8)
        s.run(at(12, 45), at(15, 45), 0.9)
        s.batch(at(16, 15), 0.95, since=at(16, 0))
        s.batch(at(16, 30), 0.95, since=at(16, 0))
        s.batch(at(18, 0), 0.8)
        s.run(at(18, 15), at(19, 0), 0.8)
        s.run(at(19, 15), at(23, 15), 0.1)

    feed()
    once = s.summary()
    assert [o for o, *_ in once] == ["no_breach", "predicted"]
    feed()
    assert s.summary() == once


def _record(source_id: str = "b-1", *metrics: dict) -> ForecastRecord:
    return ForecastRecord(
        id=uuid.uuid4(),
        host="a",
        source_id=source_id,
        origin=at(12, 30),
        horizon_h=4,
        flag_score=0.5,
        created_at=NOW,
        will_breach=True,
        metrics=[{"forecast": [], **m} for m in metrics],
    )


def test_only_series_with_a_line_that_are_not_counters_or_injected_are_followed():
    cpu = {"metric": "Avg_CPU", "threshold": 80.0, "breach": {"1h": 0.1, "4h": 0.7, "12h": 0.9}, "breached_since": at(12)}
    swap = {"metric": "pgSwapOutGB", "threshold": 1.0, "breach": {"1h": 0.9, "4h": 0.9, "12h": 0.9}}
    no_line = {"metric": "Req/S", "threshold": None, "breach": None}
    (obs,) = observations(_record("b-1", cpu, swap, no_line))
    assert (obs.metric, obs.chance, obs.breached_since, obs.origin) == ("Avg_CPU", 0.7, at(12), at(12, 30))
    assert observations(_record("20260530T000000Z/inject-hot.csv", cpu)) == []


def _episode(outcome: str, metric: str = "Avg_CPU", lead: int | None = None, **times: datetime | None) -> Episode:
    return Episode(
        id=uuid.uuid4(),
        host="a",
        metric=metric,
        outcome=outcome,
        horizon_h=4,
        lead_minutes=lead,
        created_at=NOW,
        updated_at=NOW,
        **times,
    )


def _incident(first: datetime | None, last: datetime | None, simulated: bool = False) -> Incident:
    return Incident(
        id=uuid.uuid4(),
        host="a",
        status="open",
        severity="confirmed",
        opened_at=NOW,
        last_flag_at=NOW,
        flag_count=2,
        peak_score=0.9,
        notified_score=0.9,
        sources=["forecasting"],
        lead_verdict_id=uuid.uuid4(),
        simulated=simulated,
        first_observed_at=first,
        last_observed_at=last,
    )


def test_an_episode_belongs_to_the_incident_whose_flags_meet_its_span_within_an_hour():
    predicted = _episode("predicted", predicted_at=at(12, 30), breach_at=at(16), lead=210)
    assert about_incident(predicted, _incident(at(12, 30), at(16, 15)))
    assert about_incident(predicted, _incident(at(17, 0), at(17, 0)))  # an hour after the breach
    assert not about_incident(predicted, _incident(at(9, 0), at(9, 0)))
    assert not about_incident(predicted, _incident(at(12, 30), at(16, 15), simulated=True))
    assert not about_incident(predicted, _incident(None, None))
    # No breach: the span runs to the end of the warning's horizon.
    waiting = _episode("pending", predicted_at=at(12, 30), last_flagged_at=at(13, 0))
    assert about_incident(waiting, _incident(at(17, 0), at(17, 0)))
    assert not about_incident(waiting, _incident(at(19, 0), at(19, 0)))
    # Breach with no warning: the span is the breach bucket.
    surprise = _episode("not_predicted", breach_at=at(16))
    assert about_incident(surprise, _incident(at(16, 15), at(16, 15)))


def test_the_lead_time_summary_counts_breaches_and_takes_the_median_of_the_predicted():
    summary = lead_time_summary(
        [
            _episode("predicted", lead=210, predicted_at=at(12), breach_at=at(15, 30)),
            _episode("predicted", lead=60, predicted_at=at(12), breach_at=at(13)),
            _episode("not_predicted", metric="Avg Wait", breach_at=at(14)),
            _episode("no_breach", predicted_at=at(8), last_flagged_at=at(8)),
            _episode("pending", predicted_at=at(20), last_flagged_at=at(20)),
        ]
    )
    assert (summary.breaches, summary.predicted, summary.not_predicted) == (3, 2, 1)
    assert (summary.predicted_share, summary.median_lead_minutes, summary.no_breach, summary.pending) == (0.667, 135, 1, 1)
    wait, cpu = summary.by_metric  # sorted by name
    assert (cpu.metric, cpu.breaches, cpu.predicted, cpu.median_lead_minutes, cpu.no_breach) == ("Avg_CPU", 2, 2, 135, 1)
    assert (wait.metric, wait.breaches, wait.predicted, wait.median_lead_minutes) == ("Avg Wait", 1, 0, None)


def test_no_breaches_gives_no_share_and_no_median():
    empty = lead_time_summary([])
    assert (empty.breaches, empty.predicted_share, empty.median_lead_minutes, empty.by_metric) == (0, None, None, [])
    only_alarm = lead_time_summary([_episode("no_breach", predicted_at=at(8), last_flagged_at=at(8))])
    assert (only_alarm.breaches, only_alarm.predicted_share, only_alarm.no_breach) == (0, None, 1)


def test_the_warning_keeps_the_forecast_of_the_batch_that_opened_it_and_no_later_one_replaces_it():
    def forecast(p50: float) -> MetricForecast:
        step = ForecastStep(time=at(13), p10=p50 - 5, p50=p50, p90=p50 + 5)
        return MetricForecast(metric="Avg_CPU", threshold=80.0, breach={"4h": 0.74}, forecast=[step])

    episodes: list[Episode] = []
    for origin, chance, p50 in ((at(12, 30), 0.74, 70.0), (at(12, 45), 0.9, 85.0)):
        obs = Observation("a", "Avg_CPU", origin, chance, 80.0, None, forecast(p50))
        for e in track(episodes, obs, source_id="b", horizon_h=4, flag_score=0.5, now=NOW):
            episodes = [x for x in episodes if x.id != e.id] + [e]

    (episode,) = episodes
    assert episode.peak_chance == 0.9
    assert episode.warning_forecast.forecast[0].p50 == 70.0


def test_a_breach_nobody_warned_of_has_no_forecast_to_keep():
    obs = Observation("a", "Avg_CPU", at(16, 15), 0.95, 80.0, at(16), MetricForecast(metric="Avg_CPU", forecast=[]))
    (episode,) = track([], obs, source_id="b", horizon_h=4, flag_score=0.5, now=NOW)

    assert episode.outcome == "not_predicted" and episode.warning_forecast is None
