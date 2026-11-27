"""The orchestrator uses the LLM draft only when every sentence cites evidence."""

import httpx
import pytest
from app.evidence import ModelTools, PeerWarningService
from app.pipeline import Orchestrator
from app.summary import Draft


class FixedWriter:
    name = "summary_writer"

    def __init__(self, draft):
        self._draft = draft

    def write(self, host, evidence):
        return self._draft


class NoRules:
    def for_host(self, host):
        return None


def orchestrator(draft) -> Orchestrator:
    no_metrics = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"points": []})))
    return Orchestrator(
        model_tools=ModelTools(no_metrics),
        peer_service=PeerWarningService(NoRules()),
        summary_writer=FixedWriter(draft),
    )


@pytest.fixture(autouse=True)
def llm_on(monkeypatch):
    monkeypatch.setattr("app.pipeline.llm_enabled", lambda: True)


def test_a_cited_draft_is_used(alert):
    draft = Draft(summary="Flagged by prediction [model-1].", likely_cause="scheduled_job", suggested_action="Check the batch.")
    rca = orchestrator(draft).investigate(alert)
    assert rca.source == "llm"
    assert rca.summary == "Flagged by prediction."  # tags stripped for the reader
    assert rca.likely_cause == "scheduled_job"
    assert rca.agent_contributions[-1].agent == "summary_writer"


@pytest.mark.parametrize(
    "draft",
    [
        Draft(summary="Something happened.", likely_cause="unknown", suggested_action="x"),
        Draft(summary="Disk failed [metric-9].", likely_cause="disk_io", suggested_action="x"),
        None,
    ],
)
def test_an_uncited_or_missing_draft_falls_back_to_the_template(alert, draft):
    rca = orchestrator(draft).investigate(alert)
    assert rca.source == "template"
    assert all(c.agent != "summary_writer" for c in rca.agent_contributions)


def test_the_template_summary_is_shown_without_its_tags(alert):
    rca = orchestrator(None).investigate(alert)
    assert rca.source == "template"
    assert "[model-1]" not in rca.summary


def test_no_log_evidence_is_gathered(alert):
    rca = orchestrator(None).investigate(alert)
    assert {item.type for item in rca.evidence} == {"model"}
    assert not any(item.mocked for item in rca.evidence)
