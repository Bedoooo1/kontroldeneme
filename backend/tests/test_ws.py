"""WebSocket: senkron TestClient ile (ayrı event loop)."""
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from tests.conftest import PASSWORD


def _login(c, email):
    c.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    return {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]}


def test_ws_requires_auth_and_pushes_updates_only_to_owner():
    import asyncio
    from app.db import Base, engine
    from app.core.ratelimit import limiter

    async def reset():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    engine.sync_engine.dispose(close=False)  # önceki testlerin event loop'una ait bağlantıları bırak
    asyncio.run(reset())
    engine.sync_engine.dispose(close=False)  # havuz bağlantıları başka event loop'a ait olamaz
    limiter.reset()

    with TestClient(app) as c:
        ha, hb = _login(c, "a@example.com"), _login(c, "b@example.com")
        # Geçersiz token
        with c.websocket_connect("/api/ws/panel") as ws:
            ws.send_json({"type": "auth", "token": "bad"})
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_json()
            assert e.value.code == 4401
        with c.websocket_connect("/api/ws/panel") as wa, c.websocket_connect("/api/ws/panel") as wb:
            wa.send_json({"type": "auth", "token": ha["Authorization"][7:]})
            wb.send_json({"type": "auth", "token": hb["Authorization"][7:]})
            assert wa.receive_json() == {"type": "ready"} and wb.receive_json() == {"type": "ready"}
            code = c.post("/api/devices/pairing-codes", headers=ha).json()["code"]
            c.post("/api/agent/pair", json={"code": code, "model": "Pixel"})
            msg = wa.receive_json()
            assert msg["type"] == "device_update" and msg["device"]["status"] == "pending"
            wb.send_json({"type": "ping"})
            assert wb.receive_json() == {"type": "pong"}  # B, A'nın olayını görmedi
    engine.sync_engine.dispose(close=False)
