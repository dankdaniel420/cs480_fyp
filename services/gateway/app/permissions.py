"""
The role -> permission map. Code, not a table: changing a role's rights is a
reviewed PR that has to update the permission-matrix test, never a row someone
edits in production. Each role is built from the one below, so the hierarchy
holds by construction.

Routes check permissions, never role names; `role` is for display only.
"""

# models:view is the model-health page (monitoring's reads); models:retrain
# starts a retrain and promotes a candidate to the model prediction serves.
VIEWER = frozenset({"monitoring:read", "models:view"})
# alerts:feedback is the judge's real-incident / false-alarm label (SCRUM-191).
OPERATOR = VIEWER | {"alerts:acknowledge", "alerts:feedback"}
ADMIN = OPERATOR | {"thresholds:write", "users:manage", "audit:read", "models:retrain"}

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {"viewer": VIEWER, "operator": OPERATOR, "admin": ADMIN}
ROLES = tuple(ROLE_PERMISSIONS)


def permissions_for(role: str) -> frozenset[str]:
    """An unknown role grants nothing: deny by default."""
    return ROLE_PERMISSIONS.get(role, frozenset())
