from app.domain.judging import ThresholdJudge
from app.schemas import SubmitRequest

judge = ThresholdJudge(confirm_at=0.8)


def submission(score: float, **overrides) -> SubmitRequest:
    return SubmitRequest(
        host="srv-ldn-014",
        source_service="detection",
        source_id="det-9001",
        score=score,
        **overrides,
    )


def test_score_picks_the_verdict():
    assert judge.decide(submission(0.8)).verdict == "confirmed"
    assert judge.decide(submission(0.79)).verdict == "inconclusive"
    # Never a false positive: a low score is still left for a person to decide.
    assert judge.decide(submission(0.01)).verdict == "inconclusive"


def test_confidence_measures_distance_from_the_middle():
    assert judge.decide(submission(0.95)).confidence == 0.95
    assert judge.decide(submission(0.05)).confidence == 0.95
    assert judge.decide(submission(0.5)).confidence == 0.5


def test_reason_explains_the_call_and_keeps_the_detail():
    result = judge.decide(submission(0.93, detail="Sustained CPU saturation."))

    assert "0.93" in result.reason and "0.80" in result.reason
    assert result.reason.endswith("Sustained CPU saturation.")


def test_a_flag_from_an_injected_batch_is_simulated():
    injected = SubmitRequest(
        host="srv-1", source_service="prediction", source_id="20261108T101500Z/inject-3f2a.csv:srv-1", score=0.9
    )
    assert judge.decide(injected).simulated
    assert not judge.decide(submission(0.9)).simulated
