"""Repository selection: Postgres when configured, memory otherwise."""

import logging

from app.config import settings
from app.repositories.base import JudgeResultRepository
from app.repositories.memory import InMemoryJudgeResultRepository
from app.repositories.postgres import PostgresJudgeResultRepository

logger = logging.getLogger(__name__)

__all__ = [
    "InMemoryJudgeResultRepository",
    "JudgeResultRepository",
    "PostgresJudgeResultRepository",
    "build_repository",
]


def build_repository() -> JudgeResultRepository:
    if settings.database_url:
        logger.info("Storing verdicts in Postgres")
        return PostgresJudgeResultRepository()
    logger.warning("DATABASE_URL is not set - verdicts will be lost on restart")
    return InMemoryJudgeResultRepository()
