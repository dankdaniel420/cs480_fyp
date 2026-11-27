"""
Gateway: the single origin the browser talks to. Owns /auth and /admin, and
serves the built React bundle so the frontend and API never need CORS.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app import config, security
from app.db import SessionLocal
from app.models import User
from app.routers.admin import router as admin_router
from app.routers.auth import router as auth_router
from app.routers.me import router as me_router
from app.routers.proxy import (
    data_router,
    demo_router,
    judge_router,
    judge_writes,
    monitoring_router,
    monitoring_writes,
    rca_router,
    rca_writes,
)

# services/gateway/dist, populated by the Docker build's node stage; a
# sibling of the app/ package, not inside it.
DIST_DIR = Path(__file__).resolve().parent.parent / "dist"


def _seed_bootstrap_admin() -> None:
    if not (config.BOOTSTRAP_ADMIN_USER and config.BOOTSTRAP_ADMIN_PASSWORD):
        return
    db = SessionLocal()
    try:
        # Only ever seed onto an empty table: a stale bootstrap password sitting
        # in the compose file must never overwrite a real admin's password.
        if db.scalar(select(User).limit(1)) is not None:
            return
        # Not forced to change on first login: change-password is a voluntary,
        # always-available feature (account menu), not a required gate.
        db.add(
            User(
                username=config.BOOTSTRAP_ADMIN_USER,
                name="Administrator",
                role="admin",
                password_hash=security.hash_password(config.BOOTSTRAP_ADMIN_PASSWORD),
            )
        )
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    _seed_bootstrap_admin()
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(me_router)
app.include_router(admin_router)
app.include_router(judge_writes)
app.include_router(judge_router)
app.include_router(data_router)
app.include_router(rca_writes)
app.include_router(rca_router)
app.include_router(monitoring_writes)
app.include_router(monitoring_router)
if config.DEMO_MODE:
    app.include_router(demo_router)


class HashedAssets(StaticFiles):
    """/assets files are content-hashed by Vite, so a URL never changes meaning."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return resp


# Static bundle mounted last so it can never shadow the API routes above.
if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", HashedAssets(directory=DIST_DIR / "assets"), name="assets")

# index.html names the current hashed bundle. A browser that cached it across a
# redeploy would request a bundle the new image no longer has: blank page.
NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    # SPA fallback for react-router deep links (e.g. a hard refresh on
    # /dashboard). Not StaticFiles(html=True): that mode 404s on a miss instead
    # of handing the route to the client-side router.
    # Files Vite copies from apps/public sit at the build root (favicon.svg,
    # apple-touch-icon.png): serve those as themselves, never outside dist.
    root = DIST_DIR.resolve()
    target = (DIST_DIR / path).resolve()
    index = root / "index.html"
    if path and target.is_file() and target.is_relative_to(root) and target != index:
        return FileResponse(target)
    return FileResponse(index, headers=NO_CACHE)
