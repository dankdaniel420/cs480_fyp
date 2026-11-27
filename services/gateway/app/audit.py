"""
The audit trail: every write through the gateway (succeeded, denied or failed),
every 403, and every user-admin change. Rows go to `audit_events`, which a
trigger keeps append-only, and each one is mirrored as a JSON line on stdout
(Log Analytics in Azure), so someone with database access alone can't erase
history without leaving a trace somewhere else.

Never pass passwords, tokens or cookies in `detail`.
"""

import json
import os
import time
import uuid

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditEvent

REQUEST_ID_HEADER = "X-Request-ID"


def _generate_uuid7():
    # 1. Get Unix timestamp in milliseconds (48 bits)
    timestamp_ms = int(time.time() * 1000)

    # 2. Generate 74 bits of randomness
    rand_bytes = os.urandom(10)

    # 3. Construct the 128-bit integer with version (7) and variant (2) bits
    # Timestamp takes the most significant 48 bits
    uuid_int = (timestamp_ms & 0xFFFFFFFFFFFF) << 80

    # Add version 7 info into bits 48-51
    uuid_int |= 7 << 76

    # Add 12 bits of randomness from the first two bytes
    uuid_int |= ((rand_bytes[0] << 8) | rand_bytes[1] & 0x0FFF) << 64

    # Add variant bits (binary 10xx) into bits 64-65
    uuid_int |= 0x2 << 62

    # Fill the remaining 62 bits with randomness
    remaining_rand = int.from_bytes(rand_bytes[2:], byteorder="big") & 0x3FFFFFFFFFFFFFFF
    uuid_int |= remaining_rand

    return uuid.UUID(int=uuid_int)


def request_id(request: Request) -> str:
    """The caller's X-Request-ID, or one minted once per request and reused."""
    if not hasattr(request.state, "request_id"):
        request.state.request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
    return request.state.request_id


def record(
    db: Session,
    request: Request,
    *,
    action: str,
    outcome: str,
    actor: dict,
    target_type: str | None = None,
    target_id: str | None = None,
    detail: dict | None = None,
) -> None:
    """
    Add the event and commit, together with whatever else the session holds,
    so a user-admin change and its audit row land or fail as one. `actor` is
    the verified token claims; role is as of the action.
    """
    actor_id, username, role = uuid.UUID(actor["sub"]), actor.get("username"), actor.get("role")
    event = AuditEvent(
        id=_generate_uuid7(),
        request_id=request_id(request),
        actor_id=actor_id,
        actor_username=username,
        actor_role=role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        detail=detail or {},
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    db.add(event)
    db.commit()
    line = {
        "audit": True,
        "id": str(event.id),
        "request_id": event.request_id,
        "actor_id": str(actor_id),
        "actor_username": username,
        "actor_role": role,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "outcome": outcome,
        "detail": event.detail,
    }
    print(json.dumps(line, default=str), flush=True)
