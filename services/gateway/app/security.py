"""
Password hashing, ES256 access tokens, and the FastAPI dependencies that guard
routes. current_user verifies a Bearer token; require_permission builds on it
to check one permission, freshly against the database on writes.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app import audit, config
from app.db import get_db
from app.models import User
from app.permissions import permissions_for

hasher = PasswordHash.recommended()
bearer = HTTPBearer()

# Constant hash to verify against when a username doesn't exist, so a missing
# user takes the same time as a wrong password (no enumeration by stopwatch).
# TODO: Move this to env
_DUMMY_HASH = hasher.hash("not-a-real-password-Zx8#kQ2m")


def verify_password(password: str, password_hash: str | None) -> bool:
    return hasher.verify(password, password_hash if password_hash else _DUMMY_HASH)


def hash_password(password: str) -> str:
    return hasher.hash(password)


def generate_temp_password() -> str:
    return secrets.token_urlsafe(12)


def create_access_token(
    *, user_id: uuid.UUID, username: str, name: str, role: str, must_change_password: bool, session_id: uuid.UUID
):
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=config.ACCESS_TTL_MIN)
    claims = {
        "iss": config.JWT_ISSUER,
        "aud": config.JWT_AUDIENCE,
        "sub": str(user_id),
        "username": username,
        "name": name,
        # Display only; every check reads perms.
        "role": role,
        "perms": sorted(permissions_for(role)),
        "pcr": must_change_password,
        # The refresh-token row this token came from: how /me/sessions knows
        # which session is "this device" (the refresh cookie never reaches /me).
        "sid": str(session_id),
        "typ": "access",
        "iat": now,
        "exp": expires_at,
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(claims, config.JWT_PRIVATE_KEY, algorithm="ES256", headers={"kid": config.JWT_KEY_ID})
    return token, expires_at


def decode_access_token(token: str) -> dict:
    key = config.JWT_PUBLIC_KEYS.get(jwt.get_unverified_header(token).get("kid", ""))
    if key is None:
        raise jwt.InvalidTokenError("Unknown signing key")
    return jwt.decode(token, key, algorithms=["ES256"], audience=config.JWT_AUDIENCE, issuer=config.JWT_ISSUER)


def generate_refresh_token() -> tuple[str, str]:
    """Returns (raw_token, sha256_hash). Only the hash is ever persisted."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)) -> dict:
    try:
        claims = decode_access_token(cred.credentials)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired") from exc
    if claims.get("typ") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    return claims


def current_db_user(claims: dict = Depends(current_user), db: Session = Depends(get_db)) -> User:
    """The signed-in user, freshly loaded: self-service routes act only on the
    token's own `sub`, and a deactivated user gets nothing."""
    user = db.get(User, uuid.UUID(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    return user


def require_permission(permission: str):
    """
    Reads trust the token's perms: stale for at most one access TTL, and every
    role can read anyway. Writes (any non-GET) reload the user and recompute
    perms from their current role, so a demotion or deactivation bites on the
    very next write. The method decides, not a flag, so no write route can
    forget the fresh check.
    """

    def _dependency(request: Request, claims: dict = Depends(current_user), db: Session = Depends(get_db)) -> dict:
        perms = set(claims.get("perms", ()))
        if request.method != "GET":
            user = db.get(User, uuid.UUID(claims["sub"]))
            perms = permissions_for(user.role) if user and user.is_active else set()
        if permission not in perms:
            audit.record(
                db,
                request,
                action="authz.denied",
                outcome="denied",
                actor=claims,
                target_type="route",
                target_id=f"{request.method} {request.url.path}",
                detail={"permission": permission},
            )
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permission")
        return claims

    # Read by the deny-by-default route test.
    _dependency.permission = permission
    return _dependency
