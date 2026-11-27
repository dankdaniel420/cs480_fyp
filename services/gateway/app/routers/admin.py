import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, security
from app.db import get_db
from app.models import AuditEvent, RefreshToken, User
from app.permissions import ROLES
from app.routers.auth import user_out
from app.schemas import AdminUserCreate, AdminUserCreated, AdminUserOut, AdminUserUpdate, AuditEventOut, AuditPage

# Built once so the router-level check and the routes that need the actor share
# one cached dependency per request instead of running it twice.
manage_users = security.require_permission("users:manage")
read_audit = security.require_permission("audit:read")

router = APIRouter(prefix="/admin", tags=["admin"])


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"role must be one of {sorted(ROLES)}")


def _snapshot(user: User) -> dict:
    return {"role": user.role, "is_active": user.is_active, "email": user.email}


def _check_email_free(db: Session, email: str | None, user_id: uuid.UUID | None = None) -> str | None:
    """Emails are stored lower-cased and belong to one user at most."""
    if email is None:
        return None
    email = email.lower()
    owner = db.scalar(select(User.id).where(User.email == email))
    if owner is not None and owner != user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already belongs to another user")
    return email


@router.get("/users", response_model=list[AdminUserOut], dependencies=[Depends(manage_users)])
def list_users(db: Session = Depends(get_db)) -> list[AdminUserOut]:
    return list(db.scalars(select(User).order_by(User.created_at)))


@router.post("/users", response_model=AdminUserCreated, status_code=status.HTTP_201_CREATED)
def create_user(
    body: AdminUserCreate, request: Request, claims: dict = Depends(manage_users), db: Session = Depends(get_db)
) -> AdminUserCreated:
    _check_role(body.role)
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")
    email = _check_email_free(db, body.email)

    temp_password = security.generate_temp_password()
    user = User(
        username=body.username,
        name=body.name,
        role=body.role,
        email=email,
        password_hash=security.hash_password(temp_password),
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        request,
        action="user.create",
        outcome="success",
        actor=claims,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "after": _snapshot(user)},
    )
    db.refresh(user)
    return AdminUserCreated(user=user_out(user), temporary_password=temp_password)


def _active_admins(db: Session) -> int:
    # Locks every active admin row, in id order so two callers can't deadlock,
    # so two admins demoting each other at once can't both pass this check.
    return len(
        db.scalars(select(User.id).where(User.role == "admin", User.is_active).order_by(User.id).with_for_update()).all()
    )


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdate,
    request: Request,
    claims: dict = Depends(manage_users),
    db: Session = Depends(get_db),
) -> AdminUserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if body.role is not None:
        _check_role(body.role)

    before = _snapshot(user)
    demoting = body.role is not None and body.role != "admin"
    deactivating = body.is_active is False
    if str(user.id) == claims["sub"] and (demoting or deactivating):
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't change your own role or deactivate yourself")
    if user.role == "admin" and user.is_active and (demoting or deactivating) and _active_admins(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "The last active admin can't be demoted or deactivated")

    if body.role is not None:
        user.role = body.role
    if "email" in body.model_fields_set:
        user.email = _check_email_free(db, body.email, user.id)
    if body.is_active is not None:
        user.is_active = body.is_active
        if not body.is_active:
            db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
                {"revoked_at": datetime.now(timezone.utc)}
            )

    audit.record(
        db,
        request,
        action="user.update",
        outcome="success",
        actor=claims,
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "before": before, "after": _snapshot(user)},
    )
    db.refresh(user)
    return user


@router.get("/audit", response_model=AuditPage, dependencies=[Depends(read_audit)])
def list_audit(
    db: Session = Depends(get_db),
    actor: str | None = None,
    action: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AuditPage:
    """Newest first. `actor` matches the username exactly."""
    query = select(AuditEvent)
    if actor:
        query = query.where(AuditEvent.actor_username == actor)
    if action:
        query = query.where(AuditEvent.action == action)
    if target_type:
        query = query.where(AuditEvent.target_type == target_type)
    if target_id:
        query = query.where(AuditEvent.target_id == target_id)
    if from_:
        query = query.where(AuditEvent.occurred_at >= from_)
    if to:
        query = query.where(AuditEvent.occurred_at < to)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id).limit(limit).offset(offset))
    return AuditPage(items=[AuditEventOut.model_validate(row, from_attributes=True) for row in rows], total=total)
