"""RCA reads confirmed verdicts from the judge and metrics from the data service."""

from datetime import datetime, timezone

import httpx
import pytest
from app import api
from app.evidence import ModelTools, describe_trend
from app.sources import fetch_confirmed_verdicts

VERDICTS = [
    {
        "id": "11111111-1111-1111-1111-111111111111",
        "host": "3837.ldn.domain.net",
        "verdict": "confirmed",
        "reason": "prediction scored 0.91. cpu trend",
        "confidence": 0.91,
        "source_service": "prediction",
        "source_id": "b:3837:60m",
        "created_at": "2026-08-01T02:00:00Z",
    },
    {
        "id": "22222222-2222-2222-2222-222222222222",
        "host": "1605.ldn.domain.net",
        "verdict": "inconclusive",
        "reason": "below threshold",
        "confidence": 0.86,
        "source_service": "prediction",
        "source_id": "b:1605:60m",
        "created_at": "2026-08-01T02:00:00Z",
    },
    {
        "id": "33333333-3333-3333-3333-333333333333",
        "host": "x",
        "verdict": "confirmed",
        "reason": "",
        "confidence": 0.9,
        "source_service": "unknown-service",
        "source_id": "b:x",
        "created_at": "2026-08-01T02:00:00Z",
    },
]


def client_for(routes: dict) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        for path, body in routes.items():
            if request.url.path.endswith(path):
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_only_confirmed_verdicts_become_alerts():
    alerts = fetch_confirmed_verdicts(client_for({"/verdicts": VERDICTS}))
    assert [a.alert_id for a in alerts] == [VERDICTS[0]["id"]]  # inconclusive and bad source skipped
    assert alerts[0].score == 0.91
    assert alerts[0].detail == "prediction scored 0.91. cpu trend"


def test_only_breaching_metrics_become_evidence(alert):
    points = [
        {"_time": "2026-05-01T09:30:00Z", "Avg_CPU": 70.0, "memUsedPct": 95.0},
        {"_time": "2026-05-01T09:45:00Z", "Avg_CPU": 79.0, "memUsedPct": 91.0},
    ]
    tools = ModelTools(client_for({"/metrics": {"host": alert.host, "points": points}}))
    evidence = tools.recent_metrics(alert)
    assert [e.reference for e in evidence] == ["memUsedPct"]  # CPU stayed under 80
    assert evidence[0].value == "Memory use fell from 95% to 91% over the last 60 min, above its 90% alarm line"


