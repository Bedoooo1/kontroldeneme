"""Android istemcisinin kullandığı uçlar. Cihaz yalnızca kullanıcı panelde onaylayınca token alır."""
import hmac
import re
import uuid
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
from app.models import Device, DeviceApps, DeviceFile, DeviceLocation, DeviceMetric, DeviceRequest, PairingCode, utcnow
from app.schemas import AppsIn, FileOut, LocationIn, RequestItems, PairClaimIn, PairClaimOut, PairStatusOut, ReportIn
from app.services.common import add_event, audit, push_device

s = get_settings()
router = APIRouter(prefix="/agent", tags=["agent"])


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
            if v is False and k == "app_list":  # paylaşım kapandıysa sunucuda veri kalmaz
                await db.execute(delete(DeviceApps).where(DeviceApps.device_id == device.id))
            if v is False and k == "location":
                await db.execute(delete(DeviceLocation).where(DeviceLocation.device_id == device.id))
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


@router.put("/files", status_code=201, response_model=FileOut,
            dependencies=[Depends(rate_limit("agent", lambda: s.rl_agent))])
async def put_file(request: Request, device: Device = Depends(current_device), db: AsyncSession = Depends(get_db)):
    """Cihaz sahibinin telefondan seçtiği TEK dosyayı alır (ham gövde; adı X-File-Name başlığında).
    Cihaz arka planda dosya tarayıp gönderemez: bu uç yalnızca uygulamadaki açık seçim akışından çağrılır."""
    limit = s.max_file_bytes
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > limit:
        raise HTTPException(413, f"Dosya en fazla {limit // (1024 * 1024)} MB olabilir.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, f"Dosya en fazla {limit // (1024 * 1024)} MB olabilir.")
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(422, "Boş dosya gönderilemez.")
    await db.execute(select(Device.id).where(Device.id == device.id).with_for_update())  # kota kontrolünü sıraya sok
    used, count = (await db.execute(select(func.coalesce(func.sum(DeviceFile.size), 0), func.count(DeviceFile.id))
                                    .where(DeviceFile.device_id == device.id))).one()
    if count >= s.max_files_per_device or used + total > s.device_file_quota_bytes:
        raise HTTPException(409, "Bu cihaz için dosya kotası doldu. Panelden eski dosyaları silin.")
    row = DeviceFile(device_id=device.id, user_id=device.user_id, name=_clean_name(request.headers.get("x-file-name", "")),
                     mime=(request.headers.get("content-type") or "application/octet-stream")[:127],
                     size=total, data=b"".join(chunks))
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
