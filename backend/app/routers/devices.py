from datetime import timedelta

import os
import re
from urllib.parse import quote
import uuid as _uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core import security as sec
from app.core.config import get_settings
from app.core.ratelimit import rate_limit
from app.db import get_db
from app.deps import current_user, owned_device
from app.models import (AuditLog, Device, DeviceApps, DeviceCallRule, DeviceContact, DeviceEvent, DeviceFile,
                        DeviceFolder, DeviceGeofence, DeviceLocation, DeviceLocationPoint, DeviceLockRule,
                        DeviceMetric, DeviceNotification, DeviceRequest, DeviceUsage, PairingCode, User, utcnow)
from app.schemas import (AppsOut, CallRuleIn, CallRuleOut, ContactsOut, DeviceFolderOut, GeofenceIn, GeofenceOut,
                         LocationHistoryOut, LocationHistoryPoint, LockRuleIn, LockRuleOut, NotificationList,
                         NotificationOut, RequestCreate, RequestOut, FileOut, LocationOut, AuditOut, DashboardOut,
                         DeviceOut, DeviceRename, EventOut, MetricOut, PairingCodeOut, UsageList, UsageOut)
from app.services.common import add_event, audit, device_out, is_online, push_device

s = get_settings()
router = APIRouter(tags=["devices"], dependencies=[Depends(rate_limit("api", lambda: s.rl_api))])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    devices = (await db.scalars(select(Device).where(Device.user_id == user.id))).all()
    active = [d for d in devices if d.status == "active"]
    online = sum(1 for d in active if is_online(d))
    batt = [d.battery_level for d in active if d.battery_level is not None]
    return DashboardOut(
        total=len(active), online=online, offline=len(active) - online,
        pending=sum(1 for d in devices if d.status == "pending"),
        revoked=sum(1 for d in devices if d.status == "revoked"),
        avg_battery=round(sum(batt) / len(batt), 1) if batt else None,
        low_battery=sum(1 for b in batt if b <= 20),
        storage_total=sum(d.storage_total or 0 for d in active),
        storage_free=sum(d.storage_free or 0 for d in active))


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Device).where(Device.user_id == user.id)
                             .order_by(Device.created_at.desc()))).all()
    return [device_out(d) for d in rows]


@router.post("/devices/pairing-codes", response_model=PairingCodeOut, status_code=201,
             dependencies=[Depends(rate_limit("paircode", lambda: (10, 600)))])
async def create_pairing_code(request: Request, user: User = Depends(current_user),
                              db: AsyncSession = Depends(get_db)):
    code = sec.generate_pairing_code()
    expires = utcnow() + timedelta(minutes=s.pairing_ttl_minutes)
    db.add(PairingCode(user_id=user.id, key_id=user.pairing_key_id,
                       code_hash=sec.pairing_code_hash(code), expires_at=expires))
    audit(db, request, user.id, "pairing_code_created")
    await db.commit()
    return PairingCodeOut(code=code, expires_at=expires)  # Düz kod yalnızca burada gösterilir


@router.post("/devices/pairing-key/rotate", status_code=204)
async def rotate_pairing_key(request: Request, user: User = Depends(current_user),
                             db: AsyncSession = Depends(get_db)):
    """Eşleştirme anahtarını yeniler; açıktaki tüm kodlar geçersiz olur."""
    import uuid

    user.pairing_key_id = uuid.uuid4()
    await db.execute(delete(PairingCode).where(PairingCode.user_id == user.id, PairingCode.used_at.is_(None)))
    audit(db, request, user.id, "pairing_key_rotated")
    await db.commit()


@router.get("/devices/{device_id}", response_model=DeviceOut)
async def get_device(device: Device = Depends(owned_device)):
    return device_out(device)


@router.patch("/devices/{device_id}", response_model=DeviceOut)
async def rename_device(body: DeviceRename, request: Request, device: Device = Depends(owned_device),
                        db: AsyncSession = Depends(get_db)):
    old, device.name = device.name, body.name
    add_event(db, device, "renamed", f"{old} → {body.name}")
    audit(db, request, device.user_id, "device_renamed", str(device.id))
    await db.commit()
    await push_device(device)
    return device_out(device)


