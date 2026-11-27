"""
The feedback rules themselves: how a note is normalised and when a submission
is a retry of the current revision rather than a new one.

Pure functions of their inputs — no storage, no transport, no configuration —
so the same rules are shared by the in-memory and Postgres repositories and can
be tested on their own.
"""

from app.schemas import FeedbackRecord


def normalize_note(note: str | None) -> str | None:
    """Trim a note; a blank note is the same as no note."""
    if note is None:
        return None
    trimmed = note.strip()
    return trimmed or None


def is_same_revision(
    current: FeedbackRecord | None,
    *,
    label: str,
    note: str | None,
    actor_id: str,
    basis: str = "operator",
) -> bool:
    """
    True when the submission is identical to the current revision.

    Identical means the same label, the same (already normalised) note, the
    same basis and the same actor. Such a retry is an idempotent success: no new revision, no
    history entry and no audit event. A changed actor, note or label is a new
    revision.
    """
    if current is None:
        return False
    return current.label == label and current.note == note and current.actor_id == actor_id and current.basis == basis
