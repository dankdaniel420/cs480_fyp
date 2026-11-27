"""SCRUM-196 response shapes: daily alert volume and false-alarm rate."""

from datetime import date

from pydantic import BaseModel


class AlertDayMetrics(BaseModel):
    date: date
    alerts: int
    labelled_real: int
    labelled_false: int
    labelled_coverage: int
    # false / (real + false) among labelled alerts; null when nothing is labelled.
    false_alarm_rate: float | None


class AlertMetricsResponse(BaseModel):
    host: str | None
    from_date: date
    to_date: date
    days: list[AlertDayMetrics]
