"""Labels and breach evidence: pure functions, no storage."""

import uuid
from datetime import date, datetime, timedelta, timezone

from app.domain.analytics import IncidentFact
from app.domain.labels import (
    bin_of,
    breach_evidence,
    impact,
    impact_window,
    queue_rows,
    score_histogram,
    summary,
    truth_class,
    waiting,
)
from app.domain.suggestions import LabelledVerdict
from app.schemas import Episode, Policy, PolicyDocument

T0 = datetime(2026, 5, 30, 12, tzinfo=timezone.utc)
NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def episode(
    outcome: str = "not_predicted", breach: float | None = 4, warned: float | None = None, host: str = "a.ldn.x"
) -> Episode:
    return Episode(
        id=uuid.uuid4(),
        host=host,
        metric="Avg_CPU",
        outcome=outcome,
        horizon_h=4,
        predicted_at=at(warned) if warned is not None else None,
        last_flagged_at=at(warned) if warned is not None else None,
        breach_at=at(breach) if breach is not None else None,
        created_at=NOW,
        updated_at=NOW,
    )


def fact(host: str = "a.ldn.x", **change) -> IncidentFact:
    base = dict(
        id=uuid.uuid4(),
        host=host,
        status="resolved",
        opened_at=at(0),
        confirmed_at=at(0),
        acknowledged_at=None,
        owner=None,
        resolved_at=at(1),
        resolution="manual",
        sources=["detection"],
        label=None,
        observed_at=at(3),
        last_observed_at=at(3.5),
        lead_verdict_id=uuid.uuid4(),
        peak_score=0.9,
    )
    return IncidentFact(**{**base, **change})


def labelled(host: str, label: str, basis: str = "operator", hours: float = 0) -> LabelledVerdict:
    return LabelledVerdict(uuid.uuid4(), host, 0.9, label, 1, at(hours), basis)


def test_a_breach_that_meets_the_flags_is_evidence():
    found = breach_evidence(at(3), at(3.5), [episode(breach=4)])

    assert found is not None and found.metric == "Avg_CPU" and found.breach_at == at(4)


def test_the_earliest_breach_is_the_evidence():
    early, late = episode(breach=3.2), episode(breach=4)

    assert breach_evidence(at(3), at(3.5), [late, early]).episode_id == early.id


def test_a_breach_more_than_an_hour_away_is_not_evidence():
    assert breach_evidence(at(3), at(3.5), [episode(breach=4.6)]) is None
    assert breach_evidence(at(3), at(3.5), [episode(breach=1.9)]) is None


def test_a_warning_that_expired_or_is_pending_is_not_evidence():
    assert breach_evidence(at(3), at(3.5), [episode("no_breach", breach=None, warned=3)]) is None
    assert breach_evidence(at(3), at(3.5), [episode("pending", breach=None, warned=3)]) is None


def test_no_data_time_on_the_incident_is_no_evidence():
    assert breach_evidence(None, None, [episode()]) is None


def test_truth_class_takes_a_label_first_and_never_invents_a_false_alarm():
    evidence = breach_evidence(at(3), at(3.5), [episode()])

    assert truth_class("real_incident", None) == "real"
    assert truth_class("false_alarm", evidence) == "false_alarm"
    assert truth_class("real_incident", evidence) == "real"
    assert truth_class(None, evidence) == "breach_followed"
    assert truth_class(None, None) == "unknown"


def test_the_queue_is_confirmed_resolved_unlabelled_real_ones_newest_first():
    older, newer = fact(confirmed_at=at(0)), fact("b.ldn.x", confirmed_at=at(5))
    skipped = [
        fact("c.ldn.x", label="real_incident"),
        fact("d.ldn.x", confirmed_at=None),
        fact("e.ldn.x", status="open", resolved_at=None),
        fact("f.tst.x"),
    ]

    assert [f.id for f in waiting([older, *skipped, newer])] == [newer.id, older.id]


def test_queue_rows_carry_evidence_per_host_and_count_past_the_limit():
    with_breach, without = fact("a.ldn.x", confirmed_at=at(9)), fact("b.ldn.x", confirmed_at=at(8))
    episodes = [episode(host="a.ldn.x"), episode(host="b.ldn.x", breach=20)]

    count, rows = queue_rows([with_breach, without], episodes, limit=1)

    assert count == 2 and len(rows) == 1
    assert rows[0].incident_id == with_breach.id and rows[0].evidence.metric == "Avg_CPU"
    _, both = queue_rows([with_breach, without], episodes, limit=5)
    assert both[1].evidence is None


def test_the_summary_counts_labels_only_and_marks_suggestions():
    labels = [
        labelled("a.ldn.x", "real_incident", "suggested"),
        labelled("a.ldn.x", "false_alarm"),
        labelled("b.ldn.x", "real_incident"),
        labelled("c.tst.x", "false_alarm"),
    ]

    body = summary(labels, 3, since=None, host="a.ldn.x", needed=10)

    assert (body.labelled, body.real, body.false_alarm, body.suggested, body.waiting) == (3, 2, 1, 1, 3)
    assert (body.host.host, body.host.labels, body.host.needed) == ("a.ldn.x", 2, 10)
    assert summary(labels, 0, since=None, host=None, needed=10).host is None


