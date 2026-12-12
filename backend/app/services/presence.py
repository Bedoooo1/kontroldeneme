"""Çevrimiçi/çevrimdışı geçişlerini tespit edip panele iter."""
import asyncio
import logging
import uuid

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Device
from app.services.common import is_online, push_device

log = logging.getLogger("mdm.presence")
_state: dict[uuid.UUID, bool] = {}


async def sweep_once() -> None:
    async with SessionLocal() as db:
        devices = (await db.scalars(select(Device).where(Device.status == "active"))).all()
        seen = set()
        for d in devices:
            seen.add(d.id)
            now_online = is_online(d)
            before = _state.get(d.id)
            _state[d.id] = now_online
            if before is not None and before != now_online:
                await push_device(d)
        for gone in set(_state) - seen:
            _state.pop(gone, None)


async def run_forever(interval: int = 20) -> None:
    while True:
        try:
            await sweep_once()
        except Exception:  # noqa: BLE001
            log.exception("presence sweep failed")
        await asyncio.sleep(interval)
