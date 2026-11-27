"""Request and response models — the service's public contract."""

from datetime import datetime

from pydantic import BaseModel

# The UBS metric set, straight from gradient_boosted_risk.config: 11 base
# metrics plus the derived utilisation percentage.
METRIC_KEYS: tuple[str, ...] = (
    "Avg_CPU",
    "LoadAvg",
    "memUsedGB",
    "memFreeGB",
    "memTotalGB",
    "memUsedPct",
    "pgSwapOutGB",
    "Avg Queue",
    "Avg Wait",
    "Req/S",
    "Write/S",
    "BandwPct",
)


class Host(BaseModel):
    host: str
    site: str
    last_seen: datetime


class HostMetrics(BaseModel):
    host: str
    site: str
    metrics: list[str]
    # One dict per bucket: {"_time": ..., "Avg_CPU": ..., ...}, the tidy panel
    # row shape the ML pipeline and the dashboard chart both use.
    points: list[dict]
    # The host's oldest bucket still in memory: a window that ends before it is no longer kept.
    retained_since: datetime | None = None


class LatestReading(BaseModel):
    host: str
    site: str
    time: datetime
    values: dict[str, float]


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    """Documented so the OpenAPI schema shows what a failure looks like."""

    error: ErrorDetail