async def _decide(db, request, device: Device, action: str) -> Device:
    if device.status != "pending":
        raise HTTPException(409, "Yalnızca bekleyen eşleştirme istekleri işlenebilir.")
    if device.claim_expires_at and device.claim_expires_at <= utcnow():
        raise HTTPException(410, "Eşleştirme isteğinin süresi doldu.")
    device.status = "active" if action == "approve" else "rejected"
    device.claim_expires_at = None
    add_event(db, device, "approved" if action == "approve" else "rejected")
    audit(db, request, device.user_id, f"device_{action}d", str(device.id))
    await db.commit()
    await push_device(device)
    return device


@router.post("/devices/{device_id}/approve", response_model=DeviceOut)
async def approve(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return device_out(await _decide(db, request, device, "approve"))


@router.post("/devices/{device_id}/reject", response_model=DeviceOut)
async def reject(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return device_out(await _decide(db, request, device, "reject"))


@router.post("/devices/{device_id}/revoke", response_model=DeviceOut)
async def revoke(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    """Bağlantıyı/eşleştirmeyi iptal eder: cihaz token'ı anında geçersiz olur."""
    if device.status in ("revoked", "rejected"):
        raise HTTPException(409, "Cihaz zaten bağlı değil.")
    device.status, device.token_hash, device.poll_hash = "revoked", None, None
    device.token_prev_hash = device.token_prev_until = None
    device.revoked_at = utcnow()
    await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
    await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id))
    await db.execute(delete(DeviceContact).where(DeviceContact.device_id == device.id))
    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id))
    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id))
    await db.execute(delete(DeviceFolder).where(DeviceFolder.device_id == device.id))
    add_event(db, device, "revoked")
    audit(db, request, device.user_id, "device_revoked", str(device.id))
    await db.commit()
    await push_device(device)
    return device_out(device)


@router.delete("/devices/{device_id}", status_code=204)
async def delete_device(request: Request, device: Device = Depends(owned_device),
                        db: AsyncSession = Depends(get_db)):
    if device.status == "active":
        raise HTTPException(409, "Önce bağlantıyı iptal edin.")
    await db.execute(delete(DeviceMetric).where(DeviceMetric.device_id == device.id))
    await db.execute(delete(DeviceEvent).where(DeviceEvent.device_id == device.id))
    await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
    await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id))
    await db.execute(delete(DeviceContact).where(DeviceContact.device_id == device.id))
    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id))
    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id))
    await db.execute(delete(DeviceFolder).where(DeviceFolder.device_id == device.id))
    await db.execute(delete(DeviceGeofence).where(DeviceGeofence.device_id == device.id))
    await db.execute(delete(DeviceLockRule).where(DeviceLockRule.device_id == device.id))
    await db.execute(delete(DeviceCallRule).where(DeviceCallRule.device_id == device.id))
    rows = (await db.scalars(select(DeviceFile).where(DeviceFile.device_id == device.id))).all()
    for r in rows:
        if r.storage_path:
            try:
                os.remove(r.storage_path)
            except OSError:
                pass
    await db.execute(delete(DeviceFile).where(DeviceFile.device_id == device.id))
    audit(db, request, device.user_id, "device_deleted", str(device.id))
    await db.delete(device)
    await db.commit()


