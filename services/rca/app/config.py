"""
Settings, read from the environment once at startup and checked immediately.
A bad setting should stop the container at boot, not cause wrong RCAs later.
"""

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    log_level: str
    database_url: str | None
    max_page_size: int

    # Where alerts and metrics come from. The judge is read, never written.
    judge_url: str
    judge_poll_seconds: int  # 0 turns polling off; POST /investigate still works
    data_url: str
    http_timeout_seconds: float

    # The model that writes the summary. Any OpenAI-compatible endpoint:
    # Ollama on your machine, OpenAI, Groq, OpenRouter, vLLM. Unset means the
    # service always uses the template path, which is a working service.
    llm_base_url: str | None
    llm_api_key: str
    llm_model: str
    llm_timeout_seconds: float

    # Peer rules: where the fitted rules file lives.
    rules_path: str

    # Grouping: breaches at the same site within this window are one incident.
    incident_group_minutes: int

    # The gateway's public keys by kid, to verify the user on rating writes.
    jwt_public_keys: dict[str, str]


def load_settings() -> Settings:
    settings = Settings(
        service_name="rca",
        environment=os.environ.get("ENV", "local"),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
        # Unset keeps RCAs in memory, which is what the tests use.
        database_url=os.environ.get("DATABASE_URL"),
        max_page_size=int(os.environ.get("RCA_MAX_PAGE_SIZE", "500")),
        judge_url=os.environ.get("JUDGE_URL", "http://judge:8000"),
        judge_poll_seconds=int(os.environ.get("RCA_POLL_SECONDS", "60")),
        data_url=os.environ.get("DATA_URL", "http://data:8000"),
        http_timeout_seconds=float(os.environ.get("RCA_HTTP_TIMEOUT", "10")),
        llm_base_url=os.environ.get("LLM_BASE_URL"),
        # Local servers ignore the key but the client insists on one.
        llm_api_key=os.environ.get("LLM_API_KEY", "not-needed"),
        llm_model=os.environ.get("LLM_MODEL", "qwen2.5:3b-instruct"),
        # A small local model on CPU is slow. 30s is not enough.
        llm_timeout_seconds=float(os.environ.get("RCA_LLM_TIMEOUT", "120")),
        rules_path=os.environ.get("RCA_RULES_PATH", "data/peer_rules.json"),
        incident_group_minutes=int(os.environ.get("RCA_GROUP_MINUTES", "15")),
        # Empty in local means every token is refused: rating writes fail closed.
        jwt_public_keys=json.loads(os.environ.get("JWT_PUBLIC_KEYS", "{}")),
    )
    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    if settings.max_page_size < 1:
        raise RuntimeError("RCA_MAX_PAGE_SIZE must be at least 1")
    if settings.http_timeout_seconds <= 0:
        raise RuntimeError("RCA_HTTP_TIMEOUT must be positive")
    if settings.llm_timeout_seconds <= 0:
        raise RuntimeError("RCA_LLM_TIMEOUT must be positive")
    if settings.judge_poll_seconds < 0:
        raise RuntimeError("RCA_POLL_SECONDS cannot be negative")
    if settings.incident_group_minutes < 0:
        raise RuntimeError("RCA_GROUP_MINUTES cannot be negative")
    if settings.environment != "local" and not settings.jwt_public_keys:
        raise RuntimeError("JWT_PUBLIC_KEYS must hold at least one key outside ENV=local")
    if settings.llm_base_url and not settings.llm_model:
        raise RuntimeError("LLM_BASE_URL is set, so LLM_MODEL must be set too")


settings = load_settings()


def llm_enabled() -> bool:
    return bool(settings.llm_base_url)
