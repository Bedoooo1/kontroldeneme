import base64
import hashlib
import hmac
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_ph = PasswordHasher()
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 0/O, 1/I karışmaz
# Sabit zamanlı yanıt için sahte hash (kullanıcı yoksa da doğrulama yapılır)
_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    try:
        return _ph.verify(hashed or _DUMMY_HASH, pw) and hashed is not None
    except (VerificationError, InvalidHashError):
        return False


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


# ---- JWT ----
def _encode(payload: dict, ttl: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {**payload, "iat": now, "exp": now + ttl, "jti": uuid.uuid4().hex}
    return jwt.encode(payload, get_settings().secret_key, algorithm="HS256")


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    s = get_settings()
    return _encode({"sub": str(user_id), "sid": str(session_id), "typ": "access"},
                   timedelta(minutes=s.access_ttl_minutes))


def create_mfa_token(user_id: uuid.UUID) -> str:
    s = get_settings()
    return _encode({"sub": str(user_id), "typ": "mfa"}, timedelta(minutes=s.mfa_token_ttl_minutes))


def decode_token(token: str, typ: str) -> dict | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return data if data.get("typ") == typ else None


# ---- Hassas veri şifreleme (TOTP sırrı) ----
def _fernet() -> Fernet:
    key = hashlib.sha256(("totp:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


# ---- TOTP ----
def verify_totp(secret: str, code: str, last_counter: int) -> int | None:
    """Doğruysa eşleşen sayaç değerini döner; tekrar kullanımı (replay) engeller."""
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret)
    now = int(time.time())
    for step in (-1, 0, 1):
        t = now + step * 30
        counter = t // 30
        if counter > last_counter and hmac.compare_digest(totp.at(t), code):
            return counter
    return None


# ---- 2FA kurtarma kodları ----
_RC_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_recovery_codes(n: int = 8) -> list[str]:
    return ["".join(secrets.choice(_RC_ALPHABET) for _ in range(10)) for _ in range(n)]


def format_recovery_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def recovery_hash(code: str) -> str:
    return sha256("".join(c for c in code.upper() if c in _RC_ALPHABET))


# ---- Eşleştirme kodu ----
def generate_pairing_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_pairing_code(code: str) -> str:
    return "".join(c for c in code.upper() if c in _ALPHABET)


def pairing_code_hash(code: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, ("pair:" + normalize_pairing_code(code)).encode(), hashlib.sha256).hexdigest()
