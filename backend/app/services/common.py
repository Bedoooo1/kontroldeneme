from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.ratelimit import client_ip
from app.models import AuditLog, Device, DeviceEvent, utcnow
from app.schemas import DeviceOut
from app.services.hub import hub


def audit(db: AsyncSession, request: Request | None, user_id, action: str,
          target: str = "", meta: dict | None = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, target=target,
                    ip=client_ip(request) if request else "", meta=meta or {}))


def add_event(db: AsyncSession, device: Device, type_: str, detail: str = "") -> None:
    db.add(DeviceEvent(device_id=device.id, user_id=device.user_id, type=type_, detail=detail[:255]))


def is_online(device: Device, now: datetime | None = None) -> bool:
    if device.status != "active" or not device.last_seen_at:
        return False
    now = now or utcnow()
    return now - device.last_seen_at <= timedelta(seconds=get_settings().online_window_seconds)


def device_out(device: Device) -> DeviceOut:
    out = DeviceOut.model_validate(device)
    out.online = is_online(device)
    latest = get_settings().latest_app_version
    out.update_available = bool(latest and device.app_version and device.app_version != latest)
    return out


async def push_device(device: Device, kind: str = "device_update") -> None:
    await hub.send_user(device.user_id, {"type": kind, "device": device_out(device).model_dump(mode="json")})
