import uuid

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token, sha256
from app.db import get_db
from app.models import AuthSession, Device, User, utcnow


def _unauth() -> HTTPException:
    return HTTPException(401, "Kimlik doğrulama gerekli.", headers={"WWW-Authenticate": "Bearer"})


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


async def user_from_access_token(db: AsyncSession, token: str | None) -> tuple[User, AuthSession] | None:
    """Erişim token'ını ve oturumun hâlâ geçerli olduğunu (iptal edilmemiş) doğrular."""
    data = decode_token(token, "access") if token else None
    if not data:
        return None
    try:
        uid, sid = uuid.UUID(data["sub"]), uuid.UUID(data["sid"])
    except (KeyError, ValueError):
        return None
    sess = await db.get(AuthSession, sid)
    if not sess or sess.user_id != uid or sess.revoked_at or sess.expires_at <= utcnow():
        return None
    user = await db.get(User, uid)
    if not user or not user.is_active:
        return None
    return user, sess


async def current_auth(authorization: str | None = Header(default=None),
                       db: AsyncSession = Depends(get_db)) -> tuple[User, AuthSession]:
    res = await user_from_access_token(db, _bearer(authorization))
    if not res:
        raise _unauth()
    return res


async def current_user(auth: tuple[User, AuthSession] = Depends(current_auth)) -> User:
    return auth[0]


async def current_device(request: Request, authorization: str | None = Header(default=None),
                         db: AsyncSession = Depends(get_db)) -> Device:
    token = _bearer(authorization)
    if not token:
        raise _unauth()
    h = sha256(token)
    device = await db.scalar(select(Device).where(
        Device.status == "active",
        or_(Device.token_hash == h, and_(Device.token_prev_hash == h, Device.token_prev_until > utcnow()))))
    if not device:
        raise _unauth()
    return device


async def owned_device(device_id: uuid.UUID, user: User = Depends(current_user),
                       db: AsyncSession = Depends(get_db)) -> Device:
    """Sahiplik kontrolü: başkasının cihazı için varlığı sızdırmadan 404 döner."""
    device = await db.get(Device, device_id)
    if not device or device.user_id != user.id:
        raise HTTPException(404, "Cihaz bulunamadı.")
    return device