@router.post("/devices/{device_id}/pause", response_model=DeviceOut)
async def pause_device(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    """Bakım modu: cihaz veri göndermeyi durdurur ama servis/bildirim görünür kalır (gizlenmez)."""
    device.sync_paused = True
    add_event(db, device, "sync_paused")
    audit(db, request, device.user_id, "device_sync_paused", str(device.id))
    await db.commit()
    await push_device(device)
    return device_out(device)


@router.post("/devices/{device_id}/resume", response_model=DeviceOut)
async def resume_device(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    device.sync_paused = False
    add_event(db, device, "sync_resumed")
    audit(db, request, device.user_id, "device_sync_resumed", str(device.id))
    await db.commit()
    await push_device(device)
    return device_out(device)


@router.post("/devices/{device_id}/lock", status_code=204)
async def request_lock(request: Request, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    """Uzaktan ekran kilitleme isteği (yalnız kilitleme; kaldırma engeli YOK). Cihaz bunu bir sonraki
    eşitlemede görüp uygular; yalnızca kullanıcı telefonda cihaz yöneticisini etkinleştirmişse çalışır."""
    if device.status != "active":
        raise HTTPException(409, "Cihaz etkin değil.")
    device.lock_requested_at = utcnow()
    audit(db, request, device.user_id, "device_lock_requested", str(device.id))
    await db.commit()
    await push_device(device)


@router.get("/devices/{device_id}/events", response_model=list[EventOut])
async def device_events(limit: int = Query(50, ge=1, le=200), device: Device = Depends(owned_device),
                        db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(DeviceEvent).where(DeviceEvent.device_id == device.id)
                             .order_by(DeviceEvent.id.desc()).limit(limit))).all()


@router.get("/devices/{device_id}/metrics", response_model=list[MetricOut])
async def device_metrics(hours: int = Query(24, ge=1, le=24 * 30), device: Device = Depends(owned_device),
                         db: AsyncSession = Depends(get_db)):
    since = utcnow() - timedelta(hours=hours)
    rows = (await db.scalars(select(DeviceMetric).where(DeviceMetric.device_id == device.id,
                                                        DeviceMetric.ts >= since)
                             .order_by(DeviceMetric.ts.desc()).limit(2000))).all()
    return list(reversed(rows))


@router.get("/devices/{device_id}/apps", response_model=AppsOut)
async def device_apps(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    row = await db.get(DeviceApps, device.id)
    if row is None:
        return AppsOut(shared=False)
    return AppsOut(shared=True, updated_at=row.updated_at, apps=sorted(row.apps, key=lambda a: (a["name"] or a["package"]).lower()))


@router.get("/devices/{device_id}/location", response_model=LocationOut)
async def device_location(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    row = await db.get(DeviceLocation, device.id)
    if row is None:
        return LocationOut(shared=False)
    return LocationOut(shared=True, lat=row.lat, lon=row.lon, accuracy=row.accuracy,
                       captured_at=row.captured_at, updated_at=row.updated_at)


@router.get("/devices/{device_id}/location-history", response_model=LocationHistoryOut)
async def device_location_history(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id)
                             .order_by(DeviceLocationPoint.captured_at.desc()).limit(2000))).all()
    return LocationHistoryOut(shared=bool(rows), retention_days=s.location_history_retention_days,
                              points=[LocationHistoryPoint(lat=r.lat, lon=r.lon, accuracy=r.accuracy,
                                                           captured_at=r.captured_at) for r in reversed(rows)])


@router.get("/devices/{device_id}/contacts", response_model=ContactsOut)
async def device_contacts(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    row = await db.get(DeviceContact, device.id)
    if row is None:
        return ContactsOut(shared=False)
    return ContactsOut(shared=True, updated_at=row.updated_at,
                       contacts=sorted(row.contacts, key=lambda c: (c.get("name") or c.get("number") or "").lower()))


@router.get("/devices/{device_id}/usage", response_model=UsageList)
async def device_usage(days: int = Query(7, ge=1, le=90), device: Device = Depends(owned_device),
                       db: AsyncSession = Depends(get_db)):
    since = (utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = (await db.scalars(select(DeviceUsage).where(DeviceUsage.device_id == device.id, DeviceUsage.date >= since)
                             .order_by(DeviceUsage.date.desc()))).all()
    return UsageList(shared=bool(rows),
                     items=[UsageOut(date=r.date, package=r.package, app_name=r.app_name,
                                     foreground_ms=r.foreground_ms) for r in rows])


@router.get("/devices/{device_id}/notifications", response_model=NotificationList)
async def device_notifications(limit: int = Query(100, ge=1, le=500), device: Device = Depends(owned_device),
                               db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(DeviceNotification).where(DeviceNotification.device_id == device.id)
                             .order_by(DeviceNotification.id.desc()).limit(limit))).all()
    return NotificationList(shared=bool(rows),
                            items=[NotificationOut(app_package=r.app_package, app_label=r.app_label,
                                                   title=r.title, posted_at=r.posted_at) for r in rows])


@router.get("/devices/{device_id}/folder", response_model=DeviceFolderOut)
async def device_folder(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    row = await db.get(DeviceFolder, device.id)
    if row is None or not row.enabled:
        return DeviceFolderOut(shared=False)
    return DeviceFolderOut(shared=True, folder_name=row.folder_name, updated_at=row.updated_at)


@router.get("/devices/{device_id}/geofences", response_model=list[GeofenceOut])
async def list_geofences(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(DeviceGeofence).where(DeviceGeofence.device_id == device.id)
                             .order_by(DeviceGeofence.created_at.desc()))).all()


@router.post("/devices/{device_id}/geofences", response_model=GeofenceOut, status_code=201)
async def create_geofence(body: GeofenceIn, request: Request, device: Device = Depends(owned_device),
                          db: AsyncSession = Depends(get_db)):
    row = DeviceGeofence(device_id=device.id, user_id=device.user_id, **body.model_dump())
    db.add(row)
    await db.flush()
    audit(db, request, device.user_id, "geofence_created", str(row.id))
    await db.commit()
    await push_device(device)
    return row


@router.delete("/devices/{device_id}/geofences/{geofence_id}", status_code=204)
async def delete_geofence(geofence_id: _uuid.UUID, request: Request, device: Device = Depends(owned_device),
                          db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(DeviceGeofence).where(DeviceGeofence.id == geofence_id, DeviceGeofence.device_id == device.id))
    if row is None:
        raise HTTPException(404, "Bölge bulunamadı.")
    audit(db, request, device.user_id, "geofence_deleted", str(geofence_id))
    await db.delete(row)
    await db.commit()
    await push_device(device)


@router.get("/devices/{device_id}/lock-rules", response_model=list[LockRuleOut])
async def list_lock_rules(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(DeviceLockRule).where(DeviceLockRule.device_id == device.id)
                             .order_by(DeviceLockRule.created_at.desc()))).all()


@router.post("/devices/{device_id}/lock-rules", response_model=LockRuleOut, status_code=201)
async def create_lock_rule(body: LockRuleIn, request: Request, device: Device = Depends(owned_device),
                           db: AsyncSession = Depends(get_db)):
    row = DeviceLockRule(device_id=device.id, user_id=device.user_id, **body.model_dump())
    db.add(row)
    await db.flush()
    audit(db, request, device.user_id, "lock_rule_created", str(row.id))
    await db.commit()
    await push_device(device)
    return row


@router.delete("/devices/{device_id}/lock-rules/{rule_id}", status_code=204)
async def delete_lock_rule(rule_id: _uuid.UUID, request: Request, device: Device = Depends(owned_device),
                          db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(DeviceLockRule).where(DeviceLockRule.id == rule_id, DeviceLockRule.device_id == device.id))
    if row is None:
        raise HTTPException(404, "Kural bulunamadı.")
    audit(db, request, device.user_id, "lock_rule_deleted", str(rule_id))
    await db.delete(row)
    await db.commit()
    await push_device(device)


@router.get("/devices/{device_id}/call-rules", response_model=list[CallRuleOut])
async def list_call_rules(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(DeviceCallRule).where(DeviceCallRule.device_id == device.id)
                             .order_by(DeviceCallRule.created_at.desc()))).all()


@router.post("/devices/{device_id}/call-rules", response_model=CallRuleOut, status_code=201)
async def create_call_rule(body: CallRuleIn, request: Request, device: Device = Depends(owned_device),
                           db: AsyncSession = Depends(get_db)):
    row = DeviceCallRule(device_id=device.id, user_id=device.user_id, **body.model_dump())
    db.add(row)
    await db.flush()
    audit(db, request, device.user_id, "call_rule_created", str(row.id))
    await db.commit()
    await push_device(device)
    return row


@router.delete("/devices/{device_id}/call-rules/{rule_id}", status_code=204)
async def delete_call_rule(rule_id: _uuid.UUID, request: Request, device: Device = Depends(owned_device),
                          db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(DeviceCallRule).where(DeviceCallRule.id == rule_id, DeviceCallRule.device_id == device.id))
    if row is None:
        raise HTTPException(404, "Kural bulunamadı.")
    audit(db, request, device.user_id, "call_rule_deleted", str(rule_id))
    await db.delete(row)
    await db.commit()
    await push_device(device)


@router.get("/devices/{device_id}/files", response_model=list[FileOut])
async def list_files(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(DeviceFile).where(DeviceFile.device_id == device.id)
                             .order_by(DeviceFile.created_at.desc()))).all()


