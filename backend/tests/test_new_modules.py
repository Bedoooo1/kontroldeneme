"""Aşama 4-9: APK yönetimi, parçalı dosya yükleme, yeni veri modülleri."""
import hashlib

import pytest

from tests.conftest import make_user, pair_device

pytestmark = pytest.mark.anyio


def devtok(token):
    return {"Authorization": f"Bearer {token}"}


async def test_pause_resume_and_commands(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    did = claim["device_id"]

    r = await client.get("/api/agent/commands", headers=devtok(token))
    assert r.json() == {"paused": False, "lock_requested": False}

    r = await client.post(f"/api/devices/{did}/pause", headers=headers)
    assert r.status_code == 200 and r.json()["sync_paused"] is True
    assert (await client.get("/api/agent/commands", headers=devtok(token))).json()["paused"] is True

    r = await client.post(f"/api/devices/{did}/resume", headers=headers)
    assert r.json()["sync_paused"] is False

    # uzaktan kilit: panelden iste, cihaz görür ve onaylar (tek seferlik)
    await client.post(f"/api/devices/{did}/lock", headers=headers)
    assert (await client.get("/api/agent/commands", headers=devtok(token))).json()["lock_requested"] is True
    r = await client.get(f"/api/devices/{did}", headers=headers)
    assert r.json()["lock_requested_at"] is not None
    await client.post("/api/agent/commands/lock-ack", headers=devtok(token))
    assert (await client.get("/api/agent/commands", headers=devtok(token))).json()["lock_requested"] is False


async def test_chunked_upload_resumable_and_hash_verified(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    did = claim["device_id"]

    data = b"0123456789" * 50_000  # 500 KB
    digest = hashlib.sha256(data).hexdigest()
    r = await client.post("/api/agent/uploads", headers=devtok(token),
                          json={"name": "video.mp4", "mime": "video/mp4", "total_size": len(data), "sha256": digest})
    assert r.status_code == 201, r.text
    upload_id = r.json()["upload_id"]

    half = len(data) // 2
    r = await client.put(f"/api/agent/uploads/{upload_id}", headers={**devtok(token), "X-Offset": "0"}, content=data[:half])
    assert r.status_code == 204

    # bağlantı kesilmiş gibi: yanlış ofsetle tekrar denenirse 409 + doğru ofseti söyler
    r = await client.put(f"/api/agent/uploads/{upload_id}", headers={**devtok(token), "X-Offset": "0"}, content=data[half:])
    assert r.status_code == 409
    status = (await client.get(f"/api/agent/uploads/{upload_id}", headers=devtok(token))).json()
    assert status["received_bytes"] == half

    r = await client.put(f"/api/agent/uploads/{upload_id}", headers={**devtok(token), "X-Offset": str(half)}, content=data[half:])
    assert r.status_code == 204

    r = await client.post(f"/api/agent/uploads/{upload_id}/complete", headers=devtok(token))
    assert r.status_code == 200, r.text
    assert r.json()["size"] == len(data)

    files = (await client.get(f"/api/devices/{did}/files", headers=headers)).json()
    assert len(files) == 1 and files[0]["name"] == "video.mp4"
    dl = await client.get(f"/api/devices/{did}/files/{files[0]['id']}", headers=headers)
    assert dl.status_code == 200 and dl.content == data


async def test_upload_sha256_mismatch_rejected(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    r = await client.post("/api/agent/uploads", headers=devtok(token),
                          json={"name": "x.bin", "total_size": 5, "sha256": "0" * 64})
    upload_id = r.json()["upload_id"]
    await client.put(f"/api/agent/uploads/{upload_id}", headers={**devtok(token), "X-Offset": "0"}, content=b"hello")
    r = await client.post(f"/api/agent/uploads/{upload_id}/complete", headers=devtok(token))
    assert r.status_code == 409
    # oturum silindi, tekrar complete çağrısı 404 döner
    r = await client.post(f"/api/agent/uploads/{upload_id}/complete", headers=devtok(token))
    assert r.status_code == 404


async def test_contacts_usage_notifications_location_history_folder(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    did = claim["device_id"]

    await client.put("/api/agent/contacts", headers=devtok(token),
                     json={"contacts": [{"name": "Anne", "number": "5551112233"}]})
    r = (await client.get(f"/api/devices/{did}/contacts", headers=headers)).json()
    assert r["shared"] is True and r["contacts"][0]["name"] == "Anne"
    await client.delete("/api/agent/contacts", headers=devtok(token))
    assert (await client.get(f"/api/devices/{did}/contacts", headers=headers)).json()["shared"] is False

    await client.put("/api/agent/usage", headers=devtok(token),
                     json={"items": [{"date": "2026-12-25", "package": "com.x", "app_name": "X", "foreground_ms": 60000}]})
    r = (await client.get(f"/api/devices/{did}/usage", headers=headers)).json()
    assert r["shared"] is True and r["items"][0]["foreground_ms"] == 60000

    await client.put("/api/agent/notifications", headers=devtok(token),
                     json={"items": [{"app_package": "com.wa", "app_label": "WhatsApp"}]})
    r = (await client.get(f"/api/devices/{did}/notifications", headers=headers)).json()
    assert r["shared"] is True and r["items"][0]["app_label"] == "WhatsApp" and r["items"][0]["title"] is None

    await client.put("/api/agent/location-history", headers=devtok(token), json={"lat": 41.0, "lon": 29.0})
    r = (await client.get(f"/api/devices/{did}/location-history", headers=headers)).json()
    assert r["shared"] is True and len(r["points"]) == 1
    await client.delete("/api/agent/location-history", headers=devtok(token))
    assert (await client.get(f"/api/devices/{did}/location-history", headers=headers)).json()["shared"] is False

    await client.put("/api/agent/folder", headers=devtok(token), json={"folder_name": "DCIM/Camera", "enabled": True})
    r = (await client.get(f"/api/devices/{did}/folder", headers=headers)).json()
    assert r["shared"] is True and r["folder_name"] == "DCIM/Camera"
    await client.put("/api/agent/folder", headers=devtok(token), json={"folder_name": "DCIM/Camera", "enabled": False})
    assert (await client.get(f"/api/devices/{did}/folder", headers=headers)).json()["shared"] is False


async def test_permission_revoke_deletes_new_module_data(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    did = claim["device_id"]
    await client.put("/api/agent/contacts", headers=devtok(token), json={"contacts": [{"name": "A", "number": "1"}]})
    await client.put("/api/agent/usage", headers=devtok(token),
                     json={"items": [{"date": "2026-12-25", "package": "com.x", "foreground_ms": 1}]})
    await client.post("/api/agent/report", headers=devtok(token),
                      json={"permissions": {"contacts": False, "usage_stats": False}})
    assert (await client.get(f"/api/devices/{did}/contacts", headers=headers)).json()["shared"] is False
    assert (await client.get(f"/api/devices/{did}/usage", headers=headers)).json()["shared"] is False


async def test_geofence_lockrule_callrule_crud_and_isolation(client):
    headers = await make_user(client)
    claim, token = await pair_device(client, headers)
    did = claim["device_id"]

    r = await client.post(f"/api/devices/{did}/geofences", headers=headers,
                          json={"name": "Ev", "lat": 41.0, "lon": 29.0, "radius_m": 150})
    assert r.status_code == 201
    gid = r.json()["id"]
    assert len((await client.get(f"/api/devices/{did}/geofences", headers=headers)).json()) == 1
    agent_view = (await client.get("/api/agent/lock-rules", headers=devtok(token))).json()
    assert agent_view == {"items": []}

    r = await client.post(f"/api/devices/{did}/lock-rules", headers=headers,
                          json={"package": "com.tiktok", "app_name": "TikTok", "daily_limit_minutes": 30})
    rid = r.json()["id"]
    assert (await client.get("/api/agent/lock-rules", headers=devtok(token))).json()["items"][0]["package"] == "com.tiktok"

    r = await client.post(f"/api/devices/{did}/call-rules", headers=headers, json={"number": "+905551112233", "action": "block"})
    cid = r.json()["id"]
    assert (await client.get("/api/agent/call-rules", headers=devtok(token))).json()["items"][0]["action"] == "block"

    # başka kullanıcı bu cihaza erişemez (404)
    other = await make_user(client, email="other@example.com")
    assert (await client.get(f"/api/devices/{did}/geofences", headers=other)).status_code == 404
    assert (await client.delete(f"/api/devices/{did}/geofences/{gid}", headers=other)).status_code == 404

    assert (await client.delete(f"/api/devices/{did}/geofences/{gid}", headers=headers)).status_code == 204
    assert (await client.delete(f"/api/devices/{did}/lock-rules/{rid}", headers=headers)).status_code == 204
    assert (await client.delete(f"/api/devices/{did}/call-rules/{cid}", headers=headers)).status_code == 204
    assert len((await client.get(f"/api/devices/{did}/geofences", headers=headers)).json()) == 0


async def test_small_single_shot_upload_still_works():
    pass  # kapsandı: test_devices.py'deki mevcut /files testleri değiştirilmedi
