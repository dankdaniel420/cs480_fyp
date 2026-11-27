"""
Wiring. Routes declare what they need; this module decides where it comes
from, and tests override it in one place.
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.sources import MetricsSource, build_source


@lru_cache(maxsize=1)
def get_source() -> MetricsSource:
    return build_source()


SourceDep = Annotated[MetricsSource, Depends(get_source)]
