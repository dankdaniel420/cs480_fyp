from fastapi import APIRouter

from app.api.deps import SourceDep

router = APIRouter(tags=["demo"])


@router.post("/demo/reset", summary="Show the real readings again: hide demo injections and re-read the feed")
def demo_reset(source: SourceDep) -> dict:
    return {"hidden": source.reset()}
