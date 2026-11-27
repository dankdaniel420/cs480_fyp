"""The one LLM call: whatever the model replies, the writer returns a clean draft or None."""

from types import SimpleNamespace

import pytest
from app.summary import SummaryWriter


class FakeLLM:
    """Stands in for the OpenAI client: replies with `content`, or raises it."""

    def __init__(self, content):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._content = content

    def _create(self, **_):
        if isinstance(self._content, Exception):
            raise self._content
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))])


REPLY = (
    '{"headline": "CPU on 4595 is at 96% [metric-1].", "findings": ["Prediction flagged it at 0.91 [model-1]."], '
    '"likely_cause": "cpu_saturation", "suggested_action": "Shed load."}'
)


@pytest.mark.parametrize(
    "content",
    [
        REPLY,
        f"```json\n{REPLY}\n```",  # small models fence it despite the prompt
        f"Sure! Here it is: {REPLY} Hope that helps.",  # or wrap it in prose
    ],
)
def test_a_usable_reply_becomes_a_draft(evidence, content):
    draft = SummaryWriter(FakeLLM(content)).write("h", evidence)
    # Stored as the headline, then one "- " line per finding.
    assert draft.summary == "CPU on 4595 is at 96% [metric-1].\n- Prediction flagged it at 0.91 [model-1]."
    assert draft.likely_cause == "cpu_saturation"
    assert draft.suggested_action == "Shed load."


def test_a_cause_outside_the_list_becomes_unknown(evidence):
    reply = REPLY.replace("cpu_saturation", "cosmic_rays")
    assert SummaryWriter(FakeLLM(reply)).write("h", evidence).likely_cause == "unknown"


@pytest.mark.parametrize(
    "content",
    [
        "",
        "no json at all",
        "{not json}",
        '{"headline": "", "findings": [], "likely_cause": "unknown", "suggested_action": "x"}',
        '{"headline": "x [metric-1].", "likely_cause": "unknown"}',
        RuntimeError("model down"),
    ],
)
def test_an_unusable_reply_or_a_failure_gives_no_draft(evidence, content):
    assert SummaryWriter(FakeLLM(content)).write("h", evidence) is None


def test_no_evidence_skips_the_call():
    assert SummaryWriter(FakeLLM(RuntimeError("must not be called"))).write("h", []) is None


def test_the_client_is_built_once_on_first_use():
    writer = SummaryWriter()
    assert writer._get_client() is writer._get_client()


def test_findings_are_optional_and_capped_at_four(evidence):
    rest = '"likely_cause": "unknown", "suggested_action": "x"}'
    many = '{"headline": "H [metric-1].", "findings": ["a", "b", "c", "d", "e", ""], ' + rest
    assert SummaryWriter(FakeLLM(many)).write("h", evidence).summary.count("\n- ") == 4
    none = '{"headline": "H [metric-1].", "findings": "not a list", ' + rest
    assert SummaryWriter(FakeLLM(none)).write("h", evidence).summary == "H [metric-1]."
