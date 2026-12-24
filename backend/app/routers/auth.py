import asyncio
import hmac
import logging
import uuid
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security as sec
from app.core.config import get_settings
from app.core.ratelimit import client_ip, limiter, rate_limit
from app.db import get_db
from app.deps import current_auth, current_user
from app.models import AuthSession, PasswordReset, User, utcnow
from app.schemas import (LoginIn, MfaLoginIn, PasswordChangeIn, RegisterIn, ResetConfirmIn, ResetRequestIn, SessionOut,
                         RecoveryCodesOut, TokenOut, TotpCodeIn, TotpDisableIn, TotpSetupOut, UserOut)
from app.services.common import audit

log = logging.getLogger("mdm.auth")
router = APIRouter(prefix="/auth", tags=["auth"])
s = get_settings()

REFRESH_COOKIE = "mdm_refresh"
CSRF_COOKIE = "mdm_csrf"


def _login_error() -> HTTPException:
    return HTTPException(401, "E-posta veya parola hatalı.")


def _set_cookies(response: Response, refresh_token: str) -> None:
    max_age = s.refresh_ttl_days * 86400
    response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=max_age, httponly=True,
                        secure=s.cookie_secure, samesite="strict", path="/api/auth")
    # CSRF çift gönderim (double-submit) çerezi: JS okuyabilir, başlıkta geri gönderilmeli.
    response.set_cookie(CSRF_COOKIE, sec.new_token(24), max_age=max_age, httponly=False,
                        secure=s.cookie_secure, samesite="strict", path="/")


def _clear_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _check_csrf(cookie: str | None, header: str | None) -> None:
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(403, "CSRF doğrulaması başarısız.")


async def _issue_session(db: AsyncSession, user: User, request: Request, response: Response) -> TokenOut:
    refresh = sec.new_token(48)
    sess = AuthSession(user_id=user.id, refresh_hash=sec.sha256(refresh),
                       user_agent=(request.headers.get("user-agent") or "")[:255], ip=client_ip(request),
                       expires_at=utcnow() + timedelta(days=s.refresh_ttl_days))
    db.add(sess)
    await db.flush()
    audit(db, request, user.id, "login", str(sess.id))
    await db.commit()
    _set_cookies(response, refresh)
    return TokenOut(access_token=sec.create_access_token(user.id, sess.id),
                    expires_in=s.access_ttl_minutes * 60, user=UserOut.model_validate(user))


@router.post("/register", response_model=UserOut, status_code=201,
             dependencies=[Depends(rate_limit("register", lambda: s.rl_register))])
