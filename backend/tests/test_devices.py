from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Device, PairingCode, utcnow
from tests.conftest import make_user, pair_device


async def test_full_pairing_flow(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h, approve=False)
    # Onay öncesi cihaz yetkisiz
    assert (await client.post("/api/agent/heartbeat", headers={"Authorization": "Bearer nope"})).status_code == 401
    st = await client.get("/api/agent/pair/status", params={"device_id": claim["device_id"]},
                          headers={"X-Poll-Secret": claim["poll_secret"]})
    assert st.json() == {"status": "pending", "device_token": None}
    # Yanlış poll sırrı
    st = await client.get("/api/agent/pair/status", params={"device_id": claim["device_id"]},
                          headers={"X-Poll-Secret": "wrong"})
    assert st.status_code == 404
    devices = (await client.get("/api/devices", headers=h)).json()
    assert devices[0]["status"] == "pending"
    await client.post(f"/api/devices/{claim['device_id']}/approve", headers=h)
    st = await client.get("/api/agent/pair/status", params={"device_id": claim["device_id"]},
                          headers={"X-Poll-Secret": claim["poll_secret"]})
    tok = st.json()["device_token"]
    assert st.json()["status"] == "active" and tok.startswith("dvc_")
    # Token yalnızca bir kez teslim edilir (poll sırrı iptal)
    st2 = await client.get("/api/agent/pair/status", params={"device_id": claim["device_id"]},
                           headers={"X-Poll-Secret": claim["poll_secret"]})
    assert st2.status_code == 404
    assert (await client.post("/api/agent/heartbeat", headers={"Authorization": f"Bearer {tok}"})).status_code == 204


async def test_pairing_code_single_use_expiry_and_garbage(client):
    h = await make_user(client)
    code = (await client.post("/api/devices/pairing-codes", headers=h)).json()["code"]
    payload = {"code": code, "model": "Pixel"}
    assert (await client.post("/api/agent/pair", json=payload)).status_code == 201
    assert (await client.post("/api/agent/pair", json=payload)).status_code == 400  # tek kullanım
    assert (await client.post("/api/agent/pair", json={"code": "AAAA-BBBB"})).status_code == 400
    code2 = (await client.post("/api/devices/pairing-codes", headers=h)).json()["code"]
    async with SessionLocal() as db:
        pc = (await db.scalars(select(PairingCode).where(PairingCode.used_at.is_(None)))).one()
        assert pc.code_hash != code2  # düz kod saklanmaz
        pc.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    assert (await client.post("/api/agent/pair", json={"code": code2})).status_code == 400  # süresi dolmuş


async def test_pairing_key_rotation_invalidates_codes(client):
    h = await make_user(client)
    code = (await client.post("/api/devices/pairing-codes", headers=h)).json()["code"]
    assert (await client.post("/api/devices/pairing-key/rotate", headers=h)).status_code == 204
    assert (await client.post("/api/agent/pair", json={"code": code})).status_code == 400


async def test_claim_rate_limited(client):
    codes = [(await client.post("/api/agent/pair", json={"code": f"AAAA-BBB{i % 8 + 2}"})).status_code
             for i in range(12)]
    assert 429 in codes


async def test_pending_claim_expires(client):
    h = await make_user(client)
    claim, _ = await pair_device(client, h, approve=False)
    async with SessionLocal() as db:
        d = await db.get(Device, __import__("uuid").UUID(claim["device_id"]))
        d.claim_expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    r = await client.post(f"/api/devices/{claim['device_id']}/approve", headers=h)
    assert r.status_code == 410


