"""Peer warnings only fire for hosts that have a rule."""

from datetime import datetime, timezone

from app.evidence import PeerWarningService

RULE = {
    "trigger_host": "3837.ldn.domain.net",
    "peers": ["1605.ldn.domain.net", "4232.ldn.domain.net"],
    "horizon_minutes": 15,
    "test_rate": 0.53,
    "test_lift": 8.09,
    "test_cases": 17,
}


class FakeRules:
    def __init__(self, rules):
        self._rules = rules

    def for_host(self, host):
        return self._rules.get(host)

    def healthy(self):
        return True


def test_host_with_rule_gets_a_warning():
    service = PeerWarningService(FakeRules({RULE["trigger_host"]: RULE}))
    warning = service.check("3837.ldn.domain.net")
    assert warning is not None
    assert warning.horizon_minutes == 15
    assert "1605" in warning.sentence()


def test_host_without_rule_gets_nothing():
    """Most hosts have no rule. They must get no warning, not a guess."""
    service = PeerWarningService(FakeRules({}))
    assert service.check("9217.sng.domain.net") is None


def test_warning_evidence_shows_sample_size():
    service = PeerWarningService(FakeRules({RULE["trigger_host"]: RULE}))
    warning = service.check("3837.ldn.domain.net")
    value = warning.as_evidence(datetime.now(timezone.utc)).value
    assert "17 past cases" in value
    assert "8.1x" in value