def test_since_keeps_only_labels_made_after_it_but_a_host_keeps_all_of_its_own():
    labels = [labelled("a.ldn.x", "real_incident", hours=1), labelled("a.ldn.x", "false_alarm", hours=5)]

    body = summary(labels, 0, since=at(2), host="a.ldn.x", needed=10)

    assert (body.labelled, body.false_alarm) == (1, 1)
    assert body.host.labels == 2


def test_an_unlabelled_incident_with_a_breach_is_not_labelled_in_any_count():
    # Spec G4: the queue still lists it, and no label count includes it.
    facts = [fact(), fact("b.ldn.x", label="real_incident", basis="operator", labelled_at=at(2))]

    count, rows = queue_rows(facts, [episode()], limit=10)

    assert count == 1 and rows[0].evidence is not None
    assert summary([labelled("b.ldn.x", "real_incident")], count, since=None, host=None, needed=10).labelled == 1


# --- The what-if: fixture L, ten incidents (HLD learning-loop 9) ------------------------------------------------

FIXTURE_L = [  # (score, class)
    (0.65, "breach_followed"),
    (0.72, "real"),
    (0.74, "unknown"),
    (0.81, "false_alarm"),
    (0.83, "breach_followed"),
    (0.85, "false_alarm"),
    (0.88, "false_alarm"),
    (0.90, "breach_followed"),
    (0.92, "real"),
    (0.95, "real"),
]
LABELS = {"real": "real_incident", "false_alarm": "false_alarm"}
CHANGED = at(24 * 40)


def policy(version: int, line: float, created: datetime, overrides: dict | None = None) -> Policy:
    return Policy(
        version=version,
        policy=PolicyDocument(confirm_threshold=line, host_overrides=overrides or {}),
        changed_by=None,
        changed_by_name="system",
        reason="test",
        created_at=created,
    )


def fixture_l(placed: datetime, source: str = "detection") -> tuple[list[IncidentFact], list[Episode]]:
    facts, episodes = [], []
    for index, (score, kind) in enumerate(FIXTURE_L):
        host = f"h{index}.ldn.x"
        seen = placed - timedelta(hours=1)
        facts.append(
            fact(
                host,
                label=LABELS.get(kind),
                confirmed_at=placed if score >= 0.8 else None,
                opened_at=placed,
                observed_at=seen,
                last_observed_at=seen,
                sources=[source],
                peaks={source: score},
            )
        )
        if kind == "breach_followed":
            episodes.append(episode(breach=0, host=host).model_copy(update={"breach_at": seen + timedelta(minutes=20)}))
    return facts, episodes


def histogram(facts, episodes, line=0.8, overrides=None, source=None, host=None):
    return score_histogram(
        facts,
        episodes,
        policy(3, line, CHANGED, overrides),
        from_date=date(2026, 1, 1),
        to_date=date(2026, 2, 1),
        source=source,
        host=host,
    )


def test_a_score_goes_in_the_bin_its_hundredths_name():
    assert [bin_of(s) for s in (0.0, 0.29, 0.8, 0.999, 1.0)] == [0, 29, 80, 99, 99]


def test_fixture_l_fills_the_bins_of_the_design():
    facts, episodes = fixture_l(CHANGED)

    body = histogram(facts, episodes)

    assert (body.incidents, body.unscored, body.excluded_hosts, body.current, body.policy_version) == (10, 0, 0, 0.8, 3)
    assert [(b.bin, b.real, b.false_alarm, b.breach_followed, b.unknown) for b in body.bins] == [
        (65, 0, 0, 1, 0),
        (72, 1, 0, 0, 0),
        (74, 0, 0, 0, 1),
        (81, 0, 1, 0, 0),
        (83, 0, 0, 1, 0),
        (85, 0, 1, 0, 0),
        (88, 0, 1, 0, 0),
        (90, 0, 0, 1, 0),
        (92, 1, 0, 0, 0),
        (95, 1, 0, 0, 0),
    ]


def test_a_source_keeps_its_own_peak_and_leaves_out_incidents_it_took_no_part_in():
    facts, episodes = fixture_l(CHANGED)
    other, _ = fixture_l(CHANGED, source="prediction")

    body = histogram(facts + other[:2], episodes, source="detection")

    assert body.incidents == 10 and body.source == "detection"
    assert histogram(facts + other[:2], episodes, source="forecasting").bins == []
    # An incident two models flagged is in each source's histogram, with that source's own score.
    both = fact("z.ldn.x", sources=["detection", "prediction"], peaks={"detection": 0.7, "prediction": 0.93})
    assert [b.bin for b in histogram([both], [], source="detection").bins] == [70]
    assert [b.bin for b in histogram([both], [], source="prediction").bins] == [93]
    assert [b.bin for b in histogram([both], []).bins] == [93]


