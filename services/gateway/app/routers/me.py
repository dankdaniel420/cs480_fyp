"""
Self-service: a signed-in user's own profile, preferences, sessions and inbox.

Every route needs only a valid session, never a permission, and acts only on
the token's own `sub`. No route takes a user id, so there is no way to reach
someone else's settings; a session or notification id that isn't yours is a
404, the same as one that doesn't exist.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import audit, security
from app.db import get_db
from app.models import LoginAttempt, Notification, RefreshToken, User, UserPreferences
from app.permissions import permissions_for
from app.preferences import NotificationPrefs, allowed_events, effective, timezones
from app.schemas import (
    NotificationOut,
    PreferencesOut,
    PreferencesUpdate,
    ProfileOut,
    SessionOut,
    UnreadCount,
)

router = APIRouter(prefix="/me", tags=["me"])


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


@router.get("/profile", response_model=ProfileOut)
def profile(user: User = Depends(security.current_db_user), db: Session = Depends(get_db)) -> ProfileOut:
    # The newest successful sign-in is the one that started this session; the
    # one before it is what "last sign-in" means to the user.
    last_sign_in = db.scalar(
        select(LoginAttempt.created_at)
        .where(LoginAttempt.username == user.username, LoginAttempt.succeeded)
        .order_by(LoginAttempt.created_at.desc())
        .offset(1)
        .limit(1)
    )
    return ProfileOut(
        username=user.username,
        name=user.name,
        email=user.email,
        role=user.role,
        permissions=sorted(permissions_for(user.role)),
        last_sign_in_at=last_sign_in,
    )


def _preferences_out(user: User, row: UserPreferences | None) -> PreferencesOut:
    current = effective(user, row)
    return PreferencesOut(**current.model_dump(), allowed_events=allowed_events(user.role))


@router.get("/preferences", response_model=PreferencesOut)
def get_preferences(user: User = Depends(security.current_db_user), db: Session = Depends(get_db)) -> PreferencesOut:
    return _preferences_out(user, db.get(UserPreferences, user.id))


@router.patch("/preferences", response_model=PreferencesOut)
def update_preferences(
    body: PreferencesUpdate, user: User = Depends(security.current_db_user), db: Session = Depends(get_db)
) -> PreferencesOut:
    """Only the fields sent change. `notifications` merges over what is in
    force, one level deep, so sending just `events` keeps the channels."""
    row = db.get(UserPreferences, user.id)
    current = effective(user, row)
    sent = body.model_fields_set

    if "timezone" in sent and body.timezone is not None and body.timezone not in timezones():
        raise _unprocessable(f"Unknown timezone: {body.timezone}")
    notifications = current.notifications
    if "notifications" in sent and body.notifications is not None:
        try:
            notifications = NotificationPrefs.model_validate(current.notifications.model_dump() | body.notifications)
        except ValidationError as exc:
            raise _unprocessable(f"notifications: {exc.errors()[0]['msg']}") from exc
        forbidden = sorted(set(notifications.events) - set(allowed_events(user.role)))
        if forbidden:
            raise _unprocessable(f"Your role can't subscribe to: {', '.join(forbidden)}")
        if notifications.channels.email and not user.email:
            raise _unprocessable("There's no email address on file; ask an admin to add one")

    if row is None:
        row = UserPreferences(user_id=user.id, theme=current.theme, timezone=current.timezone)
        db.add(row)
    if "theme" in sent and body.theme is not None:
        row.theme = body.theme
    if "timezone" in sent:
        row.timezone = body.timezone
    row.notifications = notifications.model_dump()
    db.commit()
    db.refresh(row)
    return _preferences_out(user, row)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(
    user: User = Depends(security.current_db_user),
    claims: dict = Depends(security.current_user),
    db: Session = Depends(get_db),
) -> list[SessionOut]:
    """Live sessions, newest first. Each refresh rotates the row, so a
    device's session shows from when it last refreshed."""
    live = db.scalars(
        select(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
        .order_by(RefreshToken.issued_at.desc())
    )
    return [
        SessionOut(
            id=row.id, user_agent=row.user_agent, ip=row.ip, issued_at=row.issued_at, current=str(row.id) == claims.get("sid")
        )
        for row in live
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(security.current_db_user),
    claims: dict = Depends(security.current_user),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(RefreshToken, session_id)
    if row is None or row.user_id != user.id or row.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    row.revoked_at = datetime.now(timezone.utc)
    audit.record(
        db,
        request,
        action="session.revoke",
        outcome="success",
        actor=claims,
        target_type="session",
        target_id=str(session_id),
        detail={"user_agent": row.user_agent, "ip": row.ip},
    )


@router.get("/notifications", response_model=list[NotificationOut])
def notifications(
    user: User = Depends(security.current_db_user),
    db: Session = Depends(get_db),
    unread: bool = False,
    limit: int = Query(20, ge=1, le=100),
) -> list[Notification]:
    query = select(Notification).where(Notification.user_id == user.id, Notification.hidden_at.is_(None))
    if unread:
        query = query.where(Notification.read_at.is_(None))
    return list(db.scalars(query.order_by(Notification.created_at.desc()).limit(limit)))


@router.get("/notifications/unread-count", response_model=UnreadCount)
def unread_count(user: User = Depends(security.current_db_user), db: Session = Depends(get_db)) -> UnreadCount:
    count = db.scalar(
        select(func.count()).where(
            Notification.user_id == user.id, Notification.read_at.is_(None), Notification.hidden_at.is_(None)
        )
    )
    return UnreadCount(unread=count or 0)


@router.post("/notifications/read-all", response_model=UnreadCount)
def read_all(user: User = Depends(security.current_db_user), db: Session = Depends(get_db)) -> UnreadCount:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return UnreadCount(unread=0)


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def read_one(
    notification_id: uuid.UUID, user: User = Depends(security.current_db_user), db: Session = Depends(get_db)
) -> Notification:
    item = db.get(Notification, notification_id)
    if item is None or item.user_id != user.id or item.hidden_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if item.read_at is None:
        item.read_at = datetime.now(timezone.utc)
        db.commit()
    return item
