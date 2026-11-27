from fastapi import APIRouter

from app.api.routes import (
    analytics,
    demo,
    episodes,
    feedback,
    forecasts,
    handover,
    health,
    incidents,
    labels,
    metrics,
    policy,
    verdicts,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(verdicts.router)
api_router.include_router(incidents.router)
api_router.include_router(feedback.router)
api_router.include_router(labels.router)
api_router.include_router(policy.router)
api_router.include_router(metrics.router)
api_router.include_router(analytics.router)
api_router.include_router(handover.router)
api_router.include_router(forecasts.router)
api_router.include_router(episodes.router)
api_router.include_router(demo.router)

__all__ = ["api_router"]