def test_metric_window_is_the_feeds_last_hour_not_the_wall_clock(alert):
    """Replayed data is in the past: the window ends at the newest point, whatever the alert time."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json={
                "points": [
                    {"_time": "2026-05-01T07:00:00Z", "Avg_CPU": 99.0},  # 3 h before newest: outside the window
                    {"_time": "2026-05-01T09:15:00Z", "Avg_CPU": 85.0},
                    {"_time": "2026-05-01T10:00:00Z", "Avg_CPU": 81.0},  # newest bucket
                    {"_time": "not-a-time", "Avg_CPU": 100.0},  # unreadable: ignored
                    {"Avg_CPU": 100.0},  # no _time: ignored
                ]
            },
        )

    tools = ModelTools(httpx.Client(transport=httpx.MockTransport(handler)))
    evidence = tools.recent_metrics(alert)  # alert.detected_at is months later than the feed

    assert "since" not in seen["params"] and "until" not in seen["params"]
    assert [e.reference for e in evidence] == ["Avg_CPU"]
    # 99.0 is outside the last hour; oldest first, whatever order the points came in.
    assert evidence[0].value == "CPU fell from 85% to 81% over the last 60 min, above its 80% alarm line"
    assert evidence[0].observed_at.isoformat() == "2026-05-01T10:00:00+00:00"


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([54, 69, 84, 96], "CPU rose from 54% to 96% over the last 60 min, above its 80% alarm line"),
        ([70, 92, 75], "CPU rose from 70% to 75% over the last 60 min, after peaking at 92%, back under its 80% alarm line"),
        ([91, 91.5], "CPU held at about 92% over the last 60 min, above its 80% alarm line"),
    ],
)
def test_a_metric_reads_as_its_trend(values, expected):
    assert describe_trend("Avg_CPU", values, 80.0) == expected


def test_a_repeat_of_an_open_incident_is_not_investigated_again():
    opened = {**VERDICTS[0], "incident_event": "opened"}
    repeat = {**VERDICTS[0], "id": "33333333-3333-3333-3333-333333333333", "incident_event": "repeat"}
    escalated = {**VERDICTS[0], "id": "44444444-4444-4444-4444-444444444444", "incident_event": "escalated"}

    alerts = fetch_confirmed_verdicts(client_for({"/verdicts": [opened, repeat, escalated]}))

    assert [a.alert_id for a in alerts] == [opened["id"], escalated["id"]]


def test_the_judges_score_is_used_when_it_has_one():
    verdict = {**VERDICTS[0], "score": 0.97}
    assert fetch_confirmed_verdicts(client_for({"/verdicts": [verdict]}))[0].score == 0.97


def test_no_timed_points_gives_no_metrics(alert):
    tools = ModelTools(client_for({"/metrics": {"points": [{"Avg_CPU": 99.0}]}}))
    assert tools.recent_metrics(alert) == []


def test_data_service_down_gives_no_metrics(alert):
    tools = ModelTools(client_for({}))  # everything 404s
    assert tools.recent_metrics(alert) == []


def test_a_verdict_lost_to_a_racing_post_is_not_counted(monkeypatch):
    """The poller checks, then investigates; if POST /investigate stored this alert meanwhile, add() hands back that RCA."""
    from app.storage import MemoryRCARepository

    class RacingRepository(MemoryRCARepository):
        def get_by_alert(self, alert_id):
            return None if self._checking else super().get_by_alert(alert_id)

    racing = RacingRepository()
    racing._checking = False
    monkeypatch.setattr(api, "get_repository", lambda: racing)
    judge = client_for({"/verdicts": VERDICTS})
    assert api.poll_judge_once(judge) == 1

    racing._checking = True  # the check misses the stored RCA, as it would mid-race
    assert api.poll_judge_once(judge) == 0
    assert len(racing.list(10)) == 1


def test_each_verdict_is_investigated_once(repository):
    judge = client_for({"/verdicts": VERDICTS})
    assert api.poll_judge_once(judge) == 1
    assert api.poll_judge_once(judge) == 0


def test_swap_out_is_a_counter_so_only_growth_is_evidence(alert):
    """pgSwapOutGB only ever rises: a host sitting at 181 GB is not swapping now."""
    points = [
        {"_time": "2026-05-01T09:15:00Z", "pgSwapOutGB": 181.0},
        {"_time": "2026-05-01T10:00:00Z", "pgSwapOutGB": 181.0},
    ]
    tools = ModelTools(client_for({"/metrics": {"host": alert.host, "points": points}}))
    assert tools.recent_metrics(alert) == []


def test_swap_out_growth_within_the_hour_is_evidence(alert):
    points = [
        {"_time": "2026-05-01T09:15:00Z", "pgSwapOutGB": 640.0},
        {"_time": "2026-05-01T10:00:00Z", "pgSwapOutGB": 643.0},
    ]
    tools = ModelTools(client_for({"/metrics": {"host": alert.host, "points": points}}))
    evidence = tools.recent_metrics(alert)
    assert [e.reference for e in evidence] == ["pgSwapOutGB"]
    assert evidence[0].value == "Swap-out grew by 3.00 GB over the last 60 min, past its 0.01 GB alarm line"


def test_a_verdict_carries_the_flagged_buckets_time_to_the_alert():
    verdict = {**VERDICTS[0], "observed_at": "2026-05-29T02:00:00Z"}
    alerts = fetch_confirmed_verdicts(client_for({"/verdicts": [verdict]}))
    assert alerts[0].observed_at.isoformat() == "2026-05-29T02:00:00+00:00"


def test_metric_window_ends_at_the_flagged_bucket_not_at_newer_readings(alert):
    """An analysis that runs after newer readings arrived still looks at the hour behind the flag."""
    flagged = alert.model_copy(update={"observed_at": datetime(2026, 5, 29, 2, 0, tzinfo=timezone.utc)})
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json={
                "points": [
                    {"_time": "2026-05-29T01:30:00Z", "LoadAvg": 8.0, "Avg_CPU": 40.0},
                    {"_time": "2026-05-29T02:00:00Z", "LoadAvg": 9.6, "Avg_CPU": 92.0},  # the flagged bucket
                    {"_time": "2026-05-29T04:15:00Z", "LoadAvg": 0.7, "Avg_CPU": 4.0},  # newer and quiet: not evidence
                ]
            },
        )

    evidence = ModelTools(httpx.Client(transport=httpx.MockTransport(handler))).recent_metrics(flagged)

    assert seen["params"]["since"] == "2026-05-29T01:00:00+00:00"
    assert seen["params"]["until"] == "2026-05-29T02:00:00+00:00"
    assert "Avg_CPU" in [e.reference for e in evidence]
    assert all(e.observed_at.isoformat() == "2026-05-29T02:00:00+00:00" for e in evidence)
