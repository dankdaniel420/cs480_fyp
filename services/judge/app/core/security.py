"""
Verified actor identity and the permission checks built on it.

The gateway signs each user's access token with ES256; the judge holds only
the public keys, so it can verify a token but never mint one. The actor and
their permissions come from the verified claims, never from the request body
or a header the caller could forge.
"""

from dataclasses import dataclass, field

import jwt

# The permissions the judge's user-facing writes require. The role -> permission
# map lives only in the gateway; the judge reads the token's `perms` claim.
FEEDBACK_PERMISSION = "alerts:feedback"
ACKNOWLEDGE_PERMISSION = "alerts:acknowledge"
THRESHOLDS_PERMISSION = "thresholds:write"

ISSUER = "sentinel-gateway"
AUDIENCE = "sentinel"


@dataclass(frozen=True)
class Actor:
    """Who is acting, as established by verified claims — never by the client."""

    id: str
    name: str
    permissions: frozenset[str] = field(default_factory=frozenset)

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def verify_access_token(token: str, public_keys: dict[str, str]) -> Actor:
    """The actor a gateway access token names. Raises jwt.InvalidTokenError for
    a bad signature, an unknown key id, the wrong issuer or audience, an
    expired token, or anything that isn't an access token."""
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
