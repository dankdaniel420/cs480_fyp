"""The fallback must always return a usable RCA, and never invent a cause."""

import pytest
from app.schemas import AgentContribution
from app.summary import build_template, pick_cause, pick_confidence, validate


def test_builds_rca_without_llm(alert, evidence):
    rca = build_template(alert, evidence, [AgentContribution(agent="t", evidence_ids=["metric-1"])])
    assert rca.source == "template"
    assert rca.alert_id == alert.alert_id
    assert rca.suggested_action


def test_fallback_summary_passes_the_validator(alert, evidence):
    """Built from evidence, so it is cited by construction."""
    rca = build_template(alert, evidence, [])
    assert validate(rca.summary, rca.evidence).valid


def test_cause_comes_from_the_fixed_list(alert, evidence):
    rca = build_template(alert, evidence, [])
    assert rca.likely_cause in {
        "cpu_saturation",
        "memory_pressure",
        "disk_io",
        "scheduled_job",
        "application_error",
        "unknown",
    }


def test_unknown_cause_when_no_metric_evidence(alert):
    assert pick_cause([]) == "unknown"


def test_no_evidence_still_returns_an_rca(alert):
    """An engineer must get something even when every source came back empty."""
    rca = build_template(alert, [], [])
    assert rca.likely_cause == "unknown"
    assert "no supporting evidence" in rca.summary


def test_single_evidence_item_is_low_confidence(alert, evidence):
    rca = build_template(alert, evidence[:1], [])
    assert rca.confidence == "low"


def test_scheduled_job_is_low_confidence(evidence):
    assert pick_confidence(evidence, "scheduled_job") == "low"


def test_the_template_reads_as_a_headline_and_findings(alert, evidence):
    rca = build_template(alert, evidence, [])
    headline, *findings = rca.summary.splitlines()
    assert headline.startswith("CPU saturation on 4595:")
    assert findings == ["- Prediction scored 0.91, at or above the 0.80 confirm threshold [model-1]."]
    assert rca.suggested_action.endswith("on 4595, and shed or move load if you can.")


def test_no_breaching_metric_says_so(alert, evidence):
    rca = build_template(alert, evidence[1:], [])
    assert "no metric is past its alarm line" in rca.summary.splitlines()[0]


# The 0236.zur batch-load injection of 2026-11-11: TranAD named the I/O queue,
# but the RCA headlined memory because swap sat over a fixed line.
DETECTION_DETAIL = (
    "Detection scored 0.98, at or above the 0.80 confirm threshold. TranAD scored the 2026-05-28 22:45 UTC "
    "bucket at 40.8x this host's alarm line. Behind it: Avg Queue 48.34 (36% of the score); "
    "Req/S 2624 (31% of the score); LoadAvg 42.35 (21% of the score)."
)


def _detection(alert, *metrics):
    from app.schemas import Evidence

    model = Evidence(
        id="model-1", type="model", reference="detection.score", observed_at=alert.detected_at, value=DETECTION_DETAIL
    )
    return [*metrics, model]


def test_cause_follows_the_metric_the_detector_named_first(alert):
    assert pick_cause(_detection(alert)) == "disk_io"


def test_detector_named_metric_beats_a_breaching_metric(alert, evidence):
    """CPU over its line is a symptom here; the flag itself was driven by the queue."""
    assert pick_cause(_detection(alert, evidence[0])) == "disk_io"


def test_headline_names_what_drove_the_flag_when_no_metric_matches(alert):
    rca = build_template(alert, _detection(alert), [])
    headline = rca.summary.splitlines()[0]
    assert headline == "Disk I/O pressure on 4595: Avg Queue led the detection flag [model-1]."
    assert rca.suggested_action.startswith("Check disk queue and latency on 4595")
    assert validate(rca.summary, rca.evidence).valid


def test_a_model_naming_no_known_metric_leaves_the_cause_to_the_metrics(alert, evidence):
    """MoE names experts ("cpu, swap"), not columns: the metric evidence decides."""
    assert pick_cause(evidence) == "cpu_saturation"


# Detection's detail for each demo scenario (services/incoming/injection.py), as the
# committed TranAD wrote it when the scenario was replayed offline on the real export.
SCENARIO_DETAILS = {
    "cpu_saturation": "Behind it: LoadAvg 73.38 (95% of the score).",
    "disk_io": "Behind it: BandwPct 49.2 (68% of the score); Req/S 160.3 (16% of the score); Write/S 10170 (6% of the score).",
    "memory_pressure": "Behind it: pgSwapOutGB rose 72 (90% of the score); memUsedPct 46.67 (6% of the score).",
}


@pytest.mark.parametrize("cause", SCENARIO_DETAILS)
def test_each_demo_scenario_is_explained_as_its_own_cause(alert, cause):
    """batch-load -> CPU, io-contention -> disk I/O, memory-pressure -> memory, from detection's detail alone."""
    from app.schemas import Evidence

    detail = f"TranAD scored the 2026-05-01 23:00 UTC bucket at 26.7x this host's alarm line. {SCENARIO_DETAILS[cause]}"
    model = Evidence(id="model-1", type="model", reference="detection.score", observed_at=alert.detected_at, value=detail)
    rca = build_template(alert, [model], [])
    assert rca.likely_cause == cause
    assert validate(rca.summary, rca.evidence).valid
