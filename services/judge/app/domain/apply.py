"""
SCRUM-195: pure logic for reviewing and applying a threshold suggestion.

Applying a single-host suggestion merges exactly one override into the policy
snapshot the suggestion was computed from, preserving the global threshold and
every other host's override. The reason uses the ticket's exact format. These
functions are transport-free; the versioned `PUT /policy` they feed belongs to
SCRUM-174.
"""

HostOverrides = dict[str, float]


def merge_host_override(host_overrides: HostOverrides, host: str, threshold: float) -> HostOverrides:
    """
    A new overrides map with `host` set to `threshold`, all other hosts kept.
    Returns a copy; the input is never mutated.
    """
    merged = dict(host_overrides)
    merged[host] = threshold
    return merged


def remove_host_override(host_overrides: HostOverrides, host: str) -> HostOverrides:
    """Removing an override restores the global fallback for that host."""
    return {key: value for key, value in host_overrides.items() if key != host}


def format_apply_reason(labels_used: int) -> str:
    """The exact reason text the ticket requires for an applied suggestion."""
    return f"operator feedback: {labels_used} labels"


def evidence_changed(suggestion_fingerprint: str | None, current_fingerprint: str | None) -> bool:
    """A relabel invalidates the evidence without bumping the policy version."""
    return suggestion_fingerprint != current_fingerprint
