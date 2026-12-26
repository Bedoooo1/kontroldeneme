"""Android istemcisinin kullandığı uçlar. Cihaz yalnızca kullanıcı panelde onaylayınca token alır."""
import hashlib
import hmac
import os
import re
import uuid
from pathlib import Path
from urllib.parse import unquote
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security as sec
from app.core.config import get_settings
from app.core.ratelimit import rate_limit
from app.db import get_db
from app.deps import current_device
from app.models import (Device, DeviceApps, DeviceCallRule, DeviceContact, DeviceFile, DeviceFolder,
                        DeviceLocation, DeviceLocationPoint, DeviceLockRule, DeviceMetric,
                        DeviceNotification, DeviceRequest, DeviceUpload, DeviceUsage, PairingCode, utcnow)
from app.schemas import (AppsIn, CommandsOut, ContactsIn, DeviceFolderIn, FileOut, LocationIn, NotificationsIn,
                         RequestItems, PairClaimIn, PairClaimOut, PairStatusOut, ReportIn,
                         UploadCreateIn, UploadCreateOut, UploadStatusOut, UsageIn)
from app.services.common import add_event, audit, push_device

s = get_settings()
router = APIRouter(prefix="/agent", tags=["agent"])


def _upload_root() -> Path:
    p = Path(s.upload_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


@router.post("/pair", response_model=PairClaimOut, status_code=201,
             dependencies=[Depends(rate_limit("pair", lambda: s.rl_pair_claim))])
async def claim(body: PairClaimIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Tek kullanımlık kodla eşleştirme isteği başlatır; cihaz henüz yetkili DEĞİLDİR."""
    pc = await db.scalar(select(PairingCode).where(PairingCode.code_hash == sec.pairing_code_hash(body.code)))
    from app.models import User  # yerel import: döngüsel bağımlılığı önler

    user = await db.get(User, pc.user_id) if pc else None
    if (not pc or pc.used_at or pc.expires_at <= utcnow() or not user or not user.is_active
            or pc.key_id != user.pairing_key_id):
        raise HTTPException(400, "Eşleştirme kodu geçersiz veya süresi dolmuş.")
    # Tek kullanım, atomik: eşzamanlı iki istekten yalnızca biri kodu tüketir.
    won = await db.execute(update(PairingCode).where(PairingCode.id == pc.id, PairingCode.used_at.is_(None))
                           .values(used_at=utcnow()))
    if won.rowcount != 1:
        raise HTTPException(400, "Eşleştirme kodu geçersiz veya süresi dolmuş.")
    poll_secret = sec.new_token(32)
    device = Device(user_id=pc.user_id, name=(body.device_name or body.model or "Yeni Cihaz").strip()[:80],
                    status="pending", poll_hash=sec.sha256(poll_secret),
                    claim_expires_at=utcnow() + timedelta(minutes=s.pending_claim_ttl_minutes),
                    model=body.model, manufacturer=body.manufacturer,
                    android_version=body.android_version, app_version=body.app_version)
    db.add(device)
    await db.flush()
    add_event(db, device, "pair_requested", f"{body.manufacturer} {body.model}".strip())
    audit(db, request, pc.user_id, "device_pair_requested", str(device.id))
    await db.commit()
    await push_device(device)
    return PairClaimOut(device_id=device.id, poll_secret=poll_secret,
                        expires_in=s.pending_claim_ttl_minutes * 60)


@router.get("/pair/status", response_model=PairStatusOut,
            dependencies=[Depends(rate_limit("pairstat", lambda: s.rl_agent))])
async def pair_status(device_id: uuid.UUID = Query(...), x_poll_secret: str = Header(...),
                      db: AsyncSession = Depends(get_db)):
    """Cihaz onayı bekler. Token yalnızca bir kez, onaylandıktan sonraki ilk sorguda döner."""
    d = await db.get(Device, device_id)
    if not d or not d.poll_hash or not hmac.compare_digest(d.poll_hash, sec.sha256(x_poll_secret)):
        raise HTTPException(404, "Eşleştirme bulunamadı.")
    if d.status == "pending":
        if d.claim_expires_at and d.claim_expires_at <= utcnow():
            return PairStatusOut(status="expired")
        return PairStatusOut(status="pending")
    if d.status == "active" and d.token_hash is None:
        token = "dvc_" + sec.new_token(48)
        d.token_hash = sec.sha256(token)
        d.poll_hash = None  # poll sırrı tek amaçlıdır
        d.last_seen_at = utcnow()
        await db.commit()
        await push_device(d)
        return PairStatusOut(status="active", device_token=token)
    return PairStatusOut(status=d.status if d.status in ("rejected", "revoked") else "active")


@router.post("/heartbeat", status_code=204,
             dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def heartbeat(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    was_online = bool(device.last_seen_at and utcnow() - device.last_seen_at
                      <= timedelta(seconds=s.online_window_seconds))
    device.last_seen_at = utcnow()
    await db.commit()
    if not was_online:
        await push_device(device)


@router.post("/report", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def report(body: ReportIn, request: Request, device: Device = Depends(current_device),
                 db: AsyncSession = Depends(get_db)):
    now = utcnow()
    for field in ("model", "manufacturer", "android_version", "app_version", "battery_level",
                  "battery_charging", "storage_total", "storage_free", "network_type"):
        value = getattr(body, field)
        if value is not None:
            setattr(device, field, value)
    if body.storage_free is not None and (device.storage_total or 0) and body.storage_free > device.storage_total:
        raise HTTPException(422, "Boş alan toplam alandan büyük olamaz.")
    if body.permissions is not None:
        changed = {k: v for k, v in body.permissions.items() if device.permissions.get(k) != v}
        for k, v in changed.items():
            add_event(db, device, "permission_changed", f"{k}: {'verildi' if v else 'geri alındı'}")
            if v is False:  # paylaşım kapandıysa sunucuda veri kalmaz
                if k == "app_list":
                    await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
                elif k == "location":
                    await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
                elif k == "location_history":
                    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id))
                elif k == "contacts":
                    await db.execute(delete(DeviceContact).where(DeviceContact.device_id == device.id))
                elif k == "usage_stats":
                    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id))
                elif k == "notifications":
                    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id))
                elif k == "storage_files":
                    await db.execute(delete(DeviceFolder).where(DeviceFolder.device_id == device.id))
        device.permissions = {**device.permissions, **body.permissions}
    prev_sync = device.last_sync_at
    device.last_seen_at = device.last_sync_at = now
    if prev_sync is None or now - prev_sync >= timedelta(seconds=55):
        db.add(DeviceMetric(device_id=device.id, ts=now, battery_level=device.battery_level,
                            storage_free=device.storage_free, storage_total=device.storage_total))
        await db.execute(delete(DeviceMetric).where(DeviceMetric.device_id == device.id,
                                                    DeviceMetric.ts < now - timedelta(days=35)))
    await db.commit()
    await push_device(device)


@router.post("/unpair", status_code=204)
async def unpair(request: Request, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Kullanıcı cihaz üzerinden bağlantıyı kaldırır (her zaman mümkün)."""
    device.status, device.token_hash, device.revoked_at = "revoked", None, utcnow()
    device.token_prev_hash = device.token_prev_until = None
    await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
    await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id))
    await db.execute(delete(DeviceContact).where(DeviceContact.device_id == device.id))
    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id))
    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id))
    await db.execute(delete(DeviceFolder).where(DeviceFolder.device_id == device.id))
    add_event(db, device, "unpaired_by_device")
    audit(db, request, device.user_id, "device_unpaired_by_device", str(device.id))
    await db.commit()
    await push_device(device)


