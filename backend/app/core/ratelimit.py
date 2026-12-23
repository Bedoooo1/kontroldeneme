"""Kayan pencere hız sınırlayıcı (süreç içi).

Not: Tek worker için yeterlidir. Çoklu worker/instance için Redis tabanlı
bir backend gerekir (PROJECT_STATUS.md'de takip ediliyor).
"""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._hits.clear()

    def check(self, key: str, limit: int, window: int) -> None:
        now = time.monotonic()
        q = self._hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        self._calls = getattr(self, "_calls", 0) + 1
        if self._calls % 1000 == 0:  # bellek: boş kovaları süpür
            for k in [k for k, v in self._hits.items() if not v and k != key]:
                del self._hits[k]
        if len(q) >= limit:
            retry = max(1, int(window - (now - q[0])))
            raise HTTPException(429, "Çok fazla istek. Lütfen biraz bekleyin.",
                                headers={"Retry-After": str(retry)})
        q.append(now)


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(name: str, getter):
    """FastAPI dependency fabrikası; getter() -> (limit, window)."""

    async def dep(request: Request) -> None:
        limit, window = getter()
        limiter.check(f"{name}:{client_ip(request)}", limit, window)

    return dep
