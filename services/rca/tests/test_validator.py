"""The validator is what stops an uncited RCA reaching an engineer."""

from app.summary import strip_citations, validate


def test_every_sentence_cited_passes(evidence):
    summary = "CPU was above threshold [metric-1]. Prediction flagged it [model-1]."
    result = validate(summary, evidence)
    assert result.valid
    assert result.coverage == 1.0


def test_uncited_sentence_fails(evidence):
    summary = "CPU was above threshold [metric-1]. The database was probably slow."
    result = validate(summary, evidence)
    assert not result.valid
    assert result.coverage == 0.5
    assert "sentence 2 cites nothing" in result.reason


def test_citation_to_missing_evidence_fails(evidence):
    summary = "Disk was saturated [metric-9]."
    result = validate(summary, evidence)
    assert not result.valid
    assert "metric-9" in result.reason


def test_no_evidence_fails(evidence):
    assert not validate("Something happened [metric-1].", []).valid


def test_empty_summary_fails(evidence):
    assert not validate("   ", evidence).valid


def test_strip_citations_leaves_readable_text():
    summary = "CPU was high [metric-1]. Prediction flagged it [model-1]."
    assert strip_citations(summary) == "CPU was high. Prediction flagged it."


def test_a_headline_and_findings_are_each_checked(evidence):
    good = "CPU on 4595 is at 96% [metric-1].\n- Prediction flagged it [model-1]."
    assert validate(good, evidence).valid
    uncited = "CPU on 4595 is at 96% [metric-1].\n- It is probably a runaway job."
    assert "sentence 2 cites nothing" in validate(uncited, evidence).reason


def test_strip_citations_keeps_the_lines():
    assert strip_citations("Headline [metric-1].\n- A finding [model-1].") == "Headline.\n- A finding."