@router.put("/apps", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_apps(body: AppsIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Cihaz sahibinin paylaşıma açtığı uygulama listesini (tamamını) değiştirir."""
    items = [a.model_dump() for a in {a.package: a for a in body.apps}.values()]
    row = await db.get(DeviceApps, device.id)
    if row is None:
        db.add(DeviceApps(device_id=device.id, user_id=device.user_id, apps=items, updated_at=utcnow()))
    else:
        row.apps, row.updated_at = items, utcnow()
    await db.commit()


@router.delete("/apps", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_apps(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Paylaşım kapatılınca sunucudaki liste silinir."""
    await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
    await db.commit()


@router.put("/location", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_location(body: LocationIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Cihaz sahibinin paylaşıma açtığı son konumu kaydeder (üzerine yazar; geçmiş tutulmaz)."""
    now = utcnow()
    cap = now
    if body.captured_at_ms is not None:
        try:
            cap = min(datetime.fromtimestamp(body.captured_at_ms / 1000, tz=timezone.utc), now)
        except (OverflowError, OSError, ValueError):
            raise HTTPException(422, "Geçersiz zaman damgası.")
    row = await db.get(DeviceLocation, device.id)
    if row is None:
        db.add(DeviceLocation(device_id=device.id, user_id=device.user_id, lat=body.lat, lon=body.lon,
                              accuracy=body.accuracy, captured_at=cap, updated_at=now))
    else:
        row.lat, row.lon, row.accuracy, row.captured_at, row.updated_at = body.lat, body.lon, body.accuracy, cap, now
    await db.commit()


@router.delete("/location", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_location(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
    await db.commit()


def _clean_name(raw: str) -> str:
    name = re.sub(r"[\x00-\x1f\x7f\\/]", "_", unquote(raw)).strip().strip(".")
    return name[:200] or "dosya"


async def _quota_check(db: AsyncSession, device: Device, extra: int) -> None:
    used, count = (await db.execute(select(func.coalesce(func.sum(DeviceFile.size), 0), func.count(DeviceFile.id))
                                    .where(DeviceFile.device_id == device.id))).one()
    if count >= s.max_files_per_device or used + extra > s.device_file_quota_bytes:
        raise HTTPException(409, "Bu cihaz için dosya kotası doldu. Panelden eski dosyaları silin.")


@router.put("/files", status_code=201, response_model=FileOut,
            dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_file(request: Request, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Küçük/tek parçalı dosyalar için basit yol (galeri seçicisinden tek dosya). Büyük/parçalı aktarım
    için /agent/uploads akışı kullanılır. İkisi de diske yazar, belleğe tamamını yüklemez."""
    limit = s.max_file_bytes
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > limit:
        raise HTTPException(413, f"Dosya en fazla {limit // (1024 * 1024)} MB olabilir.")
    await db.execute(select(Device.id).where(Device.id == device.id).with_for_update())
    device_dir = _upload_root() / str(device.id)
    device_dir.mkdir(parents=True, exist_ok=True)
    path = device_dir / f"{uuid.uuid4()}.bin"
    total = 0
    h = hashlib.sha256()
    with open(path, "wb") as f:
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit:
                f.close()
                os.remove(path)
                raise HTTPException(413, f"Dosya en fazla {limit // (1024 * 1024)} MB olabilir.")
            f.write(chunk)
            h.update(chunk)
    if total == 0:
        os.remove(path)
        raise HTTPException(422, "Boş dosya gönderilemez.")
    try:
        await _quota_check(db, device, total)
    except HTTPException:
        os.remove(path)
        raise
    row = DeviceFile(device_id=device.id, user_id=device.user_id, name=_clean_name(request.headers.get("x-file-name", "")),
                     mime=(request.headers.get("content-type") or "application/octet-stream")[:127],
                     size=total, storage_path=str(path), sha256=h.hexdigest())
    db.add(row)
    await db.flush()
    rid = request.headers.get("x-request-id")
    if rid:  # dosya, cihaz sahibinin kabul ettiği bir isteği karşılıyorsa isteği kapat
        try:
            req = await db.scalar(select(DeviceRequest).where(
                DeviceRequest.id == uuid.UUID(rid), DeviceRequest.device_id == device.id, DeviceRequest.status == "pending"))
        except ValueError:
            req = None
        if req is not None:
            req.status, req.resolved_at, req.file_id = "done", utcnow(), row.id
    add_event(db, device, "file_received", f"{row.name} ({total} bayt)")
    await db.commit()
    await push_device(device)
    return row


@router.post("/uploads", response_model=UploadCreateOut, status_code=201,
             dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def create_upload(body: UploadCreateIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Parçalı yükleme oturumu başlatır. Bağlantı kesilirse cihaz GET ile received_bytes'ı öğrenip
    PUT ile kaldığı yerden devam eder (chunk-based, akışla yazılır; dosya belleğe tamamen yüklenmez)."""
    if body.total_size and body.total_size > s.max_file_bytes:
        raise HTTPException(413, f"Dosya en fazla {s.max_file_bytes // (1024 * 1024)} MB olabilir.")
    await db.execute(select(Device.id).where(Device.id == device.id).with_for_update())
    await _quota_check(db, device, body.total_size or 0)
    # eski/yarım bırakılmış oturumları süpür
    stale = utcnow() - timedelta(hours=s.upload_session_ttl_hours)
    old = (await db.scalars(select(DeviceUpload).where(DeviceUpload.device_id == device.id, DeviceUpload.updated_at < stale))).all()
    for o in old:
        try:
            os.remove(o.storage_path)
        except OSError:
            pass
        await db.delete(o)
    upload_id = uuid.uuid4()
    device_dir = _upload_root() / str(device.id)
    device_dir.mkdir(parents=True, exist_ok=True)
    path = device_dir / f"{upload_id}.part"
    path.touch()
    row = DeviceUpload(id=upload_id, device_id=device.id, user_id=device.user_id,
                       name=_clean_name(body.name), mime=body.mime[:127], total_size=body.total_size,
                       sha256_expected=body.sha256, storage_path=str(path), request_id=body.request_id)
    db.add(row)
    await db.commit()
    return UploadCreateOut(upload_id=upload_id, received_bytes=0, chunk_max_bytes=s.max_chunk_bytes)


async def _upload_of(db: AsyncSession, device: Device, upload_id: uuid.UUID) -> DeviceUpload:
    row = await db.scalar(select(DeviceUpload).where(DeviceUpload.id == upload_id, DeviceUpload.device_id == device.id))
    if row is None:
        raise HTTPException(404, "Yükleme oturumu bulunamadı ya da süresi doldu. Yeniden başlatın.")
    return row


@router.get("/uploads/{upload_id}", response_model=UploadStatusOut,
            dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def upload_status(upload_id: uuid.UUID, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    row = await _upload_of(db, device, upload_id)
    return UploadStatusOut(upload_id=row.id, received_bytes=row.received_bytes, total_size=row.total_size)


@router.put("/uploads/{upload_id}", status_code=204,
            dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def upload_chunk(upload_id: uuid.UUID, request: Request, x_offset: int = Header(...),
                       device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Tek bir parçayı (chunk) belirtilen ofsete yazar. Ofset uyuşmazsa 409 döner; istemci GET ile
    gerçek received_bytes'ı alıp oradan devam eder (bağlantı kesilip yeniden denenen isteklerde güvenli)."""
    row = await _upload_of(db, device, upload_id)
    if x_offset != row.received_bytes:
        raise HTTPException(409, f"Ofset uyuşmuyor; sunucuda {row.received_bytes} bayt var.")
    data = await request.body()
    if len(data) == 0:
        raise HTTPException(422, "Boş parça gönderilemez.")
    if len(data) > s.max_chunk_bytes:
        raise HTTPException(413, f"Parça en fazla {s.max_chunk_bytes // (1024 * 1024)} MB olabilir.")
    new_total = row.received_bytes + len(data)
    if new_total > s.max_file_bytes or (row.total_size and new_total > row.total_size):
        raise HTTPException(413, "Dosya beklenen boyutu aşıyor.")
    await _quota_check(db, device, new_total - row.received_bytes)
    with open(row.storage_path, "r+b" if row.received_bytes else "wb") as f:
        f.seek(row.received_bytes)
        f.write(data)
    row.received_bytes = new_total
    row.updated_at = utcnow()
    await db.commit()


@router.post("/uploads/{upload_id}/complete", response_model=FileOut,
             dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def complete_upload(upload_id: uuid.UUID, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    row = await _upload_of(db, device, upload_id)
    if row.received_bytes == 0:
        raise HTTPException(422, "Boş dosya tamamlanamaz.")
    if row.total_size is not None and row.received_bytes != row.total_size:
        raise HTTPException(409, "Alınan bayt sayısı beklenenle eşleşmiyor.")
    if row.sha256_expected:
        h = hashlib.sha256()
        with open(row.storage_path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() != row.sha256_expected:
            try:
                os.remove(row.storage_path)
            except OSError:
                pass
            await db.delete(row)
            await db.commit()
            raise HTTPException(409, "Dosya bütünlüğü doğrulanamadı (sha256 uyuşmuyor). Yeniden yükleyin.")
    await db.execute(select(Device.id).where(Device.id == device.id).with_for_update())
    await _quota_check(db, device, row.received_bytes)
    final_path = row.storage_path[:-5] if row.storage_path.endswith(".part") else row.storage_path
    os.replace(row.storage_path, final_path)
    file_row = DeviceFile(device_id=device.id, user_id=device.user_id, name=row.name, mime=row.mime,
                          size=row.received_bytes, storage_path=final_path, sha256=row.sha256_expected)
    db.add(file_row)
    await db.flush()
    if row.request_id:
        req = await db.scalar(select(DeviceRequest).where(
            DeviceRequest.id == row.request_id, DeviceRequest.device_id == device.id, DeviceRequest.status == "pending"))
        if req is not None:
            req.status, req.resolved_at, req.file_id = "done", utcnow(), file_row.id
    add_event(db, device, "file_received", f"{file_row.name} ({file_row.size} bayt)")
    await db.delete(row)
    await db.commit()
    await push_device(device)
    return file_row


@router.delete("/uploads/{upload_id}", status_code=204)
async def cancel_upload(upload_id: uuid.UUID, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    row = await _upload_of(db, device, upload_id)
    try:
        os.remove(row.storage_path)
    except OSError:
        pass
    await db.delete(row)
    await db.commit()


@router.get("/commands", response_model=CommandsOut, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def commands(device: Device = Depends(current_device)) -> CommandsOut:
    """Cihazın her eşitlemede kontrol ettiği, panelden gelen tek seferlik komutlar (bakım modu, uzaktan kilit)."""
    return CommandsOut(paused=device.sync_paused, lock_requested=device.lock_requested_at is not None)


@router.post("/commands/lock-ack", status_code=204)
async def ack_lock(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Cihaz kilitleme komutunu uyguladıktan sonra çağırır; komut tek seferliktir."""
    device.lock_requested_at = None
    add_event(db, device, "locked_remotely")
    await db.commit()


@router.put("/contacts", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_contacts(body: ContactsIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    row = await db.get(DeviceContact, device.id)
    if row is None:
        row = DeviceContact(device_id=device.id, user_id=device.user_id)
        db.add(row)
    row.contacts, row.updated_at = [c.model_dump() for c in body.contacts], utcnow()
    await db.commit()


@router.delete("/contacts", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_contacts(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceContact).where(DeviceContact.device_id == device.id))
    await db.commit()


@router.put("/usage", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_usage(body: UsageIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Günlük uygulama kullanım özeti (üst üste yazılır: aynı cihaz+gün+paket güncellenir)."""
    for item in body.items:
        row = await db.scalar(select(DeviceUsage).where(DeviceUsage.device_id == device.id,
                                                        DeviceUsage.date == item.date, DeviceUsage.package == item.package))
        if row is None:
            row = DeviceUsage(device_id=device.id, user_id=device.user_id, date=item.date, package=item.package)
            db.add(row)
        row.app_name, row.foreground_ms, row.updated_at = item.app_name, item.foreground_ms, utcnow()
    cutoff = (utcnow() - timedelta(days=s.usage_retention_days)).strftime("%Y-%m-%d")
    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id, DeviceUsage.date < cutoff))
    await db.commit()


@router.delete("/usage", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_usage(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceUsage).where(DeviceUsage.device_id == device.id))
    await db.commit()


@router.put("/location-history", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_location_history(body: LocationIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Konum GEÇMİŞİ: yalnız kullanıcı bu ayrı modülü de açarsa, mevcut /location'a EK olarak çağrılır."""
    captured = (datetime.fromtimestamp(body.captured_at_ms / 1000, tz=timezone.utc)
                if body.captured_at_ms else utcnow())
    db.add(DeviceLocationPoint(device_id=device.id, user_id=device.user_id, lat=body.lat, lon=body.lon,
                               accuracy=body.accuracy, captured_at=captured))
    cutoff = utcnow() - timedelta(days=s.location_history_retention_days)
    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id,
                                                       DeviceLocationPoint.captured_at < cutoff))
    await db.commit()


@router.delete("/location-history", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_location_history(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceLocationPoint).where(DeviceLocationPoint.device_id == device.id))
    await db.commit()


@router.put("/notifications", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_notifications(body: NotificationsIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    for item in body.items:
        posted = (datetime.fromtimestamp(item.posted_at_ms / 1000, tz=timezone.utc)
                  if item.posted_at_ms else utcnow())
        db.add(DeviceNotification(device_id=device.id, user_id=device.user_id, app_package=item.app_package,
                                  app_label=item.app_label, title=item.title, posted_at=posted))
    cutoff = utcnow() - timedelta(days=s.usage_retention_days)
    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id,
                                                      DeviceNotification.posted_at < cutoff))
    await db.commit()


@router.delete("/notifications", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_notifications(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceNotification).where(DeviceNotification.device_id == device.id))
    await db.commit()


@router.get("/call-rules", dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def get_call_rules(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Çağrı filtreleme uygulasın diye cihaza panelde tanımlı kuralları verir (yalnız kullanıcı rolü verdiyse etkili)."""
    rows = (await db.scalars(select(DeviceCallRule).where(DeviceCallRule.device_id == device.id))).all()
    return {"items": [{"number": r.number, "action": r.action} for r in rows]}


@router.get("/lock-rules", dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def get_lock_rules(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(DeviceLockRule).where(DeviceLockRule.device_id == device.id,
                                                          DeviceLockRule.enabled == True))).all()  # noqa: E712
    return {"items": [{"package": r.package, "daily_limit_minutes": r.daily_limit_minutes,
                       "window_start": r.window_start, "window_end": r.window_end} for r in rows]}


@router.put("/folder", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_folder(body: DeviceFolderIn, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Kullanıcının SAF ile seçtiği, kalıcı erişimli TEK klasörün görünür adını kaydeder (içerik taranmaz)."""
    row = await db.get(DeviceFolder, device.id)
    if row is None:
        row = DeviceFolder(device_id=device.id, user_id=device.user_id)
        db.add(row)
    row.folder_name, row.enabled, row.updated_at = body.folder_name[:200], body.enabled, utcnow()
    add_event(db, device, "folder_access_changed", f"{'açıldı' if body.enabled else 'kapatıldı'}: {body.folder_name}")
    await db.commit()


@router.delete("/folder", status_code=204, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def delete_folder(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(DeviceFolder).where(DeviceFolder.device_id == device.id))
    await db.commit()


@router.get("/requests", response_model=RequestItems, dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def pending_requests(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Panelden gelen, henüz yanıtlanmamış istekler (24 saatten eskiler kapanır)."""
    now = utcnow()
    rows = (await db.scalars(select(DeviceRequest).where(DeviceRequest.device_id == device.id,
                                                         DeviceRequest.status == "pending")
                             .order_by(DeviceRequest.created_at))).all()
    live = []
    for r in rows:
        if r.created_at <= now - timedelta(hours=24):
            r.status, r.resolved_at = "expired", now
        else:
            live.append(r)
    await db.commit()
    return RequestItems(items=live)


@router.post("/requests/{request_id}/decline", status_code=204,
             dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def decline_request(request_id: uuid.UUID, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(DeviceRequest).where(DeviceRequest.id == request_id, DeviceRequest.device_id == device.id,
                                                      DeviceRequest.status == "pending"))
    if row is None:
        raise HTTPException(404, "İstek bulunamadı.")
    row.status, row.resolved_at = "declined", utcnow()
    add_event(db, device, "request_declined", row.kind)
    await db.commit()


@router.post("/rotate-token", dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def rotate_token(device: Device = Depends(current_device), db: AsyncSession = Depends(get_db),
                       authorization: str | None = Header(default=None)):
    """Cihaz tokenını yeniler. Eski token 10 dakika daha geçerli kalır (yanıt kaybolursa cihaz kilitlenmesin).
    Ama yalnızca GÜNCEL token yenileme yapabilir: sızmış eski token kalıcı token alamaz."""
    presented = (authorization or "")[7:].strip()
    if not device.token_hash or not hmac.compare_digest(device.token_hash, sec.sha256(presented)):
        raise HTTPException(401, "Kimlik doğrulama gerekli.", headers={"WWW-Authenticate": "Bearer"})
    token = "dvc_" + sec.new_token(48)
    now = utcnow()
    device.token_prev_hash, device.token_prev_until = device.token_hash, now + timedelta(minutes=10)
    device.token_hash, device.token_rotated_at = sec.sha256(token), now
    add_event(db, device, "token_rotated")
    await db.commit()
    return {"device_token": token}
