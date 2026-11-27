"""
Who is retraining or promoting, from the user's gateway-signed access token,
verified here again as the judge does (services/judge/app/core/security.py):
this service trusts no caller just for reaching it.
"""

from dataclasses import dataclass

import jwt

RETRAIN_PERMISSION = "models:retrain"
ISSUER = "sentinel-gateway"
AUDIENCE = "sentinel"


@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    permissions: frozenset[str]


def verify_access_token(token: str, public_keys: dict[str, str]) -> Actor:
    """Raises jwt.InvalidTokenError for anything but a valid, unexpired gateway access token."""
    key = public_keys.get(jwt.get_unverified_header(token).get("kid", ""))
    if key is None:
        raise jwt.InvalidTokenError("Unknown signing key")
    claims = jwt.decode(token, key, algorithms=["ES256"], audience=AUDIENCE, issuer=ISSUER, options={"require": ["exp", "sub"]})
    if claims.get("typ") != "access":
        raise jwt.InvalidTokenError("Not an access token")
    return Actor(
        id=claims["sub"],
        name=claims.get("name") or claims.get("username") or claims["sub"],
        permissions=frozenset(claims.get("perms", ())),
    )
