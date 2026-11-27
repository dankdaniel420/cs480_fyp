"""The offline rule finder keeps a rule only when it holds on both halves of the data."""

import json

import numpy as np
import pandas as pd
from app import peer_rules

LEADER, FOLLOWER, LONER = "1.ldn.domain.net", "2.ldn.domain.net", "3.stm.domain.net"


def _write_csv(path, *, breaching: bool = True) -> str:
    """1.ldn breaches alone every 10th bucket and 2.ldn follows one bucket later."""
    rows = 1000
    cpu = {host: np.full(rows, 50.0) for host in (LEADER, FOLLOWER, LONER)}
    if breaching:
        cpu[LEADER][::10] = 95.0
        cpu[FOLLOWER][1::10] = 95.0
        cpu[LONER][::20] = 95.0  # testable, but alone at its site
    times = pd.date_range("2026-01-01", periods=rows, freq="15min", tz="UTC")
    frame = pd.DataFrame({"_time": times.strftime("%Y-%m-%dT%H:%M:%SZ")})
    for host, values in cpu.items():
        frame[f"Avg_CPU: {host}"] = values
    frame.to_csv(path, index=False)
    return str(path)


def test_only_the_host_that_leads_gets_a_rule(tmp_path, capsys):
    out = tmp_path / "rules.json"
    assert peer_rules.main([_write_csv(tmp_path / "t.csv"), "--out", str(out)]) == 0

    rules = json.loads(out.read_text())["rules"]
    assert [(r["trigger_host"], r["peers"], r["horizon_minutes"]) for r in rules] == [(LEADER, [FOLLOWER], 15)]
    assert rules[0]["test_rate"] == 1.0
    printed = capsys.readouterr().out
    assert "NO RULE" in printed and "2.ldn" in printed and "3.stm" in printed


def test_dry_run_writes_nothing(tmp_path):
    out = tmp_path / "rules.json"
    peer_rules.main([_write_csv(tmp_path / "t.csv"), "--out", str(out), "--dry-run"])
    assert not out.exists()


def test_no_breaches_writes_an_empty_rules_file(tmp_path, capsys):
    out = tmp_path / "rules.json"
    peer_rules.main([_write_csv(tmp_path / "t.csv", breaching=False), "--out", str(out)])
    assert json.loads(out.read_text())["rules"] == []
    assert "No rules held up" in capsys.readouterr().out
