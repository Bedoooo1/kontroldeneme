import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["MDM_DATABASE_URL"] = os.environ.get("MDM_TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")
os.environ["MDM_SECRET_KEY"] = "test-secret-key-test-secret-key-0123456789"

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.core.ratelimit import limiter  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app import models  # noqa: E402,F401
from app.services import presence  # noqa: E402

PASSWORD = "Sup3r-Secret-Pass!"


@pytest.fixture(autouse=True)
async def fresh_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    limiter.reset()
    presence._state.clear()
    yield
    # Her testten sonra havuzdaki bağlantıları bu testin event loop'u içindeyken
    # kapat; aksi halde bir sonraki testin (pytest-asyncio her testte yeni bir
    # event loop açar) farklı bir loop'ta bu bağlantıyı kapatmaya çalışması
    # asyncpg ile "attached to a different loop" hatasına yol açıyor (yalnızca
    # Postgres + QueuePool'da görülür, SQLite/NullPool'da görülmez).
    await engine.dispose()


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def make_user(client, email="a@example.com", password=PASSWORD):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def pair_device(client, headers, name="Ev Telefonu", approve=True):
    """Panel kodu üretir, cihaz talep eder, (isteğe bağlı) onaylanır, cihaz token'ını döner."""
    code = (await client.post("/api/devices/pairing-codes", headers=headers)).json()["code"]
    r = await client.post("/api/agent/pair", json={"code": code, "device_name": name, "model": "Pixel 8",
                                                   "manufacturer": "Google", "android_version": "15"})
    assert r.status_code == 201, r.text
    claim = r.json()
    if not approve:
        return claim, None
    r = await client.post(f"/api/devices/{claim['device_id']}/approve", headers=headers)
    assert r.status_code == 200, r.text
    r = await client.get("/api/agent/pair/status", params={"device_id": claim["device_id"]},
                         headers={"X-Poll-Secret": claim["poll_secret"]})
    assert r.json()["status"] == "active"
    return claim, r.json()["device_token"]