async def _file_of(db: AsyncSession, device: Device, file_id: _uuid.UUID, with_data: bool = False) -> DeviceFile:
    q = select(DeviceFile).where(DeviceFile.id == file_id, DeviceFile.device_id == device.id)
    if with_data:
        q = q.options(undefer(DeviceFile.data))
    row = await db.scalar(q)
    if row is None:
        raise HTTPException(404, "Dosya bulunamadı.")
    return row


@router.get("/devices/{device_id}/files/{file_id}")
async def download_file(file_id: _uuid.UUID, request: Request, device: Device = Depends(owned_device),
                        db: AsyncSession = Depends(get_db)):
    meta = await _file_of(db, device, file_id)
    row = meta if meta.storage_path else await _file_of(db, device, file_id, with_data=True)
    safe = re.sub(r'[^\w.\- ]', "_", row.name, flags=re.ASCII) or "dosya"
    utf8 = quote(row.name, safe="")
    headers = {"Content-Disposition": f"attachment; filename=\"{safe}\"; filename*=UTF-8''{utf8}",
              "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
    audit(db, request, device.user_id, "file_downloaded", str(row.id))
    await db.commit()
    # Her zaman indirme olarak ve sabit türle sunulur: tarayıcıda içerik çalıştırılmaz.
    if row.storage_path:
        if not os.path.exists(row.storage_path):
            raise HTTPException(404, "Dosya diskte bulunamadı.")
        return FileResponse(row.storage_path, media_type="application/octet-stream", headers=headers)
    return Response(content=row.data, media_type="application/octet-stream", headers=headers)


@router.delete("/devices/{device_id}/files/{file_id}", status_code=204)
async def delete_file(file_id: _uuid.UUID, request: Request, device: Device = Depends(owned_device),
                      db: AsyncSession = Depends(get_db)):
    row = await _file_of(db, device, file_id)
    await db.delete(row)
    audit(db, request, device.user_id, "file_deleted", str(file_id))
    await db.commit()


REQUEST_TTL = timedelta(hours=24)


@router.post("/devices/{device_id}/requests", response_model=RequestOut, status_code=201)
async def create_request(body: RequestCreate, request: Request, device: Device = Depends(owned_device),
                         db: AsyncSession = Depends(get_db)):
    """Cihaz sahibinden fotoğraf/dosya ister. İstek yalnızca cihazda bildirim olarak çıkar; sahibi onaylamadıkça veri gelmez."""
    if device.status != "active":
        raise HTTPException(409, "Cihaz etkin değil.")
    await db.execute(select(Device.id).where(Device.id == device.id).with_for_update())  # eşzamanlı POST'ları sıraya sok
    pending = await db.scalar(select(func.count(DeviceRequest.id)).where(
        DeviceRequest.device_id == device.id, DeviceRequest.status == "pending",
        DeviceRequest.created_at > utcnow() - REQUEST_TTL))
    if pending >= 3:
        raise HTTPException(409, "Bekleyen en fazla 3 istek olabilir. Birini iptal edin ya da yanıtlanmasını bekleyin.")
    row = DeviceRequest(device_id=device.id, user_id=device.user_id, kind=body.kind, note=body.note.strip())
    db.add(row)
    add_event(db, device, "request_created", body.kind)
    audit(db, request, device.user_id, "request_created", f"{device.id}:{body.kind}")
    await db.commit()
    return row


@router.get("/devices/{device_id}/requests", response_model=list[RequestOut])
async def list_requests(device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(DeviceRequest).where(DeviceRequest.device_id == device.id)
                             .order_by(DeviceRequest.created_at.desc()).limit(20))).all()
    for r in rows:  # süresi dolanları göster (kayıt agent tarafında da güncellenir)
        if r.status == "pending" and r.created_at <= utcnow() - REQUEST_TTL:
            r.status = "expired"
    return rows


@router.delete("/devices/{device_id}/requests/{request_id}", status_code=204)
async def cancel_request(request_id: _uuid.UUID, device: Device = Depends(owned_device), db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(DeviceRequest).where(DeviceRequest.id == request_id, DeviceRequest.device_id == device.id))
    if row is None:
        raise HTTPException(404, "İstek bulunamadı.")
    if row.status == "pending":
        row.status, row.resolved_at = "cancelled", utcnow()
        await db.commit()


@router.get("/audit", response_model=list[AuditOut])
async def audit_log(limit: int = Query(100, ge=1, le=500), user: User = Depends(current_user),
                    db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(AuditLog).where(AuditLog.user_id == user.id)
                             .order_by(AuditLog.id.desc()).limit(limit))).all()
