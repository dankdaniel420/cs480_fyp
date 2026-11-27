"""
Breach episodes: one (host, metric) story, a forecast warning, a breach seen in the readings, or both.
Every time is data time (the readings'), never the wall clock.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.forecast import MetricForecast

# pending: warned, no breach yet. predicted: warned before the breach. not_predicted: a breach with no earlier
# warning. no_breach: a warning whose horizon passed with no breach (the forecast's false alarm).
Outcome = Literal["pending", "predicted", "not_predicted", "no_breach"]


class Episode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    host: str
    metric: str
    outcome: Outcome
    horizon_h: int
    threshold: float | None = None
    # The first batch in the episode whose chance at the horizon reached the flag level, before any breach.
    predicted_at: datetime | None = None
    predicted_chance: float | None = None
    peak_chance: float | None = None
    last_flagged_at: datetime | None = None
    # The source_id of the batch that opened the warning: joins to its forecasting verdict.
    source_id: str | None = None
    # The first bucket of the sustained run over the line.
    breach_at: datetime | None = None
    # breach_at - predicted_at in whole minutes; set only when outcome is predicted.
    lead_minutes: int | None = None
    # The forecast of the batch that opened the warning; held on the episode, served only by GET /episodes/{id}.
    warning_forecast: MetricForecast | None = None
    created_at: datetime
    updated_at: datetime


class EpisodeOut(Episode):
    """As served: with the forecast alert the episode's warning raised, when it raised one."""

    forecast_verdict_id: uuid.UUID | None = None
    forecast_incident_id: uuid.UUID | None = None


class EpisodeDetail(EpisodeOut):
    """GET /episodes/{id}: the list's row plus `warning_forecast`, as it stood when the warning was raised."""


class MetricLeadTime(BaseModel):
    metric: str
    breaches: int
    predicted: int
    median_lead_minutes: int | None
    no_breach: int


class LeadTimeSummary(BaseModel):
    """GET /metrics/lead-time: did the forecast see the breaches coming, over every episode on record."""

    breaches: int  # predicted + not_predicted
    predicted: int
    not_predicted: int
    predicted_share: float | None  # None without a breach: no rate from nothing
    median_lead_minutes: int | None
    no_breach: int
    pending: int
    by_metric: list[MetricLeadTime]
