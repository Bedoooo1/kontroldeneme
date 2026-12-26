import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, LargeBinary, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Her zaman timezone-aware UTC (SQLite naive döndürür)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()  # benzersiz hesap kimliği
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Kullanıcıya özel eşleştirme anahtarı: dönüştürülünce açık kodların hepsi geçersiz olur.
    pairing_key_id: Mapped[uuid.UUID] = mapped_column(Uuid, default=uuid.uuid4)
    totp_secret_enc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_counter: Mapped[int] = mapped_column(BigInteger, default=0)
    recovery_codes: Mapped[list | None] = mapped_column(JSON, nullable=True)  # kullanılmamış kurtarma kodlarının SHA-256'ları

    @property
    def recovery_codes_left(self) -> int:
        return len(self.recovery_codes or [])
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prev_refresh_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class PairingCode(Base):
    __tablename__ = "pairing_codes"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    # pending | active | revoked | rejected
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    # Token döndürme: eski token kısa süre geçerli kalır (yanıt kaybolursa cihaz kilitlenmesin).
    token_prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    token_prev_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    token_rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    poll_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claim_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    model: Mapped[str] = mapped_column(String(120), default="")
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    android_version: Mapped[str] = mapped_column(String(32), default="")
    app_version: Mapped[str] = mapped_column(String(32), default="")
    battery_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    battery_charging: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    storage_total: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_free: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    network_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    permissions: Mapped[dict] = mapped_column(JSON, default=dict)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Aşama 4: bakım modu (kullanıcı eşitlemeyi durdurur; servis görünür kalır, veri göndermeyi durdurur yalnız).
    sync_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    # Aşama 9: uzaktan ekran kilitleme isteği (yalnız kilitleme; kaldırma engeli YOK). Cihaz işleyince temizler.
    lock_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class DeviceApps(Base):
    """Cihazın paylaşıma açtığı yüklü uygulama listesi (cihaz başına tek satır).
    Yeni tablo: Alembic yokken mevcut veritabanında create_all ile güvenle oluşur."""
    __tablename__ = "device_apps"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    apps: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceLocation(Base):
    """Cihazın paylaşıma açtığı SON konum (geçmiş tutulmaz). Cihaz başına tek satır."""
    __tablename__ = "device_locations"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceFile(Base):
    """Cihaz sahibinin telefondan KENDİSİNİN seçip gönderdiği dosya. Cihaz bağlantısı kesilince korunur
    (kullanıcının kendi verisidir); yalnızca kullanıcı silince ya da cihaz kaydı silinince gider."""
    __tablename__ = "device_files"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    name: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(127), default="application/octet-stream")
    size: Mapped[int] = mapped_column(BigInteger)
    # Küçük eski dosyalar veritabanında (geriye dönük uyum); Aşama 5'ten sonra büyük dosyalar diskte.
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True, nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceUpload(Base):
    """Parçalı (resumable) yükleme oturumu: bağlantı kesilirse kaldığı yerden devam edebilir.
    Tamamlanınca satır silinir ve veri DeviceFile'a taşınır."""
    __tablename__ = "device_uploads"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    name: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(127), default="application/octet-stream")
    total_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    received_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256_expected: Mapped[str | None] = mapped_column(String(64), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(500))
    request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceRequest(Base):
    """Panelin cihaz sahibinden istediği fotoğraf/dosya. Cihazda bildirim olarak görünür; sahibi kabul edip
    kendisi çeker/seçer ya da reddeder. Cihaz kendiliğinden hiçbir şey göndermez."""
    __tablename__ = "device_requests"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(String(10))          # photo | file
    note: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|done|declined|cancelled|expired
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    file_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)


class DeviceEvent(Base):
    __tablename__ = "device_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    type: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceMetric(Base):
    __tablename__ = "device_metrics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    battery_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_free: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_total: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    __table_args__ = (Index("ix_metric_device_ts", "device_id", "ts"),)


class DeviceContact(Base):
    """Kullanıcının açıkça paylaştığı rehber (cihaz başına tek satır); DeviceApps ile aynı desen."""
    __tablename__ = "device_contacts"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    contacts: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceFolder(Base):
    """Kullanıcının SAF ile bir kere seçtiği, kalıcı erişimli klasörün görünür adı (cihaz başına tek satır).
    Sunucu klasörün içeriğini taramaz; yalnızca o klasörden gelen dosyaları DeviceFile'a kabul eder."""
    __tablename__ = "device_folders"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    folder_name: Mapped[str] = mapped_column(String(200), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceUsage(Base):
    """Günlük uygulama kullanım süresi (Android UsageStatsManager, kullanım erişimi izniyle)."""
    __tablename__ = "device_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    date: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD, cihazın yerel günü
    package: Mapped[str] = mapped_column(String(255))
    app_name: Mapped[str] = mapped_column(String(120), default="")
    foreground_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (Index("ix_usage_device_date", "device_id", "date"),)


class DeviceLocationPoint(Base):
    """Konum GEÇMİŞİ (DeviceLocation yalnız SON konumu tutar). Yalnız kullanıcı 'konum geçmişi' modülünü
    açarsa biriktirilir; varsayılan saklama 30 gündür, modül kapanınca tamamı silinir."""
    __tablename__ = "device_location_points"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime)
    __table_args__ = (Index("ix_locpoint_device_ts", "device_id", "captured_at"),)


class DeviceGeofence(Base):
    """Panelden tanımlanan bölge; cihaz girince/çıkınca bildirim (konum paylaşımı açık olmalı)."""
    __tablename__ = "device_geofences"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    name: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    radius_m: Mapped[int] = mapped_column(Integer, default=200)
    notify_enter: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_exit: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceLockRule(Base):
    """Yumuşak uygulama kilidi / uyku saati: belirli uygulamayı belirli saatlerde ya da günlük limit
    dolunca görünür bir örtüyle kapatır. İşletim sistemi düzeyinde zorlama DEĞİLDİR; kullanıcı her zaman
    telefonda görür ve istediği an geçici kapatabilir (bkz. LockActivity)."""
    __tablename__ = "device_lock_rules"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    package: Mapped[str] = mapped_column(String(255))
    app_name: Mapped[str] = mapped_column(String(120), default="")
    daily_limit_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    window_start: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "HH:MM"
    window_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceCallRule(Base):
    """Çağrı filtreleme listesi (CallScreeningService ile uygulanır; yalnız kullanıcı rolü verdiyse çalışır)."""
    __tablename__ = "device_call_rules"
    id: Mapped[uuid.UUID] = _id()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    number: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(10), default="block")  # block | allow
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceNotification(Base):
    """Paylaşılan bildirim özeti. Veri minimizasyonu: varsayılan yalnızca uygulama adı + zaman; içerik
    yalnızca kullanıcı ayrıca 'içerik dahil' seçeneğini açarsa (notifications_content) gönderilir."""
    __tablename__ = "device_notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    app_package: Mapped[str] = mapped_column(String(255))
    app_label: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    posted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (Index("ix_notif_device_ts", "device_id", "posted_at"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str] = mapped_column(String(64), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