async def register(body: RegisterIn, request: Request, db: AsyncSession = Depends(get_db)):
    if body.password.lower().split("@")[0] == body.email.split("@")[0]:
        raise HTTPException(422, "Parola e-posta adresinizden türetilmemeli.")
    user = User(email=body.email, password_hash=await asyncio.to_thread(sec.hash_password, body.password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Bu e-posta ile kayıt oluşturulamadı.") from None
    audit(db, request, user.id, "register")
    await db.commit()
    return user


@router.post("/login", response_model=TokenOut,
             dependencies=[Depends(rate_limit("login", lambda: s.rl_login))])
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    limiter.check(f"login-acct:{body.email}", 20, 600)
    user = await db.scalar(select(User).where(User.email == body.email))
    if user and user.locked_until and user.locked_until > utcnow():
        raise HTTPException(429, "Hesap geçici olarak kilitlendi. Daha sonra tekrar deneyin.")
    ok = await asyncio.to_thread(sec.verify_password, body.password, user.password_hash if user else None)
    if not user or not ok or not user.is_active:
        if user:
            user.failed_attempts += 1
            if user.failed_attempts >= s.max_failed_logins:
                user.locked_until = utcnow() + timedelta(minutes=s.lockout_minutes)
                user.failed_attempts = 0
                audit(db, request, user.id, "account_locked")
            audit(db, request, user.id, "login_failed")
            await db.commit()
        raise _login_error()
    if not user.totp_enabled:
        user.failed_attempts = 0  # 2FA'lı hesapta sayaç yalnız 2. adım başarılı olunca sıfırlanır
    if user.totp_enabled:
        await db.commit()
        return TokenOut(mfa_required=True, mfa_token=sec.create_mfa_token(user.id))
    return await _issue_session(db, user, request, response)


@router.post("/login/2fa", response_model=TokenOut,
             dependencies=[Depends(rate_limit("login2fa", lambda: s.rl_login))])
async def login_2fa(body: MfaLoginIn, request: Request, response: Response,
                    db: AsyncSession = Depends(get_db)):
    data = sec.decode_token(body.mfa_token, "mfa")
    user = await db.get(User, uuid.UUID(data["sub"])) if data else None
    if not user or not user.totp_enabled or not user.totp_secret_enc or not user.is_active:
        raise HTTPException(401, "Doğrulama oturumu geçersiz veya süresi dolmuş.")
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(429, "Hesap geçici olarak kilitlendi.")
    if not _second_factor(user, body.code):
        user.failed_attempts += 1
        if user.failed_attempts >= s.max_failed_logins:
            user.locked_until = utcnow() + timedelta(minutes=s.lockout_minutes)
            user.failed_attempts = 0
        audit(db, request, user.id, "2fa_failed")
        await db.commit()
        raise HTTPException(401, "Doğrulama kodu hatalı.")
    user.failed_attempts = 0
    return await _issue_session(db, user, request, response)


@router.post("/refresh", response_model=TokenOut,
             dependencies=[Depends(rate_limit("refresh", lambda: s.rl_login))])
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db),
                  refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
                  csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE),
                  x_csrf_token: str | None = Header(default=None)):
    _check_csrf(csrf_cookie, x_csrf_token)
    if not refresh_cookie:
        raise HTTPException(401, "Oturum bulunamadı.")
    h = sec.sha256(refresh_cookie)
    sess = await db.scalar(select(AuthSession).where(AuthSession.refresh_hash == h))
    if not sess:
        # Eski (döndürülmüş) token yeniden kullanıldı → olası çalıntı: oturumu kapat
        reused = await db.scalar(select(AuthSession).where(AuthSession.prev_refresh_hash == h))
        if reused and not reused.revoked_at:
            reused.revoked_at = utcnow()
            audit(db, request, reused.user_id, "refresh_reuse_detected", str(reused.id))
            await db.commit()
        _clear_cookies(response)
        raise HTTPException(401, "Oturum geçersiz.")
    user = await db.get(User, sess.user_id)
    if sess.revoked_at or sess.expires_at <= utcnow() or not user or not user.is_active:
        _clear_cookies(response)
        raise HTTPException(401, "Oturum geçersiz.")
    new_refresh = sec.new_token(48)
    sess.prev_refresh_hash, sess.refresh_hash = sess.refresh_hash, sec.sha256(new_refresh)
    sess.last_used_at = utcnow()
    sess.expires_at = utcnow() + timedelta(days=s.refresh_ttl_days)
    await db.commit()
    _set_cookies(response, new_refresh)
    return TokenOut(access_token=sec.create_access_token(user.id, sess.id),
                    expires_in=s.access_ttl_minutes * 60, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db),
                 refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
                 csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE),
                 x_csrf_token: str | None = Header(default=None)):
    _check_csrf(csrf_cookie, x_csrf_token)
    if refresh_cookie:
        sess = await db.scalar(select(AuthSession).where(AuthSession.refresh_hash == sec.sha256(refresh_cookie)))
        if sess and not sess.revoked_at:
            sess.revoked_at = utcnow()
            audit(db, request, sess.user_id, "logout", str(sess.id))
            await db.commit()
    _clear_cookies(response)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user


# ---- Oturum yönetimi ----
@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(auth=Depends(current_auth), db: AsyncSession = Depends(get_db)):
    user, cur = auth
    rows = (await db.scalars(select(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > utcnow()).order_by(AuthSession.last_used_at.desc()))).all()
    return [SessionOut.model_validate(r).model_copy(update={"current": r.id == cur.id}) for r in rows]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: uuid.UUID, request: Request, auth=Depends(current_auth),
                         db: AsyncSession = Depends(get_db)):
    user, _ = auth
    sess = await db.get(AuthSession, session_id)
    if not sess or sess.user_id != user.id:
        raise HTTPException(404, "Oturum bulunamadı.")
    sess.revoked_at = sess.revoked_at or utcnow()
    audit(db, request, user.id, "session_revoked", str(session_id))
    await db.commit()


