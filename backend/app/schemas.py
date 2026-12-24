import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PERMISSION_KEYS = {"location", "notifications", "storage_files", "photos", "camera",
                   "screen_capture", "app_list"}


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.lower()

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        if v.isdigit() or v.isalpha() or len(set(v)) < 5:
            raise ValueError("Parola harf, rakam/sembol içermeli ve çeşitli karakterler barındırmalı.")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.lower()


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=24)  # 6 haneli TOTP ya da kurtarma kodu


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    totp_enabled: bool
    recovery_codes_left: int = 0
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"
    expires_in: int | None = None
    user: UserOut | None = None
    mfa_required: bool = False
    mfa_token: str | None = None


class ResetRequestIn(BaseModel):
    email: EmailStr


class ResetConfirmIn(BaseModel):
    token: str
    new_password: str = Field(min_length=10, max_length=128)

    _strong = field_validator("new_password")(RegisterIn.strong.__func__)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)

    _strong = field_validator("new_password")(RegisterIn.strong.__func__)


class TotpSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class TotpCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=24)


class TotpDisableIn(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=24)


class RecoveryCodesOut(BaseModel):
    codes: list[str]


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    user_agent: str
    ip: str
    created_at: datetime
    last_used_at: datetime
    current: bool = False


# ---- Cihazlar ----
class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    status: str
    online: bool = False
    model: str
    manufacturer: str
    android_version: str
    app_version: str
    battery_level: int | None
    battery_charging: bool | None
    storage_total: int | None
    storage_free: int | None
    network_type: str | None
    permissions: dict
    last_seen_at: datetime | None
    last_sync_at: datetime | None
    created_at: datetime


class DeviceRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def clean(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("İsim boş olamaz.")
        return v


class PairingCodeOut(BaseModel):
    code: str
    expires_at: datetime


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: str
    detail: str
    created_at: datetime


class MetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ts: datetime
    battery_level: int | None
    storage_free: int | None
    storage_total: int | None


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: str
    target: str
    ip: str
    created_at: datetime


class DashboardOut(BaseModel):
    total: int
    online: int
    offline: int
    pending: int
    revoked: int
    avg_battery: float | None
    low_battery: int
    storage_total: int
    storage_free: int


# ---- Android istemcisi ----
class PairClaimIn(BaseModel):
    code: str = Field(min_length=8, max_length=16)
    device_name: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=120)
    manufacturer: str = Field(default="", max_length=120)
    android_version: str = Field(default="", max_length=32)
    app_version: str = Field(default="", max_length=32)


class PairClaimOut(BaseModel):
    device_id: uuid.UUID
    poll_secret: str
    expires_in: int


class PairStatusOut(BaseModel):
    status: Literal["pending", "active", "rejected", "expired", "revoked"]
    device_token: str | None = None


class ReportIn(BaseModel):
    battery_level: int | None = Field(default=None, ge=0, le=100)
    battery_charging: bool | None = None
    storage_total: int | None = Field(default=None, ge=0)
    storage_free: int | None = Field(default=None, ge=0)
    network_type: Literal["wifi", "cellular", "ethernet", "none", "other"] | None = None
    model: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=120)
    android_version: str | None = Field(default=None, max_length=32)
    app_version: str | None = Field(default=None, max_length=32)
    permissions: dict[str, bool] | None = None

    @field_validator("permissions")
    @classmethod
    def known_permissions(cls, v):
        if v is not None and not set(v) <= PERMISSION_KEYS:
            raise ValueError("Bilinmeyen izin anahtarı.")
        return v


class AppItem(BaseModel):
    package: str = Field(min_length=1, max_length=255)
    name: str = Field(default="", max_length=120)
    version: str = Field(default="", max_length=64)


class AppsIn(BaseModel):
    apps: list[AppItem] = Field(max_length=1500)


class AppsOut(BaseModel):
    shared: bool
    updated_at: datetime | None = None
    apps: list[AppItem] = []


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, le=100000)
    captured_at_ms: int | None = Field(default=None, ge=0)


class LocationOut(BaseModel):
    shared: bool
    lat: float | None = None
    lon: float | None = None
    accuracy: float | None = None
    captured_at: datetime | None = None
    updated_at: datetime | None = None


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    mime: str
    size: int
    created_at: datetime


class RequestCreate(BaseModel):
    kind: Literal["photo", "file"]
    note: str = Field(default="", max_length=200)


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    note: str
    status: str
    created_at: datetime
    resolved_at: datetime | None = None
    file_id: uuid.UUID | None = None


class RequestItems(BaseModel):
    items: list[RequestOut]