async def test_user_isolation(client):
    ha = await make_user(client, "a@example.com")
    claim, token = await pair_device(client, ha)
    did = claim["device_id"]
    hb = await make_user(client, "b@example.com")
    assert (await client.get("/api/devices", headers=hb)).json() == []
    for method, url in [("get", f"/api/devices/{did}"), ("patch", f"/api/devices/{did}"),
                        ("post", f"/api/devices/{did}/revoke"), ("delete", f"/api/devices/{did}"),
                        ("get", f"/api/devices/{did}/events"), ("get", f"/api/devices/{did}/metrics"),
                        ("post", f"/api/devices/{did}/approve")]:
        kw = {"json": {"name": "hack"}} if method == "patch" else {}
        r = await getattr(client, method)(url, headers=hb, **kw)
        assert r.status_code == 404, (method, url, r.status_code)
    dash = (await client.get("/api/dashboard", headers=hb)).json()
    assert dash["total"] == 0
    # B'nin kodu A'nın cihazını etkilemez; A'nın verisi bozulmadı
    assert (await client.get(f"/api/devices/{did}", headers=ha)).json()["name"] == "Ev Telefonu"


async def test_report_dashboard_and_metrics(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h)
    dh = {"Authorization": f"Bearer {token}"}
    r = await client.post("/api/agent/report", headers=dh, json={
        "battery_level": 15, "battery_charging": False, "storage_total": 128_000_000_000,
        "storage_free": 40_000_000_000, "network_type": "wifi", "app_version": "0.1.0",
        "permissions": {"location": True, "camera": False}})
    assert r.status_code == 204
    assert (await client.post("/api/agent/report", headers=dh, json={"battery_level": 101})).status_code == 422
    assert (await client.post("/api/agent/report", headers=dh,
                              json={"permissions": {"root": True}})).status_code == 422
    d = (await client.get(f"/api/devices/{claim['device_id']}", headers=h)).json()
    assert d["online"] and d["battery_level"] == 15 and d["permissions"]["location"] is True
    dash = (await client.get("/api/dashboard", headers=h)).json()
    assert dash["total"] == 1 and dash["online"] == 1 and dash["low_battery"] == 1
    assert dash["storage_total"] == 128_000_000_000
    metrics = (await client.get(f"/api/devices/{claim['device_id']}/metrics", headers=h)).json()
    assert len(metrics) == 1 and metrics[0]["battery_level"] == 15
    events = (await client.get(f"/api/devices/{claim['device_id']}/events", headers=h)).json()
    assert any(e["type"] == "permission_changed" for e in events)


async def test_offline_after_window(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h)
    async with SessionLocal() as db:
        d = await db.get(Device, __import__("uuid").UUID(claim["device_id"]))
        d.last_seen_at = utcnow() - timedelta(minutes=10)
        await db.commit()
    assert (await client.get(f"/api/devices/{claim['device_id']}", headers=h)).json()["online"] is False
    dash = (await client.get("/api/dashboard", headers=h)).json()
    assert dash["offline"] == 1 and dash["online"] == 0


async def test_revoke_blocks_device_immediately(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h)
    dh = {"Authorization": f"Bearer {token}"}
    assert (await client.post("/api/agent/heartbeat", headers=dh)).status_code == 204
    assert (await client.post(f"/api/devices/{claim['device_id']}/revoke", headers=h)).status_code == 200
    assert (await client.post("/api/agent/heartbeat", headers=dh)).status_code == 401
    assert (await client.post("/api/agent/report", headers=dh, json={"battery_level": 5})).status_code == 401
    assert (await client.delete(f"/api/devices/{claim['device_id']}", headers=h)).status_code == 204
    assert (await client.get("/api/devices", headers=h)).json() == []


async def test_device_unpair_and_rename_and_audit(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h)
    r = await client.patch(f"/api/devices/{claim['device_id']}", headers=h, json={"name": "  İş Telefonu "})
    assert r.json()["name"] == "İş Telefonu"
    assert (await client.patch(f"/api/devices/{claim['device_id']}", headers=h, json={"name": "  "})).status_code == 422
    assert (await client.post("/api/agent/unpair", headers={"Authorization": f"Bearer {token}"})).status_code == 204
    assert (await client.get(f"/api/devices/{claim['device_id']}", headers=h)).json()["status"] == "revoked"
    actions = {a["action"] for a in (await client.get("/api/audit", headers=h)).json()}
    assert {"login", "pairing_code_created", "device_approved", "device_renamed",
            "device_unpaired_by_device"} <= actions


