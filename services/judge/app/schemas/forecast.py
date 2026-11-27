"""
Forecasts: what the forecasting service sends after every batch, for every
host it forecast. The judge holds each host's newest one and serves it to the
frontend (storing every forecast is a future feature), and ranks them into the
risk outlook. Verdicts still come only through /submit.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

Horizon = Literal["1h", "4h", "12h"]


class ForecastStep(BaseModel):
    time: datetime
    p10: float
    p50: float
    p90: float


class MetricForecast(BaseModel):
    metric: str = Field(min_length=1, max_length=64)
    # The breach line, where the pipeline defines one for this metric.
    threshold: float | None = None
    # How many 15-minute buckets in a row over the line make a breach; None without a line or from an older image.
    sustain: int | None = Field(default=None, ge=1)
    # Chance of a sustained breach within each horizon; None without a breach line.
    breach: dict[Horizon, float] | None = None
    # Since when the readings have been in a sustained breach of the line (the first bucket of the run),
    # as forecasting sees them; None when they are not. Absent from an older forecasting image.
    breached_since: AwareDatetime | None = None
    # How many of the last 16 readings are at or over the line, and where the chance comes from: "recurrence" when
    # forecasting's table of past bursts is the larger source, else "forecast". Display only; absent from an older
    # forecasting image, and for a metric without a line.
    recent_over: int | None = Field(default=None, ge=0)
    basis: Literal["forecast", "recurrence"] | None = None
    forecast: list[ForecastStep] = Field(max_length=1000)


class HostForecast(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    will_breach: bool
    # The host's highest breach chance at horizon_h, across its metrics.
    breach_score: float | None = Field(default=None, ge=0.0, le=1.0)
    breaching_metrics: list[str] = Field(default_factory=list)
    metrics: list[MetricForecast] = Field(max_length=100)


class ForecastBatch(BaseModel):
    """What the forecasting service POSTs after each batch."""

    source_id: str = Field(min_length=1, max_length=128)  # the batch (blob) it forecast from
    origin: datetime  # the newest bucket the forecast starts after
    horizon_h: int = Field(ge=1, le=48)  # the horizon will_breach and breach_score refer to
    flag_score: float = Field(ge=0.0, le=1.0)  # the breach chance will_breach starts at
    hosts: list[HostForecast] = Field(max_length=10000)
    # Hours of history behind these forecasts (28 days = 672 is full); absent from an older forecasting image.
    history_h: float | None = Field(default=None, ge=0.0)


class ForecastRecord(HostForecast):
    """One host's forecast from one batch, as held and as served."""

    id: uuid.UUID
    source_id: str
    origin: datetime
    horizon_h: int
    flag_score: float
    history_h: float | None = None
    created_at: datetime


class ForecastsAccepted(BaseModel):
    accepted: int


class OutlookRow(BaseModel):
    """One series the forecast gives at least the flag level of breaching within its horizon."""

    host: str
    metric: str
    # breaching: the readings are already over the line (breached_since). likely: the forecast says they will be.
    state: Literal["likely", "breaching"]
    chance: float
    threshold: float
    # The highest median inside the horizon; None when no step falls inside it.
    peak: float | None
    # When the forecast first reaches the line: by its median, else by its 90th
    # percentile ("upper", worded "as early as"); None when neither does in time.
    expected_at: datetime | None
    expected_basis: Literal["median", "upper"] | None
    breached_since: datetime | None = None
    # Forecasting's count of the last 16 readings over the line, and where the chance comes from (MetricForecast).
    recent_over: int | None = None
    basis: Literal["forecast", "recurrence"] | None = None
    origin: datetime
    # The warning behind it, when this series has one standing or has just been breached after one:
    # its episode and the data time of the first forecast alert.
    episode_id: uuid.UUID | None = None
    warned_at: datetime | None = None
    # The host's open, real incident, if it has one.
    incident_id: uuid.UUID | None
    simulated: bool


class Outlook(BaseModel):
    """GET /outlook: what is likely to breach within the horizon, soonest first."""

    as_of: datetime | None  # the newest origin among the forecasts held; None when none is
    received_at: datetime | None
    horizon_h: int | None
    flag_score: float | None
    hosts: int  # how many hosts have a forecast held
    history_h: float | None = None  # hours of history behind the newest forecast; None when not reported
    rows: list[OutlookRow]
