import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.preferences import NotificationPrefs, Theme


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    name: str
    role: str
    permissions: list[str]
    must_change_password: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


class RefreshResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class AdminUserCreate(BaseModel):
    username: str
    name: str
    role: str = "viewer"
    email: EmailStr | None = None


class AdminUserCreated(BaseModel):
    user: UserOut
    temporary_password: str


class AdminUserUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    # Sent as null to clear it; left out to keep it.
    email: EmailStr | None = None


class AdminUserOut(BaseModel):
    id: uuid.UUID
    username: str
    name: str
    email: str | None
    role: str
    is_active: bool
    must_change_password: bool
    created_at: datetime


class AuditEventOut(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    request_id: str | None
    actor_id: uuid.UUID | None
    actor_username: str | None
    actor_role: str | None
    action: str
    target_type: str | None
    target_id: str | None
    outcome: str
    detail: dict
    ip: str | None


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int


class ProfileOut(BaseModel):
    username: str
    name: str
    email: str | None
    role: str
    permissions: list[str]
    last_sign_in_at: datetime | None


class PreferencesOut(BaseModel):
    theme: Theme
    timezone: str | None
    notifications: NotificationPrefs
    # The events this user's role lets them pick.
    allowed_events: list[str]


class PreferencesUpdate(BaseModel):
    """Any subset. `timezone: null` means "use the browser's"."""

    model_config = ConfigDict(extra="forbid")

    theme: Theme | None = None
    timezone: str | None = None
    # Merged over what is in force and validated as a whole on save.
    notifications: dict | None = None


class SessionOut(BaseModel):
    id: uuid.UUID
    user_agent: str | None
    ip: str | None
    issued_at: datetime
    current: bool


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event: str
    subject_id: str
    title: str
    body: str
    link: str
    created_at: datetime
    read_at: datetime | None


class UnreadCount(BaseModel):
    unread: int
