from fastapi import APIRouter

from app.api.deps import SourceDep
from app.domain.grid import site_of
from app.schemas import LatestReading

router = APIRouter(tags=["metrics"])


@router.get(
    "/metrics/latest",
    response_model=list[LatestReading],
    summary="The newest bucket for every host",
)
def latest(source: SourceDep) -> list[LatestReading]:
    return [
        LatestReading(host=host, site=site_of(host), time=bucket, values=values) for host, bucket, values in source.latest()
    ]