async def test_device_token_cannot_use_panel_api_and_vice_versa(client):
    h = await make_user(client)
    claim, token = await pair_device(client, h)
    assert (await client.get("/api/devices", headers={"Authorization": f"Bearer {token}"})).status_code == 401
    assert (await client.post("/api/agent/heartbeat", headers=h)).status_code == 401


async def test_app_list_share_isolation_and_removal(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    # Paylaşılmadan önce: liste yok
    assert (await client.get(f"/api/devices/{did}/apps", headers=h)).json() == {"shared": False, "updated_at": None, "apps": []}
    apps = [{"package": "com.b", "name": "Beta", "version": "1"}, {"package": "com.a", "name": "alfa", "version": "2"},
            {"package": "com.a", "name": "alfa", "version": "2"}]  # yinelenen paket tekilleştirilir
    assert (await client.put("/api/agent/apps", json={"apps": apps}, headers=dh)).status_code == 204
    out = (await client.get(f"/api/devices/{did}/apps", headers=h)).json()
    assert out["shared"] and [a["package"] for a in out["apps"]] == ["com.a", "com.b"]
    # Başka kullanıcı göremez (404), cihaz tokenı panel ucunu kullanamaz
    h2 = await make_user(client, email="b@example.com")
    assert (await client.get(f"/api/devices/{did}/apps", headers=h2)).status_code == 404
    assert (await client.get(f"/api/devices/{did}/apps", headers=dh)).status_code == 401
    # Panel tokenı cihaz ucunu kullanamaz; geçersiz yük reddedilir
    assert (await client.put("/api/agent/apps", json={"apps": []}, headers=h)).status_code == 401
    assert (await client.put("/api/agent/apps", json={"apps": [{"package": ""}]}, headers=dh)).status_code == 422
    # Paylaşım kapatılınca silinir
    assert (await client.delete("/api/agent/apps", headers=dh)).status_code == 204
    assert (await client.get(f"/api/devices/{did}/apps", headers=h)).json()["shared"] is False
    # Bağlantı iptalinde de silinir
    await client.put("/api/agent/apps", json={"apps": apps}, headers=dh)
    await client.post(f"/api/devices/{did}/revoke", headers=h)
    assert (await client.get(f"/api/devices/{did}/apps", headers=h)).json()["shared"] is False


async def test_location_share_isolation_validation_and_removal(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    assert (await client.get(f"/api/devices/{did}/location", headers=h)).json()["shared"] is False
    fut = 4102444800000  # gelecekteki zaman damgası şimdiye sıkıştırılır
    assert (await client.put("/api/agent/location", headers=dh,
                             json={"lat": 41.01, "lon": 28.97, "accuracy": 12.5, "captured_at_ms": fut})).status_code == 204
    out = (await client.get(f"/api/devices/{did}/location", headers=h)).json()
    assert out["shared"] and out["lat"] == 41.01 and out["lon"] == 28.97 and out["captured_at"] <= out["updated_at"]
    # Üzerine yazar (geçmiş yok)
    await client.put("/api/agent/location", headers=dh, json={"lat": 40.0, "lon": 29.0})
    assert (await client.get(f"/api/devices/{did}/location", headers=h)).json()["lat"] == 40.0
    # Geçersiz değerler, yetkisiz ve başka kullanıcı
    assert (await client.put("/api/agent/location", headers=dh, json={"lat": 91, "lon": 0})).status_code == 422
    assert (await client.put("/api/agent/location", headers=dh, json={"lat": 0, "lon": 181})).status_code == 422
    assert (await client.put("/api/agent/location", headers=h, json={"lat": 1, "lon": 1})).status_code == 401
    h2 = await make_user(client, email="b@example.com")
    assert (await client.get(f"/api/devices/{did}/location", headers=h2)).status_code == 404
    # Paylaşım kapatılınca ve bağlantı iptalinde silinir
    assert (await client.delete("/api/agent/location", headers=dh)).status_code == 204
    assert (await client.get(f"/api/devices/{did}/location", headers=h)).json()["shared"] is False
    await client.put("/api/agent/location", headers=dh, json={"lat": 1, "lon": 1})
    await client.post(f"/api/devices/{did}/revoke", headers=h)
    assert (await client.get(f"/api/devices/{did}/location", headers=h)).json()["shared"] is False


async def test_file_upload_download_isolation_limits(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    data = b"merhaba dunya" * 100
    r = await client.put("/api/agent/files", content=data, headers={**dh, "X-File-Name": "..%2F..%2Fetc%2Frapor%C3%BC.txt",
                                                                      "Content-Type": "text/plain"})
    assert r.status_code == 201, r.text
    f = r.json()
    assert "/" not in f["name"] and "\\" not in f["name"] and f["size"] == len(data)
    listing = (await client.get(f"/api/devices/{did}/files", headers=h)).json()
    assert [x["id"] for x in listing] == [f["id"]] and "data" not in listing[0]
    dl = await client.get(f"/api/devices/{did}/files/{f['id']}", headers=h)
    assert dl.status_code == 200 and dl.content == data
    assert dl.headers["content-type"] == "application/octet-stream" and "attachment" in dl.headers["content-disposition"]
    # Başka kullanıcı: 404; cihaz tokenı panel ucunu kullanamaz; panel tokenı yükleyemez
    h2 = await make_user(client, email="b@example.com")
    assert (await client.get(f"/api/devices/{did}/files/{f['id']}", headers=h2)).status_code == 404
    assert (await client.get(f"/api/devices/{did}/files", headers=h2)).status_code == 404
    assert (await client.get(f"/api/devices/{did}/files/{f['id']}", headers=dh)).status_code == 401
    assert (await client.put("/api/agent/files", content=b"x", headers=h)).status_code == 401
    # Boş gövde ve boyut sınırı
    assert (await client.put("/api/agent/files", content=b"", headers=dh)).status_code == 422
    from app.core.config import get_settings
    st = get_settings(); old = st.max_file_bytes; st.max_file_bytes = 10
    try:
        assert (await client.put("/api/agent/files", content=b"x" * 11, headers=dh)).status_code == 413
    finally:
        st.max_file_bytes = old
    # Silme
    assert (await client.delete(f"/api/devices/{did}/files/{f['id']}", headers=h)).status_code == 204
    assert (await client.get(f"/api/devices/{did}/files/{f['id']}", headers=h)).status_code == 404


async def test_requests_flow_and_isolation(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    r = await client.post(f"/api/devices/{did}/requests", json={"kind": "photo", "note": "Kapı önü"}, headers=h)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    rid = r.json()["id"]
    assert (await client.post(f"/api/devices/{did}/requests", json={"kind": "video"}, headers=h)).status_code == 422
    # Cihaz bekleyen isteği görür; başka kullanıcı/panel tokenı göremez
    items = (await client.get("/api/agent/requests", headers=dh)).json()["items"]
    assert [i["id"] for i in items] == [rid]
    assert (await client.get("/api/agent/requests", headers=h)).status_code == 401
    h2 = await make_user(client, email="b@example.com")
    assert (await client.get(f"/api/devices/{did}/requests", headers=h2)).status_code == 404
    assert (await client.post(f"/api/devices/{did}/requests", json={"kind": "file"}, headers=h2)).status_code == 404
    assert (await client.delete(f"/api/devices/{did}/requests/{rid}", headers=h2)).status_code == 404
    # En fazla 3 bekleyen
    for _ in range(2):
        assert (await client.post(f"/api/devices/{did}/requests", json={"kind": "file"}, headers=h)).status_code == 201
    assert (await client.post(f"/api/devices/{did}/requests", json={"kind": "file"}, headers=h)).status_code == 409
    # Dosya gönderimi isteği kapatır
    up = await client.put("/api/agent/files", content=b"jpg", headers={**dh, "X-File-Name": "a.jpg", "X-Request-Id": rid})
    assert up.status_code == 201
    st = {i["id"]: i for i in (await client.get(f"/api/devices/{did}/requests", headers=h)).json()}
    assert st[rid]["status"] == "done" and st[rid]["file_id"] == up.json()["id"]
    # Reddetme ve iptal
    others = [i["id"] for i in st.values() if i["status"] == "pending"]
    assert (await client.post(f"/api/agent/requests/{others[0]}/decline", headers=dh)).status_code == 204
    assert (await client.post(f"/api/agent/requests/{others[0]}/decline", headers=dh)).status_code == 404
    assert (await client.delete(f"/api/devices/{did}/requests/{others[1]}", headers=h)).status_code == 204
    left = (await client.get("/api/agent/requests", headers=dh)).json()["items"]
    assert left == []


async def test_device_token_rotation_grace_and_revoke(client):
    from datetime import timedelta
    from sqlalchemy import update
    from app.db import SessionLocal
    from app.models import Device, utcnow
    h = await make_user(client)
    claim, old = await pair_device(client, h)
    did, oh = claim["device_id"], {"Authorization": f"Bearer {old}"}
    r = await client.post("/api/agent/rotate-token", headers=oh)
    assert r.status_code == 200
    new = r.json()["device_token"]
    assert new != old and new.startswith("dvc_")
    nh = {"Authorization": f"Bearer {new}"}
    assert (await client.get("/api/agent/requests", headers=nh)).status_code == 200
    assert (await client.get("/api/agent/requests", headers=oh)).status_code == 200   # kısa süreli tolerans
    # Tolerans bitince eski token geçersiz
    async with SessionLocal() as db:
        await db.execute(update(Device).values(token_prev_until=utcnow() - timedelta(seconds=1)))
        await db.commit()
    assert (await client.get("/api/agent/requests", headers=oh)).status_code == 401
    assert (await client.get("/api/agent/requests", headers=nh)).status_code == 200
    # Panel yetkisiyle döndürme yapılamaz; iptalde yeni token da geçersiz
    assert (await client.post("/api/agent/rotate-token", headers=h)).status_code == 401
    assert (await client.post(f"/api/devices/{did}/revoke", headers=h)).status_code == 200
    assert (await client.get("/api/agent/requests", headers=nh)).status_code == 401


async def test_download_non_latin1_filename_and_rotate_with_stale_token(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    r = await client.put("/api/agent/files", content=b"abc", headers={**dh, "X-File-Name": "%C5%9Fablon%20%E6%97%A5.pdf"})
    assert r.status_code == 201, r.text
    dl = await client.get(f"/api/devices/{did}/files/{r.json()['id']}", headers=h)
    assert dl.status_code == 200 and dl.content == b"abc"          # eskiden 500 veriyordu
    assert "filename*=UTF-8''%C5%9Fablon%20%E6%97%A5.pdf" in dl.headers["content-disposition"]
    # Eski (tolerans penceresindeki) token yeni token alamaz
    new = (await client.post("/api/agent/rotate-token", headers=dh)).json()["device_token"]
    assert (await client.get("/api/agent/requests", headers=dh)).status_code == 200
    assert (await client.post("/api/agent/rotate-token", headers=dh)).status_code == 401
    assert (await client.post("/api/agent/rotate-token", headers={"Authorization": f"Bearer {new}"})).status_code == 200


async def test_permission_revoked_in_report_deletes_server_data(client):
    h = await make_user(client)
    claim, tok = await pair_device(client, h)
    did, dh = claim["device_id"], {"Authorization": f"Bearer {tok}"}
    await client.post("/api/agent/report", json={"permissions": {"app_list": True, "location": True}}, headers=dh)
    await client.put("/api/agent/apps", json={"apps": [{"package": "com.a", "name": "A", "version": "1"}]}, headers=dh)
    await client.put("/api/agent/location", json={"lat": 41.0, "lon": 29.0, "accuracy": 5}, headers=dh)
    await client.post("/api/agent/report", json={"permissions": {"app_list": False, "location": False}}, headers=dh)
    assert (await client.get(f"/api/devices/{did}/apps", headers=h)).json()["shared"] is False
    assert (await client.get(f"/api/devices/{did}/location", headers=h)).json()["shared"] is False


async def test_pairing_code_atomic_single_use(client):
    import asyncio
    h = await make_user(client)
    code = (await client.post("/api/devices/pairing-codes", headers=h)).json()["code"]
    rs = await asyncio.gather(*[client.post("/api/agent/pair", json={"code": code}) for _ in range(4)])
    assert sorted(r.status_code for r in rs).count(201) == 1
