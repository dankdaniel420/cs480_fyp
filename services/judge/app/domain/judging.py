"""
The judging rule itself: given a signal, decide whether an ops engineer should
act on it. Pure functions of their inputs, so the rule can be tested and
replaced without touching transport, storage or configuration.
"""

import uuid
from datetime import datetime, timezone

from app.schemas import JudgeResult, SubmitRequest, Verdict

# Every batch the demo incident injector writes has this in its blob name, and
# detection, prediction and forecasting pass that name on as source_id.
INJECT_MARKER = "inject-"


class ThresholdJudge:
    """
    ponytail: one score threshold, not a model. Detection and prediction do not
    emit calibrated scores yet; when they do, swap this class for the real
    judge — the endpoints only depend on `decide`.

    It never calls a signal a false positive: that is the user's call, made
    after looking at it. Below the confirm line a signal is inconclusive, left
    for a person to decide.
    """

    def __init__(self, confirm_at: float) -> None:
        self._confirm_at = confirm_at

    def decide(self, submission: SubmitRequest) -> JudgeResult:
        verdict, reason = self._classify(submission)
        return JudgeResult(
            id=uuid.uuid4(),
            host=submission.host,
            verdict=verdict,
            reason=reason,
            confidence=self._confidence(submission.score),
            score=submission.score,
            source_service=submission.source_service,
            source_id=submission.source_id,
            created_at=datetime.now(timezone.utc),
            simulated=INJECT_MARKER in submission.source_id,
            observed_at=submission.observed_at,
        )

    def _classify(self, submission: SubmitRequest) -> tuple[Verdict, str]:
        score, source = submission.score, submission.source_service
        if score >= self._confirm_at:
            verdict: Verdict = "confirmed"
            reason = f"{source} scored {score:.2f}, at or above the {self._confirm_at:.2f} confirm threshold"
        else:
            verdict = "inconclusive"
            reason = f"{source} scored {score:.2f}, below the {self._confirm_at:.2f} confirm threshold - needs a human look"
        if submission.detail:
            reason = f"{reason}. {submission.detail}"
        return verdict, reason

    @staticmethod
    def _confidence(score: float) -> float:
        # Distance from the nearer end of the scale: a 0.05 or a 0.95 is a
        # confident call, a score sitting on a threshold is not.
        return round(max(score, 1.0 - score), 2)
