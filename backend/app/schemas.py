import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PERMISSION_KEYS = {"location", "location_history", "notifications", "notifications_content",
                   "storage_files", "photos", "camera", "screen_capture", "app_list",
                   "contacts", "usage_stats", "call_screening", "soft_lock", "remote_lock"}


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
    sync_paused: bool = False
    lock_requested_at: datetime | None = None
    update_available: bool = False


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


# ---- Aşama 8-9: yeni veri modülleri ----
class ContactItem(BaseModel):
    name: str = Field(default="", max_length=120)
    number: str = Field(default="", max_length=32)


class ContactsIn(BaseModel):
    contacts: list[ContactItem] = Field(max_length=5000)


class ContactsOut(BaseModel):
    shared: bool
    updated_at: datetime | None = None
    contacts: list[ContactItem] = []


class UsageItem(BaseModel):
    date: str = Field(min_length=10, max_length=10)  # YYYY-MM-DD
    package: str = Field(min_length=1, max_length=255)
    app_name: str = Field(default="", max_length=120)
    foreground_ms: int = Field(ge=0)

    @field_validator("date")
    @classmethod
    def valid_date(cls, v: str) -> str:
        import re
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("Tarih YYYY-MM-DD biçiminde olmalı.")
        return v


class UsageIn(BaseModel):
    items: list[UsageItem] = Field(max_length=500)


class UsageOut(BaseModel):
    date: str
    package: str
    app_name: str
    foreground_ms: int


class UsageList(BaseModel):
    shared: bool
    items: list[UsageOut] = []


class LocationHistoryPoint(BaseModel):
    lat: float
    lon: float
    accuracy: float | None = None
    captured_at: datetime


class LocationHistoryOut(BaseModel):
    shared: bool
    retention_days: int
    points: list[LocationHistoryPoint] = []


class GeofenceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(ge=20, le=50000, default=200)
    notify_enter: bool = True
    notify_exit: bool = True


class GeofenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    lat: float
    lon: float
    radius_m: int
    notify_enter: bool
    notify_exit: bool
    created_at: datetime


class LockRuleIn(BaseModel):
    package: str = Field(min_length=1, max_length=255)
    app_name: str = Field(default="", max_length=120)
    daily_limit_minutes: int | None = Field(default=None, ge=1, le=1440)
    window_start: str | None = Field(default=None, max_length=5)
    window_end: str | None = Field(default=None, max_length=5)
    enabled: bool = True

    @field_validator("window_start", "window_end")
    @classmethod
    def valid_time(cls, v):
        import re
        if v is not None and not re.fullmatch(r"\d{2}:\d{2}", v):
            raise ValueError("Saat HH:MM biçiminde olmalı.")
        return v


class LockRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    package: str
    app_name: str
    daily_limit_minutes: int | None
    window_start: str | None
    window_end: str | None
    enabled: bool
    created_at: datetime


class CallRuleIn(BaseModel):
    number: str = Field(min_length=1, max_length=32)
    action: Literal["block", "allow"] = "block"


class CallRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    number: str
    action: str
    created_at: datetime


class NotificationIn(BaseModel):
    app_package: str = Field(min_length=1, max_length=255)
    app_label: str = Field(default="", max_length=120)
    title: str | None = Field(default=None, max_length=200)
    posted_at_ms: int | None = Field(default=None, ge=0)


class NotificationsIn(BaseModel):
    items: list[NotificationIn] = Field(max_length=200)


class NotificationOut(BaseModel):
    app_package: str
    app_label: str
    title: str | None
    posted_at: datetime


class NotificationList(BaseModel):
    shared: bool
    items: list[NotificationOut] = []


class CommandsOut(BaseModel):
    """Cihazın her eşitlemede kontrol ettiği, panelden gelen tek seferlik komutlar."""
    paused: bool
    lock_requested: bool


class DeviceFolderIn(BaseModel):
    """Kullanıcının telefonda SAF ile bir kere seçtiği klasör; sunucu yalnızca görünür adını ve
    açık/kapalı durumunu tutar, klasörün kendi içeriğini taramaz."""
    folder_name: str = Field(min_length=1, max_length=200)
    enabled: bool = True


class DeviceFolderOut(BaseModel):
    shared: bool
    folder_name: str | None = None
    updated_at: datetime | None = None


# ---- Aşama 5: parçalı (resumable) dosya yükleme ----
class UploadCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    mime: str = Field(default="application/octet-stream", max_length=127)
    total_size: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, min_length=64, max_length=64)
    request_id: uuid.UUID | None = None


class UploadCreateOut(BaseModel):
    upload_id: uuid.UUID
    received_bytes: int = 0
    chunk_max_bytes: int


class UploadStatusOut(BaseModel):
    upload_id: uuid.UUID
    received_bytes: int
    total_size: int | None
    status: str = "uploading"
