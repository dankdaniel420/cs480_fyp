"""Comments, the resolution note, reassign, reopen and snooze: what an operator does to an incident."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

FLAG = {"host": "srv-ldn-014", "source_service": "detection", "source_id": "det-1", "score": 0.9}
ADA = {"assignee_id": "u-ada", "assignee_name": "Ada Admin", "note": "your host, your call"}


@pytest.fixture
def flagged(client) -> dict:
    return client.post("/submit", json=FLAG).json()


def comments(flagged) -> str:
    return f"/incidents/{flagged['incident_id']}/comments"


def resolution(flagged) -> str:
    return f"/incidents/{flagged['incident_id']}/resolution"


@pytest.fixture
def resolved(client, act_as, operator) -> dict:
    """A flagged, acknowledged, labelled and manually resolved incident."""
    flagged = client.post("/submit", json=FLAG).json()
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement", json={"note": "on it"})
    client.post(f"/verdicts/{flagged['id']}/feedback", json={"label": "real_incident"})
    client.post(f"/incidents/{flagged['incident_id']}/resolution")
    return flagged


def reopen(client, flagged, reason="closed too early"):
    return client.post(f"/incidents/{flagged['incident_id']}/reopening", json={"reason": reason})


def activity(client, flagged) -> list[dict]:
    return client.get(f"/incidents/{flagged['incident_id']}/activity").json()


def test_a_comment_needs_a_token_and_the_acknowledge_permission(client, act_as, viewer, flagged):
    assert client.post(comments(flagged), json={"text": "hi"}).status_code == 401
    act_as(viewer)
    assert client.post(comments(flagged), json={"text": "hi"}).status_code == 403
    assert [e["kind"] for e in activity(client, flagged)] == ["opened"]


def test_a_comment_is_201_and_shows_in_activity_with_the_actor_from_the_token(client, act_as, operator, flagged):
    act_as(operator)

    response = client.post(comments(flagged), json={"text": "  checking the pool  "})

    assert response.status_code == 201
    entry = response.json()
    assert (entry["kind"], entry["actor_name"], entry["note"], entry["meta"]) == (
        "commented",
        "Olive Ops",
        "checking the pool",
        {},
    )
    uuid.UUID(entry["id"])
    assert activity(client, flagged)[-1] == entry


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "   "}, {"text": "x" * 1001}, {}, {"text": "hi", "actor_name": "Eve"}])
def test_a_comment_must_be_1_to_1000_characters_after_trimming(client, act_as, operator, flagged, body):
    act_as(operator)
    assert client.post(comments(flagged), json=body).status_code == 422
    assert [e["kind"] for e in activity(client, flagged)] == ["opened"]


def test_a_comment_of_exactly_1000_characters_is_kept(client, act_as, operator, flagged):
    act_as(operator)
    assert client.post(comments(flagged), json={"text": " " + "x" * 1000 + " "}).status_code == 201


def test_a_comment_on_an_unknown_or_demo_reset_incident_is_404(client, act_as, operator):
    act_as(operator)
    assert client.post(f"/incidents/{uuid.uuid4()}/comments", json={"text": "hi"}).status_code == 404
    sim = client.post("/submit", json={**FLAG, "host": "srv-sim", "source_id": "blob-inject-1"}).json()
    client.post("/demo/reset")
    assert client.post(f"/incidents/{sim['incident_id']}/comments", json={"text": "hi"}).status_code == 404


def test_a_comment_can_be_added_to_a_resolved_incident_and_identical_ones_are_kept(client, act_as, operator, flagged):
    act_as(operator)
    client.post(resolution(flagged))
    client.post(comments(flagged), json={"text": "same"})
    client.post(comments(flagged), json={"text": "same"})

    assert [e["kind"] for e in activity(client, flagged)] == ["opened", "resolved", "commented", "commented"]


def test_comments_cannot_be_edited_or_deleted(client, act_as, operator, flagged):
    act_as(operator)
    entry = client.post(comments(flagged), json={"text": "hi"}).json()
    assert client.put(f"{comments(flagged)}/{entry['id']}", json={"text": "x"}).status_code in (404, 405)
    assert client.delete(f"{comments(flagged)}/{entry['id']}").status_code in (404, 405)


def test_resolving_with_a_note_puts_it_on_the_resolved_row(client, act_as, operator, flagged):
    act_as(operator)

    response = client.post(resolution(flagged), json={"note": "  restarted the pool  "})

    assert response.status_code == 200 and response.json()["status"] == "resolved"
    resolved = activity(client, flagged)[-1]
    assert (resolved["kind"], resolved["actor_name"], resolved["note"]) == ("resolved", "Olive Ops", "restarted the pool")


@pytest.mark.parametrize("request_args", [{}, {"json": {}}, {"json": {"note": None}}, {"json": {"note": "  "}}])
def test_resolving_without_a_note_still_works(client, act_as, operator, flagged, request_args):
    act_as(operator)
    assert client.post(resolution(flagged), **request_args).status_code == 200
    assert activity(client, flagged)[-1]["note"] is None


def test_the_note_is_at_most_500_characters_and_nothing_else_is_accepted(client, act_as, operator, flagged):
    act_as(operator)
    assert client.post(resolution(flagged), json={"note": "x" * 501}).status_code == 422
    assert client.post(resolution(flagged), json={"note": "ok", "resolved_by": "Eve"}).status_code == 422
    assert client.get(f"/incidents/{flagged['incident_id']}").json()["incident"]["status"] == "open"
    assert client.post(resolution(flagged), json={"note": "x" * 500}).status_code == 200


def test_resolving_again_keeps_the_first_note(client, act_as, operator, flagged):
    act_as(operator)
    client.post(resolution(flagged), json={"note": "first"})
    client.post(resolution(flagged), json={"note": "second"})

    resolved = [e for e in activity(client, flagged) if e["kind"] == "resolved"]
    assert [e["note"] for e in resolved] == ["first"]


def test_resolve_still_needs_the_permission_and_a_known_incident(client, act_as, viewer, operator, flagged):
    assert client.post(resolution(flagged), json={"note": "x"}).status_code == 401
    act_as(viewer)
    assert client.post(resolution(flagged), json={"note": "x"}).status_code == 403
    act_as(operator)
    assert client.post(f"/incidents/{uuid.uuid4()}/resolution", json={"note": "x"}).status_code == 404


def assign(client, flagged, body=ADA):
    return client.put(f"/incidents/{flagged['incident_id']}/assignment", json=body)


def test_assignment_needs_a_token_and_the_acknowledge_permission(client, act_as, viewer, flagged):
    assert assign(client, flagged).status_code == 401
    act_as(viewer)
    assert assign(client, flagged).status_code == 403


def test_reassigning_replaces_the_owner_on_the_incident_and_every_verdict(client, act_as, operator, flagged):
    client.post("/submit", json=FLAG)
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement")

    incident = assign(client, flagged).json()

    assert incident["acknowledgement"]["by"] == "u-ada" and incident["acknowledgement"]["by_name"] == "Ada Admin"
    verdicts = client.get(f"/incidents/{flagged['incident_id']}").json()["verdicts"]
    assert {v["acknowledgement"]["by_name"] for v in verdicts} == {"Ada Admin"}


def test_the_activity_shows_who_handed_it_to_whom_and_why(client, act_as, operator, flagged):
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement")
    assign(client, flagged)

    entries = client.get(f"/incidents/{flagged['incident_id']}/activity").json()

    assigned = [e for e in entries if e["kind"] == "assigned"]
    assert len(assigned) == 1
    assert assigned[0]["actor_name"] == operator.name and assigned[0]["note"] == ADA["note"]
    assert assigned[0]["meta"] == {"assignee_id": "u-ada", "assignee_name": "Ada Admin", "from_name": operator.name}


def test_an_unowned_incident_can_be_assigned_and_from_name_is_none(client, act_as, operator, flagged):
    act_as(operator)
    assign(client, flagged)

    [assigned] = [e for e in client.get(f"/incidents/{flagged['incident_id']}/activity").json() if e["kind"] == "assigned"]

    assert assigned["meta"]["from_name"] is None


def test_another_person_needs_a_reason_but_taking_it_over_does_not(client, act_as, operator, flagged):
    act_as(operator)

    assert assign(client, flagged, {**ADA, "note": None}).status_code == 422
    assert assign(client, flagged, {**ADA, "note": "   "}).status_code == 422
    taken = assign(client, flagged, {"assignee_id": operator.id, "assignee_name": operator.name})

    assert taken.status_code == 200 and taken.json()["acknowledgement"]["by"] == operator.id


def test_a_resolved_incident_is_409_and_writes_nothing(client, act_as, operator, flagged):
    act_as(operator)
    client.post(f"/incidents/{flagged['incident_id']}/resolution")

    response = assign(client, flagged)

    assert response.status_code == 409 and response.json()["error"]["current"]["status"] == "resolved"
    kinds = [e["kind"] for e in client.get(f"/incidents/{flagged['incident_id']}/activity").json()]
    assert "assigned" not in kinds


def test_unknown_incident_404_extra_fields_and_bad_body_422(client, act_as, operator, flagged):
    act_as(operator)

    assert client.put(f"/incidents/{uuid.uuid4()}/assignment", json=ADA).status_code == 404
    assert assign(client, flagged, {**ADA, "actor": "spoof"}).status_code == 422
    assert assign(client, flagged, {"assignee_id": "u-ada"}).status_code == 422
    assert assign(client, flagged, {**ADA, "note": "x" * 501}).status_code == 422


def test_a_demo_reset_incident_is_404(client, act_as, operator):
    injected = client.post("/submit", json={**FLAG, "host": "srv-sim-1", "source_id": "blob-inject-1"}).json()
    client.post("/demo/reset")
    act_as(operator)

    assert client.put(f"/incidents/{injected['incident_id']}/assignment", json=ADA).status_code == 404


def test_reopen_returns_it_to_open_with_owner_and_label_and_adds_one_row(client, operator, resolved):
    response = reopen(client, resolved, "  closed too early  ")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["resolved_at"], body["resolution"], body["resolved_by_name"]) == ("open", None, None, None)
    assert body["reopened_at"] is not None
    assert body["acknowledgement"]["by_name"] == operator.name
    entries = activity(client, resolved)
    assert [e["kind"] for e in entries] == ["opened", "acknowledged", "labelled", "resolved", "reopened"]
    assert (entries[-1]["actor_name"], entries[-1]["note"]) == (operator.name, "closed too early")
    label = client.get(f"/verdicts/{resolved['id']}/feedback").json()["feedback"]
    assert label["label"] == "real_incident"


def test_reopening_an_open_incident_changes_nothing_and_writes_nothing(client, resolved):
    reopen(client, resolved)
    again = reopen(client, resolved, "again")

    assert again.status_code == 200 and again.json()["status"] == "open"
    assert [e["kind"] for e in activity(client, resolved)].count("reopened") == 1


def test_a_quiet_closed_incident_can_be_reopened(client, act_as, operator, repository):
    flagged = client.post("/submit", json=FLAG).json()
    incident = repository._incidents[uuid.UUID(flagged["incident_id"])]
    hour = timedelta(hours=1)
    repository._incidents[incident.id] = incident.model_copy(
        update={"opened_at": incident.opened_at - hour, "last_flag_at": incident.last_flag_at - hour}
    )
    act_as(operator)

    response = reopen(client, flagged)

    assert response.status_code == 200 and response.json()["status"] == "open"


def test_a_reopened_incident_is_open_at_29_minutes_and_quiet_closed_at_31(client, resolved, repository):
    reopen(client, resolved)
    incident_id = uuid.UUID(resolved["incident_id"])
    # The last flag is long past, so only the reopen keeps it open.
    for minutes_ago, status in ((29, "open"), (31, "resolved")):
        incident = repository._incidents[incident_id]
        repository._incidents[incident_id] = incident.model_copy(
            update={
                "status": "open",
                "resolved_at": None,
                "last_flag_at": datetime.now(timezone.utc) - timedelta(hours=5),
                "reopened_at": datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
            }
        )
        got = client.get(f"/incidents/{resolved['incident_id']}").json()["incident"]
        assert got["status"] == status
    assert got["resolution"] == "quiet"


def test_reopen_is_refused_while_the_host_has_a_newer_open_incident(client, resolved):
    newer = client.post("/submit", json={**FLAG, "source_id": "det-2"}).json()
    assert newer["incident_id"] != resolved["incident_id"]

    response = reopen(client, resolved)

    assert response.status_code == 409
    assert response.json()["error"]["current"]["id"] == newer["incident_id"]
    assert [e["kind"] for e in activity(client, resolved)][-1] == "resolved"


def test_a_simulated_open_incident_does_not_block_reopening_a_real_one(client, resolved):
    client.post("/submit", json={**FLAG, "source_id": "blob-inject-1"})

    assert reopen(client, resolved).status_code == 200


@pytest.mark.parametrize("reason", ["", "   "])
def test_a_blank_reason_is_422(client, resolved, reason):
    assert reopen(client, resolved, reason).status_code == 422


def test_a_missing_or_overlong_reason_or_an_extra_field_is_422(client, resolved):
    url = f"/incidents/{resolved['incident_id']}/reopening"
    assert client.post(url, json={}).status_code == 422
    assert client.post(url, json={"reason": "x" * 501}).status_code == 422
    assert client.post(url, json={"reason": "x", "by": "me"}).status_code == 422


def test_unknown_incident_is_404_and_a_demo_reset_one_too(client, act_as, operator):
    act_as(operator)
    assert client.post(f"/incidents/{uuid.uuid4()}/reopening", json={"reason": "x"}).status_code == 404
    injected = client.post("/submit", json={**FLAG, "host": "srv-sim-1", "source_id": "blob-inject-1"}).json()
    client.post("/demo/reset")
    assert client.post(f"/incidents/{injected['incident_id']}/reopening", json={"reason": "x"}).status_code == 404


def test_reopen_needs_a_token_and_the_acknowledge_permission(client, act_as, viewer, resolved):
    act_as(None)
    assert reopen(client, resolved).status_code == 401
    act_as(viewer)
    assert reopen(client, resolved).status_code == 403
    assert [e["kind"] for e in activity(client, resolved)][-1] == "resolved"


# ---- snooze (PUT / DELETE /incidents/{id}/snooze)

INCONCLUSIVE = {**FLAG, "score": 0.4, "source_id": "det-low"}


@pytest.fixture
def open_incident(client) -> dict:
    return client.post("/submit", json=FLAG).json()


def snooze(client, flagged, hours=4, reason="known noisy"):
    return client.put(f"/incidents/{flagged['incident_id']}/snooze", json={"hours": hours, "reason": reason})


def test_snoozing_fills_the_incident_and_the_list_and_adds_one_row(client, act_as, operator, open_incident):
    act_as(operator)
    before = datetime.now(timezone.utc)

    response = snooze(client, open_incident, 4, "  known noisy  ")

    assert response.status_code == 200, response.text
    shown = response.json()["snooze"]
    assert (shown["reason"], shown["by_name"]) == ("known noisy", operator.name)
    assert (
        before + timedelta(hours=4) <= datetime.fromisoformat(shown["until"]) <= datetime.now(timezone.utc) + timedelta(hours=4)
    )
    assert client.get(f"/incidents/{open_incident['incident_id']}").json()["incident"]["snooze"] == shown
    assert [i["snooze"] for i in client.get("/incidents").json()] == [shown]
    [entry] = [e for e in activity(client, open_incident) if e["kind"] == "snoozed"]
    assert (entry["actor_name"], entry["note"]) == (operator.name, "known noisy")
    assert datetime.fromisoformat(entry["meta"]["until"]) == datetime.fromisoformat(shown["until"])


def test_a_new_snooze_replaces_the_old_one(client, act_as, operator, open_incident):
    act_as(operator)
    snooze(client, open_incident, 1, "first")
    snooze(client, open_incident, 24, "second")

    shown = client.get(f"/incidents/{open_incident['incident_id']}").json()["incident"]["snooze"]

    assert shown["reason"] == "second"
    assert [e["kind"] for e in activity(client, open_incident)].count("snoozed") == 2


def test_the_hosts_other_incidents_and_other_hosts_are_not_marked(client, act_as, operator, open_incident):
    other = client.post("/submit", json={**FLAG, "host": "srv-other", "source_id": "det-o"}).json()
    act_as(operator)
    snooze(client, open_incident)

    assert client.get(f"/incidents/{other['incident_id']}").json()["incident"]["snooze"] is None


def test_an_inconclusive_flag_or_an_escalation_while_snoozed_is_muted_and_keeps_its_event(client, act_as, operator):
    first = client.post("/submit", json=INCONCLUSIVE).json()
    act_as(operator)
    snooze(client, first)

    escalated = client.post("/submit", json={**INCONCLUSIVE, "source_service": "prediction", "source_id": "p-1"}).json()
    repeat = client.post("/submit", json={**INCONCLUSIVE, "source_id": "det-low-2"}).json()

    assert (escalated["incident_event"], escalated["muted"]) == ("escalated", True)
    assert (repeat["incident_event"], repeat["muted"]) == ("repeat", True)
    assert first["muted"] is False  # stored before the snooze
    assert client.get(f"/incidents/{first['incident_id']}").json()["incident"]["snooze"] is not None


def test_a_flag_that_turns_it_confirmed_ends_the_snooze_and_is_not_muted(client, act_as, operator):
    first = client.post("/submit", json=INCONCLUSIVE).json()
    act_as(operator)
    snooze(client, first)

    turned = client.post("/submit", json={**FLAG, "source_id": "det-high", "score": 0.95}).json()

    assert (turned["incident_event"], turned["muted"]) == ("escalated", False)
    assert client.get(f"/incidents/{first['incident_id']}").json()["incident"]["snooze"] is None
    ended = [e for e in activity(client, first) if e["kind"] == "unsnoozed"]
    assert [(e["actor_name"], e["meta"]) for e in ended] == [(None, {"cause": "confirmed_alert"})]


def test_a_new_confirmed_incident_on_a_snoozed_host_ends_the_snooze(client, act_as, operator, open_incident):
    act_as(operator)
    snooze(client, open_incident)
    client.post(f"/incidents/{open_incident['incident_id']}/resolution")

    fresh = client.post("/submit", json={**FLAG, "source_id": "det-new"}).json()

    assert (fresh["incident_event"], fresh["muted"]) == ("opened", False)
    assert fresh["incident_id"] != open_incident["incident_id"]
    assert [e["kind"] for e in activity(client, fresh)] == ["opened", "unsnoozed"]


def test_a_new_inconclusive_incident_on_a_snoozed_host_is_muted(client, act_as, operator, open_incident):
    act_as(operator)
    snooze(client, open_incident)
    client.post(f"/incidents/{open_incident['incident_id']}/resolution")

    fresh = client.post("/submit", json=INCONCLUSIVE).json()

    assert (fresh["incident_event"], fresh["muted"]) == ("opened", True)


def test_an_expired_snooze_mutes_nothing_and_shows_nowhere(client, act_as, operator, open_incident, repository):
    act_as(operator)
    snooze(client, open_incident)
    repository._snoozes[FLAG["host"]] = repository._snoozes[FLAG["host"]].model_copy(
        update={"until": datetime.now(timezone.utc) - timedelta(seconds=1)}
    )

    later = client.post("/submit", json={**INCONCLUSIVE, "source_service": "prediction", "source_id": "p-2"}).json()

    assert later["muted"] is False
    assert client.get(f"/incidents/{open_incident['incident_id']}").json()["incident"]["snooze"] is None


def test_ending_a_snooze_removes_it_and_adds_one_row(client, act_as, operator, open_incident):
    act_as(operator)
    snooze(client, open_incident)

    ended = client.delete(f"/incidents/{open_incident['incident_id']}/snooze")
    again = client.delete(f"/incidents/{open_incident['incident_id']}/snooze")  # nothing left to end

    assert ended.status_code == 200 and ended.json()["snooze"] is None
    assert again.status_code == 200 and again.json()["id"] == open_incident["incident_id"]
    manual = [e for e in activity(client, open_incident) if e["kind"] == "unsnoozed"]
    assert [(e["actor_name"], e["meta"]) for e in manual] == [(operator.name, {"cause": "manual"})]
    assert client.post("/submit", json={**INCONCLUSIVE, "source_id": "x"}).json()["muted"] is False


def test_ending_an_expired_snooze_writes_no_row(client, act_as, operator, open_incident, repository):
    act_as(operator)
    snooze(client, open_incident)
    repository._snoozes[FLAG["host"]] = repository._snoozes[FLAG["host"]].model_copy(
        update={"until": datetime.now(timezone.utc) - timedelta(seconds=1)}
    )

    assert client.delete(f"/incidents/{open_incident['incident_id']}/snooze").status_code == 200
    assert [e["kind"] for e in activity(client, open_incident)].count("unsnoozed") == 0


def test_a_resolved_incident_cannot_be_snoozed(client, act_as, operator, resolved):
    response = snooze(client, resolved)

    assert response.status_code == 409
    assert response.json()["error"]["current"]["status"] == "resolved"


@pytest.mark.parametrize(
    "body", [{"hours": 2, "reason": "x"}, {"hours": 4}, {"hours": 4, "reason": "   "}, {"hours": 4, "reason": "x", "by": "me"}]
)
def test_hours_outside_1_4_24_and_a_blank_reason_are_422(client, act_as, operator, open_incident, body):
    act_as(operator)

    assert client.put(f"/incidents/{open_incident['incident_id']}/snooze", json=body).status_code == 422
    assert client.get(f"/incidents/{open_incident['incident_id']}").json()["incident"]["snooze"] is None


def test_an_overlong_reason_is_422(client, act_as, operator, open_incident):
    act_as(operator)
    assert snooze(client, open_incident, 1, "x" * 501).status_code == 422


def test_snooze_unknown_or_reset_incident_is_404(client, act_as, operator):
    act_as(operator)
    assert client.put(f"/incidents/{uuid.uuid4()}/snooze", json={"hours": 1, "reason": "x"}).status_code == 404
    assert client.delete(f"/incidents/{uuid.uuid4()}/snooze").status_code == 404
    injected = client.post("/submit", json={**FLAG, "host": "srv-sim-9", "source_id": "blob-inject-9"}).json()
    client.post("/demo/reset")
    assert snooze(client, injected).status_code == 404
    assert client.delete(f"/incidents/{injected['incident_id']}/snooze").status_code == 404


def test_snooze_needs_a_token_and_the_acknowledge_permission(client, act_as, viewer, open_incident):
    url = f"/incidents/{open_incident['incident_id']}/snooze"
    for who, expected in ((None, 401), (viewer, 403)):
        act_as(who)
        assert client.put(url, json={"hours": 1, "reason": "x"}).status_code == expected
        assert client.delete(url).status_code == expected
    assert client.get(f"/incidents/{open_incident['incident_id']}").json()["incident"]["snooze"] is None


def test_a_demo_reset_takes_away_a_snooze_set_on_a_simulated_incident_but_not_a_real_one(client, act_as, operator, repository):
    sim = client.post("/submit", json={**FLAG, "host": "srv-sim-snz", "source_id": "blob-inject-snz"}).json()
    real = client.post("/submit", json={**FLAG, "host": "srv-real-snz", "source_id": "det-real-snz"}).json()
    act_as(operator)
    snooze(client, sim)
    snooze(client, real)

    client.post("/demo/reset")

    assert "srv-sim-snz" not in repository._snoozes
    assert "srv-real-snz" in repository._snoozes
    # A replay on the simulated host starts unmuted.
    again = client.post("/submit", json={**INCONCLUSIVE, "host": "srv-sim-snz", "source_id": "blob-inject-snz2"}).json()
    assert again["muted"] is False
    assert client.get(f"/incidents/{real['incident_id']}").json()["incident"]["snooze"] is not None
