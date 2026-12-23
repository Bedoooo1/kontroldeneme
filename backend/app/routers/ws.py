import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.db import SessionLocal
from app.deps import user_from_access_token
from app.services.hub import hub

router = APIRouter()


@router.websocket("/ws/panel")
async def panel_ws(ws: WebSocket):
    """İlk mesaj {"type":"auth","token":<access>} olmalı (token URL'de taşınmaz).
    İstemci ~30 sn'de bir {"type":"ping"} gönderir; her ping'de oturum yeniden doğrulanır."""
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=5)
    except WebSocketDisconnect:
        return  # istemci kimlik doğrulamadan önce ayrıldı (ör. sayfa yeniden yüklendi)
    except Exception:  # noqa: BLE001
        await ws.close(code=4401)
        return
    async with SessionLocal() as db:
        res = await user_from_access_token(
            db, first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None)
    if not res:
        await ws.close(code=4401)
        return
    user = res[0]
    hub.add(user.id, ws)
    await ws.send_json({"type": "ready"})
    try:
        while True:
            msg = await asyncio.wait_for(ws.receive_json(), timeout=75)
            if not isinstance(msg, dict) or msg.get("type") != "ping":
                await ws.close(code=4400)  # bilinmeyen mesaj: zaman aşımı sıfırlanmasın
                break
            async with SessionLocal() as db:
                # Oturum iptal edildiyse bağlantıyı kes; istemci yenileme token'ı ile yeniden auth olur
                if not await user_from_access_token(db, msg.get("token") or first["token"]):
                    await ws.close(code=4401)
                    break
            await ws.send_json({"type": "pong"})
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        hub.remove(user.id, ws)
