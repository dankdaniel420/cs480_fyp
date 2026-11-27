"""
Pure policy rules for SCRUM-193: validating per-host confirmation-threshold
overrides and resolving which threshold applies to a host.

The judge's rule is one global threshold. A policy may override it per host;
an absent or empty override map preserves global behaviour. These functions are
transport-free so the versioned policy store (SCRUM-174) and `/submit` can both
reuse them unchanged.
"""

import math

HostOverrides = dict[str, float]


def validate_host_overrides(overrides: dict | None) -> HostOverrides:
    """
    Validate and normalise a host-overrides map.

    Every key must be a non-empty host id and every value a finite number
    strictly between 0 and 1. NaN, infinity, booleans, strings and other
    coercions are rejected rather than silently accepted.
    """
    if overrides is None:
        return {}
    if not isinstance(overrides, dict):
        raise ValueError("host_overrides must be a mapping of host id to threshold")

    validated: HostOverrides = {}
    for host, threshold in overrides.items():
        if not isinstance(host, str) or not host:
            raise ValueError("host_overrides keys must be non-empty host ids")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            raise ValueError(f"host override for {host!r} must be a number, not {type(threshold).__name__}")
        value = float(threshold)
        if not math.isfinite(value):
            raise ValueError(f"host override for {host!r} must be finite")
        if not 0.0 < value < 1.0:
            raise ValueError(f"host override for {host!r} must be strictly between 0 and 1")
        validated[host] = value
    return validated


def resolve_threshold(global_threshold: float, overrides: HostOverrides, host: str) -> float:
    """
    The confirmation threshold that applies to `host`: its override when the
    policy carries one, otherwise the global threshold. The caller supplies
    `overrides` already validated by `validate_host_overrides`.
    """
    return overrides.get(host, global_threshold)