def test_an_incident_with_no_stored_score_is_counted_apart():
    body = histogram([fact("o.ldn.x", peaks={})], [])

    assert (body.incidents, body.unscored, body.bins) == (0, 1, [])


def test_nothing_unlabelled_is_ever_a_false_alarm():
    facts, episodes = fixture_l(CHANGED)

    body = histogram([f for f in facts if f.label is None], episodes)

    assert sum(b.false_alarm for b in body.bins) == 0 and sum(b.real for b in body.bins) == 0


def test_hosts_with_their_own_line_are_left_out_and_counted_and_have_their_own_histogram():
    facts, episodes = fixture_l(CHANGED)
    overrides = {"h3.ldn.x": 0.7, "h4.ldn.x": 0.95}

    fleet = histogram(facts, episodes, overrides=overrides)
    own = histogram(facts, episodes, overrides=overrides, host="h3.ldn.x")

    assert (fleet.incidents, fleet.excluded_hosts, fleet.current) == (8, 2, 0.8)
    assert (own.incidents, own.excluded_hosts, own.current, own.host) == (1, 0, 0.7, "h3.ldn.x")
    assert [b.bin for b in own.bins] == [81]


def test_test_sites_are_in_no_histogram():
    assert histogram([fact("t.tst.x", peaks={"detection": 0.9})], []).incidents == 0


def test_the_seed_version_has_no_before():
    seed = policy(1, 0.8, CHANGED)

    assert impact_window(seed, None, CHANGED) is None
    body = impact(seed, None, [], [], CHANGED)
    assert (body.from_, body.same_alerts, body.what_followed) == (None, None, None)


def test_the_same_alerts_are_judged_at_both_lines():
    old, new = policy(2, 0.8, CHANGED - timedelta(days=30)), policy(3, 0.9, CHANGED)
    facts, episodes = fixture_l(CHANGED - timedelta(days=1))
    now = CHANGED + timedelta(days=2, hours=4)

    body = impact(new, old, facts, episodes, now)

    assert body.same_alerts.before.model_dump() == {"confirmed": 7, "real": 2, "false_alarm": 3, "breach_followed": 2}
    assert body.same_alerts.after.model_dump() == {"confirmed": 3, "real": 2, "false_alarm": 0, "breach_followed": 1}
    assert (body.window_hours, body.complete, body.followed_hours, body.unscored) == (168, False, 52, 0)
    assert (body.from_.confirm_threshold, body.to.confirm_threshold) == (0.8, 0.9)
    # What followed is what was actually judged: nothing came after the change yet.
    assert body.what_followed.before == body.same_alerts.before
    assert body.what_followed.after.confirmed == 0


def test_what_followed_counts_the_alerts_after_the_change_as_they_were_judged():
    old, new = policy(2, 0.8, CHANGED - timedelta(days=30)), policy(3, 0.9, CHANGED)
    after, episodes = fixture_l(CHANGED + timedelta(days=1))

    body = impact(new, old, after, episodes, CHANGED + timedelta(days=9))

    assert body.complete is True and body.followed_hours == 168
    assert body.what_followed.after.model_dump() == {"confirmed": 7, "real": 2, "false_alarm": 3, "breach_followed": 2}


def test_each_side_is_as_long_as_the_earlier_version_was_in_force():
    old, new = policy(2, 0.8, CHANGED - timedelta(hours=6)), policy(3, 0.9, CHANGED)
    now = CHANGED + timedelta(hours=2)

    window = impact_window(new, old, now)
    body = impact(new, old, [], [], now)

    assert window == (CHANGED - timedelta(hours=6), now, timedelta(hours=6))
    assert (body.window_hours, body.complete, body.followed_hours) == (6, False, 2)


def test_a_host_is_judged_by_its_own_line_in_each_version():
    old = policy(2, 0.8, CHANGED - timedelta(days=30), {"h3.ldn.x": 0.95})
    new = policy(3, 0.8, CHANGED, {"h3.ldn.x": 0.7})
    facts, episodes = fixture_l(CHANGED - timedelta(days=1))

    body = impact(new, old, facts[3:4], episodes, CHANGED + timedelta(days=1))

    assert (body.same_alerts.before.confirmed, body.same_alerts.after.confirmed) == (0, 1)


def test_an_incident_with_no_score_cannot_be_judged_again_and_is_counted():
    old, new = policy(2, 0.8, CHANGED - timedelta(days=30)), policy(3, 0.9, CHANGED)
    day = CHANGED - timedelta(days=1)
    legacy = fact("o.ldn.x", opened_at=day, confirmed_at=day, peaks={})

    body = impact(new, old, [legacy], [], CHANGED + timedelta(days=1))

    assert body.unscored == 1 and body.same_alerts.before.confirmed == 0 and body.what_followed.before.confirmed == 1
