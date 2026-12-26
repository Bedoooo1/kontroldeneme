import logging
import secrets
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("mdm.config")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="MDM_", extra="ignore")

    env: str = "development"  # development | production
    database_url: str = "postgresql+asyncpg://mdm:mdm@localhost:5432/mdm"
    secret_key: str = ""
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cookie_secure: bool = False  # production'da True (HTTPS)

    access_ttl_minutes: int = 15
    refresh_ttl_days: int = 14
    mfa_token_ttl_minutes: int = 5
    pairing_ttl_minutes: int = 10
    pending_claim_ttl_minutes: int = 10
    # Aşama 5: cihazdan aktarılan dosyalar diske parçalı (chunk) yazılır; sabit 25 MB sınırı yok.
    # max_file_bytes yine de aşırı büyük/bozuk isteklere karşı bir üst sınırdır (ortam değişkeniyle ayarlanabilir).
    upload_dir: str = "uploads"
    max_file_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB üst sınır
    max_chunk_bytes: int = 8 * 1024 * 1024  # tek PUT isteğinde en fazla 8 MB
    device_file_quota_bytes: int = 5 * 1024 * 1024 * 1024  # cihaz başına 5 GB
    max_files_per_device: int = 2000
    upload_session_ttl_hours: int = 48
    reset_ttl_minutes: int = 30
    online_window_seconds: int = 120
    # Aşama 4: panelde "yeni sürüm var" uyarısı için güncel kabul edilen istemci sürümü (boşsa gösterilmez).
    latest_app_version: str = ""
    # Aşama 8: konum geçmişi saklama süresi (gün). Modül kapanınca tüm geçmiş zaten silinir.
    location_history_retention_days: int = 30
    usage_retention_days: int = 90

    max_failed_logins: int = 5
    lockout_minutes: int = 15

    # Rate limit (istek / saniye penceresi)
    rl_login: tuple[int, int] = (10, 60)
    rl_register: tuple[int, int] = (5, 3600)
    rl_reset: tuple[int, int] = (5, 3600)
    rl_pair_claim: tuple[int, int] = (10, 60)
    rl_agent: tuple[int, int] = (120, 60)
    rl_api: tuple[int, int] = (300, 60)

    @property
    def is_prod(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.secret_key:
        if s.is_prod:
            raise RuntimeError("MDM_SECRET_KEY production ortamında zorunludur.")
        s.secret_key = secrets.token_urlsafe(48)
        log.warning("MDM_SECRET_KEY tanımlı değil; geliştirme için geçici anahtar üretildi "
                    "(yeniden başlatınca oturumlar geçersiz olur).")
    elif len(s.secret_key) < 32:
        raise RuntimeError("MDM_SECRET_KEY en az 32 karakter olmalıdır.")
    if s.is_prod and not s.cookie_secure:
        raise RuntimeError("Production ortamında MDM_COOKIE_SECURE=true olmalıdır.")
    return s
