"""The label check: which labelled incidents a model flags, and what happens when labels can't be read."""

from datetime import datetime, timezone

import httpx
import pytest
from app import api, labels
from conftest import BUNDLE, FRAMES, HOSTS, TIMES


def row(host, first, last, label="real_incident", **extra):
    return {
        "incident_id": f"i-{host}-{first}-{label}",
        "host": host,
        "label": label,
        "labelled_at": "2026-11-01T00:00:00Z",
        "first_observed_at": None if first is None else TIMES[first].isoformat(),
        "last_observed_at": None if last is None else TIMES[last].isoformat(),
        **extra,
    }


# 4595 is overloaded for the last 24 buckets; 8604 is quiet throughout.
ROWS = [
    row(HOSTS[0], -20, -10),  # real, in the overload
    row(HOSTS[0], -18, -12, "false_alarm"),  # false alarm over the same overload: still flagged
    row(HOSTS[1], 400, 410),  # real, but the model sees nothing there
    row(HOSTS[1], 300, 310, "false_alarm"),  # quiet: not flagged
    row(HOSTS[0], None, None),  # no data time
    row("9999.xxx.domain.net", 100, 110),  # a host the model does not know
]


def test_counts_what_the_model_flags_around_each_labelled_incident():
    assert labels.check(BUNDLE, FRAMES, ROWS) == {
        "incidents": 6,
        "real": 2,
        "real_flagged": 1,
        "false_alarm": 2,
        "false_flagged": 1,
        "skipped": 2,
    }


def test_an_incident_outside_the_kept_data_is_skipped():
    late = row(HOSTS[0], 0, 0, first_observed_at="2027-01-01T00:00:00Z", last_observed_at="2027-01-01T01:00:00Z")
    assert labels.check(BUNDLE, FRAMES, [late])["skipped"] == 1


def test_nothing_is_inferred_without_a_label():
    assert labels.check(BUNDLE, FRAMES, []) == {
        "incidents": 0,
        "real": 0,
        "real_flagged": 0,
        "false_alarm": 0,
        "false_flagged": 0,
        "skipped": 0,
    }


def test_fetch_asks_the_judge_for_a_year_of_labels(monkeypatch):
    seen = {}

    def get(url, params, timeout):
        seen.update(url=url, params=params, timeout=timeout)
        return httpx.Response(200, json=ROWS, request=httpx.Request("GET", url))

    monkeypatch.setattr(labels.httpx, "get", get)
    assert labels.fetch("http://judge:8000", datetime(2026, 11, 12, tzinfo=timezone.utc)) == ROWS
    assert seen["url"] == "http://judge:8000/labels" and seen["timeout"] == 5
    assert seen["params"] == {"from": "2025-11-12", "to": "2026-11-13"}  # 366 days: the judge's longest


@pytest.mark.parametrize("failure", [httpx.ConnectError("down"), httpx.ReadTimeout("slow")])
def test_an_unreachable_judge_is_none_not_an_error(monkeypatch, failure):
    def get(*args, **kwargs):
        raise failure

    monkeypatch.setattr(labels.httpx, "get", get)
    assert labels.fetch_or_none("http://judge:8000") is None
    assert labels.fetch_or_none(None) is None


def test_a_judge_error_status_is_none(monkeypatch):
    monkeypatch.setattr(labels.httpx, "get", lambda url, **kw: httpx.Response(500, request=httpx.Request("GET", url)))
    assert labels.fetch_or_none("http://judge:8000") is None


def test_performance_labelled_scores_the_serving_model_and_caches(client, monkeypatch):
    monkeypatch.setattr(labels, "fetch_or_none", lambda url: ROWS)
    api._labelled_cache.clear()

    body = client.get("/performance/labelled").json()
    assert body["available"] is True and body["model_version"] == "moe_w1_005_Standard_prc_p99_min1_v2_joint"
    assert (body["real"], body["real_flagged"], body["false_alarm"], body["false_flagged"]) == (2, 1, 2, 1)

    monkeypatch.setattr(labels, "check", lambda *a: pytest.fail("rescored with nothing new"))
    assert client.get("/performance/labelled").json() == body


def test_performance_labelled_says_unavailable_when_the_judge_cannot_be_read(client, monkeypatch):
    monkeypatch.setattr(labels, "fetch_or_none", lambda url: None)
    assert client.get("/performance/labelled").json() == {"available": False}
