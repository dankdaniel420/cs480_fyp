from fastapi import APIRouter

from app.api.routes import demo, health, hosts, metrics

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(hosts.router)
api_router.include_router(metrics.router)
api_router.include_router(demo.router)

__all__ = ["api_router"]