@router.post("/logout-all", status_code=204)
async def logout_all(request: Request, response: Response, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    await db.execute(update(AuthSession).where(AuthSession.user_id == user.id,
                                               AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    audit(db, request, user.id, "logout_all")
    await db.commit()
    _clear_cookies(response)


@router.post("/password/change", status_code=204, dependencies=[Depends(rate_limit("login", lambda: s.rl_login))])
async def change_password(body: PasswordChangeIn, request: Request, auth=Depends(current_auth),
                          db: AsyncSession = Depends(get_db)):
    """Oturum açıkken parola değiştirir: güncel parola şart; geçerli oturum dışındaki tüm oturumlar kapatılır."""
    user, cur = auth
    if not await asyncio.to_thread(sec.verify_password, body.current_password, user.password_hash):
        audit(db, request, user.id, "password_change_failed")
        await db.commit()
        raise HTTPException(400, "Güncel parola hatalı.")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Yeni parola güncel parolayla aynı olamaz.")
    user.password_hash = await asyncio.to_thread(sec.hash_password, body.new_password)
    await db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != cur.id,
                                               AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    audit(db, request, user.id, "password_changed")
    await db.commit()


# ---- Şifre yenileme ----
@router.post("/password-reset/request", status_code=202,
             dependencies=[Depends(rate_limit("reset", lambda: s.rl_reset))])
async def reset_request(body: ResetRequestIn, request: Request, db: AsyncSession = Depends(get_db)):
    """E-posta kayıtlı olsun olmasın aynı yanıtı verir (hesap numaralandırmayı önler)."""
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.is_active:
        token = sec.new_token(32)
        db.add(PasswordReset(user_id=user.id, token_hash=sec.sha256(token),
                             expires_at=utcnow() + timedelta(minutes=s.reset_ttl_minutes)))
        audit(db, request, user.id, "password_reset_requested")
        await db.commit()
        # TODO(SMTP): E-posta gönderimi henüz yok. Geliştirmede bağlantı log'a yazılır.
        if not s.is_prod:
            log.warning("PASSWORD RESET LINK (dev): /reset-password?token=%s", token)
    return {"detail": "Kayıtlı bir hesap varsa sıfırlama bağlantısı gönderilecektir."}


@router.post("/password-reset/confirm", status_code=204,
             dependencies=[Depends(rate_limit("reset", lambda: s.rl_reset))])
async def reset_confirm(body: ResetConfirmIn, request: Request, db: AsyncSession = Depends(get_db)):
    pr = await db.scalar(select(PasswordReset).where(PasswordReset.token_hash == sec.sha256(body.token)))
    if not pr or pr.used_at or pr.expires_at <= utcnow():
        raise HTTPException(400, "Bağlantı geçersiz veya süresi dolmuş.")
    user = await db.get(User, pr.user_id)
    user.password_hash = await asyncio.to_thread(sec.hash_password, body.new_password)
    user.failed_attempts, user.locked_until = 0, None
    pr.used_at = utcnow()
    # Tüm oturumları sonlandır
    await db.execute(update(AuthSession).where(AuthSession.user_id == user.id,
                                               AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    audit(db, request, user.id, "password_reset_done")
    await db.commit()


# ---- İki aşamalı doğrulama (TOTP) ----
def _second_factor(user: User, code: str) -> bool:
    """6 haneli TOTP ya da tek kullanımlık kurtarma kodunu doğrular; başarıda sayaç/kod tüketilir."""
    raw = code.strip().replace(" ", "")
    if raw.isdigit() and len(raw) == 6:
        counter = sec.verify_totp(sec.decrypt(user.totp_secret_enc) or "", raw, user.totp_last_counter) \
            if user.totp_secret_enc else None
        if counter is None:
            return False
        user.totp_last_counter = counter
        return True
    h = sec.recovery_hash(raw)
    left = list(user.recovery_codes or [])
    if h in left:
        left.remove(h)
        user.recovery_codes = left  # tek kullanım (yeni liste atanır: JSON değişikliği algılansın)
        return True
    return False


async def _revoke_other_sessions(db: AsyncSession, user: User, keep: AuthSession) -> None:
    await db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != keep.id,
                                               AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))


def _issue_recovery_codes(user: User) -> list[str]:
    codes = sec.new_recovery_codes()
    user.recovery_codes = [sec.recovery_hash(c) for c in codes]
    return [sec.format_recovery_code(c) for c in codes]

@router.post("/2fa/setup", response_model=TotpSetupOut)
async def totp_setup(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if user.totp_enabled:
        raise HTTPException(409, "İki aşamalı doğrulama zaten etkin.")
    secret = pyotp.random_base32()
    user.totp_secret_enc = sec.encrypt(secret)
    await db.commit()
    return TotpSetupOut(secret=secret,
                        otpauth_uri=pyotp.TOTP(secret).provisioning_uri(user.email, issuer_name="MDM Panel"))


@router.post("/2fa/enable", response_model=RecoveryCodesOut,
             dependencies=[Depends(rate_limit("login", lambda: s.rl_login))])
async def totp_enable(body: TotpCodeIn, request: Request, auth=Depends(current_auth),
                      db: AsyncSession = Depends(get_db)):
    """Kodu doğrulayıp 2FA'yı açar; kurtarma kodlarını YALNIZ bu yanıtta bir kez döner."""
    user, cur = auth
    secret = sec.decrypt(user.totp_secret_enc) if user.totp_secret_enc else None
    counter = sec.verify_totp(secret, body.code, user.totp_last_counter) if secret else None
    if user.totp_enabled or counter is None:
        raise HTTPException(400, "Kod doğrulanamadı. Authenticator'daki güncel 6 haneli kodu girin; saat uyumsuzsa telefonun saatini otomatiğe alın.")
    user.totp_enabled, user.totp_last_counter = True, counter
    codes = _issue_recovery_codes(user)
    await _revoke_other_sessions(db, user, cur)
    audit(db, request, user.id, "2fa_enabled")
    await db.commit()
    return RecoveryCodesOut(codes=codes)


@router.post("/2fa/disable", status_code=204, dependencies=[Depends(rate_limit("login", lambda: s.rl_login))])
async def totp_disable(body: TotpDisableIn, request: Request, auth=Depends(current_auth),
                       db: AsyncSession = Depends(get_db)):
    user, cur = auth
    if not user.totp_enabled or not _second_factor(user, body.code) \
            or not await asyncio.to_thread(sec.verify_password, body.password, user.password_hash):
        raise HTTPException(400, "Parola veya kod hatalı. (Kod az önce kullanıldıysa yeni kodu bekleyin ya da kurtarma kodu girin.)")
    user.totp_enabled, user.totp_secret_enc, user.totp_last_counter, user.recovery_codes = False, None, 0, None
    await _revoke_other_sessions(db, user, cur)
    audit(db, request, user.id, "2fa_disabled")
    await db.commit()


@router.post("/2fa/recovery-codes", response_model=RecoveryCodesOut,
             dependencies=[Depends(rate_limit("login", lambda: s.rl_login))])
async def totp_new_recovery_codes(body: TotpDisableIn, request: Request, user: User = Depends(current_user),
                                  db: AsyncSession = Depends(get_db)):
    """Parola + güncel kodla kurtarma kodlarını yeniler (eskiler geçersiz olur)."""
    if not user.totp_enabled or not _second_factor(user, body.code) \
            or not await asyncio.to_thread(sec.verify_password, body.password, user.password_hash):
        raise HTTPException(400, "Parola veya kod hatalı.")
    codes = _issue_recovery_codes(user)
    audit(db, request, user.id, "recovery_codes_renewed")
    await db.commit()
    return RecoveryCodesOut(codes=codes)
