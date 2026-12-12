"""Panel WebSocket bağlantı yöneticisi (süreç içi; çoklu worker için Redis pub/sub gerekir)."""
import uuid
from collections import defaultdict

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self._conns: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)

    def add(self, user_id: uuid.UUID, ws: WebSocket) -> None:
        self._conns[user_id].add(ws)

    def remove(self, user_id: uuid.UUID, ws: WebSocket) -> None:
        self._conns[user_id].discard(ws)
        if not self._conns[user_id]:
            self._conns.pop(user_id, None)

    async def send_user(self, user_id: uuid.UUID, message: dict) -> None:
        for ws in list(self._conns.get(user_id, ())):
            try:
                await ws.send_json(message)
            except Exception:
                self.remove(user_id, ws)

    def has_listeners(self, user_id: uuid.UUID) -> bool:
        return bool(self._conns.get(user_id))


hub = Hub()
