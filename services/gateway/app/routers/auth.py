import math
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, config, security
from app.db import get_db
from app.models import LoginAttempt, RefreshToken, User
from app.permissions import permissions_for
from app.schemas import LoginRequest, LoginResponse, PasswordChangeRequest, RefreshResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh"
REFRESH_COOKIE_PATH = "/auth"


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        raw_token,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        max_age=config.REFRESH_TTL_DAYS * 24 * 3600,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        name=user.name,
        role=user.role,
        permissions=sorted(permissions_for(user.role)),
        must_change_password=user.must_change_password,
    )


def _lockout_seconds(db: Session, username: str) -> int:
    """
    Seconds until `username` may try again, or 0 when it isn't locked. Counts
    failures inside the window since the last success; the lock lifts once the
    oldest of the last LOCKOUT_ATTEMPTS failures ages out.

    ponytail: per username, so anyone who knows a username can lock it for one
    window. Add a per-IP throttle if that gets abused.
    """
    now = datetime.now(timezone.utc)
    since = now - timedelta(minutes=config.LOCKOUT_WINDOW_MIN)
    last_success = db.scalar(
        select(func.max(LoginAttempt.created_at)).where(LoginAttempt.username == username, LoginAttempt.succeeded)
    )
    if last_success and last_success > since:
        since = last_success
    failures = db.scalars(
        select(LoginAttempt.created_at)
        .where(LoginAttempt.username == username, ~LoginAttempt.succeeded, LoginAttempt.created_at > since)
        .order_by(LoginAttempt.created_at.desc())
        .limit(config.LOCKOUT_ATTEMPTS)
    ).all()
    if len(failures) < config.LOCKOUT_ATTEMPTS:
        return 0
    unlocks_at = failures[-1] + timedelta(minutes=config.LOCKOUT_WINDOW_MIN)
    return max(1, math.ceil((unlocks_at - now).total_seconds()))


def _locked(retry_after: int) -> HTTPException:
    # The shape LoginPage parses.
    return HTTPException(status.HTTP_423_LOCKED, {"retry_after": retry_after})


def _access_token(user: User, session: RefreshToken):
    return security.create_access_token(
        user_id=user.id,
        username=user.username,
        name=user.name,
        role=user.role,
        must_change_password=user.must_change_password,
        session_id=session.id,
    )


def _issue_tokens(db: Session, user: User, response: Response, request: Request) -> LoginResponse:
    raw_refresh, refresh_hash = security.generate_refresh_token()
    session = RefreshToken(
        user_id=user.id,
        token_hash=refresh_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(days=config.REFRESH_TTL_DAYS),
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )
    db.add(session)
    db.commit()
    access_token, expires_at = _access_token(user, session)
    _set_refresh_cookie(response, raw_refresh)
    return LoginResponse(access_token=access_token, expires_at=expires_at, user=user_out(user))


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> LoginResponse:
    # Locked answers the same whatever the password, so a lock never reveals
    # whether a guess was right. Attempts while locked aren't counted, so
    # hammering a locked account doesn't extend the lock.
    if retry_after := _lockout_seconds(db, body.username):
        raise _locked(retry_after)

    ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    user = db.scalar(select(User).where(User.username == body.username))

    password_ok = security.verify_password(body.password, user.password_hash if user else None)
    active_ok = bool(user and user.is_active)
    succeeded = password_ok and active_ok

    db.add(LoginAttempt(username=body.username, succeeded=succeeded, ip=ip, user_agent=user_agent))
    db.commit()

    if not succeeded:
        if retry_after := _lockout_seconds(db, body.username):
            raise _locked(retry_after)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")

    return _issue_tokens(db, user, response, request)


@router.post("/refresh", response_model=RefreshResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> RefreshResponse:
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No session")

    token_hash = security.hash_refresh_token(raw)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None:
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")

    if row.revoked_at is not None and row.replaced_by is None:
        # Ended on purpose (sign-out, or "sign out" on another device from the
        # settings page): just that session is over.
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended")

    if row.revoked_at is not None:
        # Reuse of a token that was already rotated away: treat as theft, kill
        # every live session for this user.
        db.query(RefreshToken).filter(RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None)).update(
            {"revoked_at": datetime.now(timezone.utc)}
        )
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session revoked")

    if row.expires_at < datetime.now(timezone.utc):
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")

    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")

    new_raw, new_hash = security.generate_refresh_token()
    new_row = RefreshToken(
        user_id=user.id,
        token_hash=new_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(days=config.REFRESH_TTL_DAYS),
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )
    db.add(new_row)
    db.flush()
    row.revoked_at = datetime.now(timezone.utc)
    row.replaced_by = new_row.id
    db.commit()

    _set_refresh_cookie(response, new_raw)
    access_token, expires_at = _access_token(user, new_row)
    return RefreshResponse(access_token=access_token, expires_at=expires_at)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> None:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        token_hash = security.hash_refresh_token(raw)
        row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if row and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            db.commit()
    _clear_refresh_cookie(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    request: Request, response: Response, claims: dict = Depends(security.current_user), db: Session = Depends(get_db)
) -> None:
    revoked = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == uuid.UUID(claims["sub"]), RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": datetime.now(timezone.utc)})
    )
    audit.record(
        db,
        request,
        action="session.revoke_all",
        outcome="success",
        actor=claims,
        target_type="user",
        target_id=claims["sub"],
        detail={"sessions": revoked},
    )
    _clear_refresh_cookie(response)


@router.get("/me", response_model=UserOut)
def me(claims: dict = Depends(security.current_user)) -> UserOut:
    return UserOut(
        id=uuid.UUID(claims["sub"]),
        username=claims["username"],
        name=claims["name"],
        role=claims["role"],
        permissions=claims.get("perms", []),
        must_change_password=claims["pcr"],
    )


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    claims: dict = Depends(security.current_user),
    db: Session = Depends(get_db),
) -> None:
    user = db.get(User, uuid.UUID(claims["sub"]))
    if user is None or not security.verify_password(body.current_password, user.password_hash):
        audit.record(
            db,
            request,
            action="auth.password_change",
            outcome="failed",
            actor=claims,
            target_type="user",
            target_id=claims["sub"],
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect")

    user.password_hash = security.hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = datetime.now(timezone.utc)
    # Changing the password invalidates every other session.
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": datetime.now(timezone.utc)}
    )
    audit.record(
        db, request, action="auth.password_change", outcome="success", actor=claims, target_type="user", target_id=claims["sub"]
    )
    _clear_refresh_cookie(response)
