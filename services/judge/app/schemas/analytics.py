"""Response shapes for management analytics: totals over a period, in alert time."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.judge import SourceService


class ResponseTotals(BaseModel):
    confirmed: int
    # Never confirmed: flags the judge was not sure about.
    unconfirmed: int
    labelled: int
    labelled_real: int
    labelled_false: int
    # Shares are null when their denominator is 0: never a made-up 0%.
    labelled_share: float | None
    false_alarm_share: float | None
    acknowledged: int
    median_ack_minutes: int | None
    closed_unowned: int
    open_unowned: int
    resolved_manual: int
    resolved_quiet: int
    median_resolve_minutes: int | None


class ResponseGroup(ResponseTotals):
    key: str


class SourceRow(BaseModel):
    key: SourceService
    confirmed: int
    labelled: int
    labelled_false: int
    labelled_real: int
    # Unlabelled confirmed alerts with a breach after them: inferred from the readings, never counted as labelled.
    breach_followed: int
    # Labels whose basis is `suggested` (the system's evidence, confirmed by a person).
    suggested: int


class ResponseWeek(ResponseTotals):
    from_date: date
    to_date: date
    by_source: list[SourceRow]


class ResponseReport(BaseModel):
    clock: Literal["alert"] = "alert"
    from_date: date
    to_date: date
    site: str | None
    host: str | None
    totals: ResponseTotals
    previous: ResponseTotals
    by_source: list[SourceRow]
    by_site: list[ResponseGroup]
    by_host: list[ResponseGroup]
    weeks: list[ResponseWeek]


class IncidentRow(BaseModel):
    id: UUID
    host: str
    site: str
    status: Literal["open", "resolved"]
    confirmed_at: datetime
    observed_at: datetime | None
    sources: list[SourceService]
    owner: str | None
    ack_minutes: int | None
    label: str | None
    resolution: Literal["quiet", "manual"] | None
    resolve_minutes: int | None


class PredictionTotals(BaseModel):
    """Breach episodes in a window, in data time. Shares and medians are null when they have nothing to divide."""

    breaches: int  # predicted + not_predicted
    # Breaches warned of beforehand, by forecasting or prediction (each counted once).
    predicted: int
    # Of `predicted`, those forecasting warned of: forecast warnings are the ones that can end with no breach.
    forecast_warned: int
    not_predicted: int
    predicted_share: float | None
    median_lead_minutes: int | None
    lead_60_plus: int
    lead_minutes_total: int
    no_breach: int
    # Of forecasting's warnings, the share with no breach: no_breach / (forecast_warned + no_breach).
    no_breach_share: float | None
    pending: int


class PredictionGroup(PredictionTotals):
    key: str


class PredictionWeek(PredictionTotals):
    from_date: date
    to_date: date


class LeadBin(BaseModel):
    bin: Literal["<1h", "1-2h", "2-3h", "3-4h", "4h+"]
    count: int


class ChanceBin(BaseModel):
    bin: Literal["50-69", "70-89", "90-100"]
    warnings: int
    breached: int


class Baseline(BaseModel):
    """What a fixed-line monitor would have done, in host-days (one host on one UTC day), so a replayed day counts once."""

    # Distinct (host, day of breach_at): each recorded breach is an alert that monitor would have sent, with no warning.
    breach_host_days: int
    # Distinct (host, day of observed_at) over real confirmed verdicts; null when no verdict carries an observed_at yet.
    alert_host_days: int | None


class FlaggedBy(BaseModel):
    """Of the window's breaches, how many this model had a real verdict for within an hour of the breach."""

    key: Literal["detection", "prediction"]
    breaches_flagged: int


class WarnedBy(BaseModel):
    """Of the window's breaches, how many this model warned of beforehand, and how far ahead (median, minutes)."""

    key: Literal["forecasting", "prediction"]
    breaches_warned: int
    median_lead_minutes: float | None


class PredictionReport(BaseModel):
    clock: Literal["data"] = "data"
    from_date: date
    to_date: date
    site: str | None
    host: str | None
    metric: str | None
    totals: PredictionTotals
    previous: PredictionTotals
    lead_histogram: list[LeadBin]
    # By the chance when the warning was first raised: there is no bin under the flag level.
    calibration: list[ChanceBin]
    by_metric: list[PredictionGroup]
    by_site: list[PredictionGroup]
    by_host: list[PredictionGroup]
    weeks: list[PredictionWeek]
    baseline: Baseline
    # Null when no real verdict carries an observed_at yet.
    flagged_by: list[FlaggedBy] | None
    # Each warning model's own share of the totals, which count a breach once whichever model warned of it.
    warned_by: list[WarnedBy]
