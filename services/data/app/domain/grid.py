"""Host naming — the vocabulary the pipeline uses."""


def site_of(host: str) -> str:
    """ "4595.ldn.domain.net" -> "ldn", the same split the ML ingest performs."""
    parts = host.split(".")
    return parts[1] if len(parts) > 1 else "unknown"
