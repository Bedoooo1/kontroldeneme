import pyotp
from sqlalchemy import select

from app.core.security import decrypt
from app.db import SessionLocal
from app.models import User
from tests.conftest import PASSWORD, make_user


async def test_register_validation_and_duplicate(client):
    r = await client.post("/api/auth/register", json={"email": "x@example.com", "password": "short"})
    assert r.status_code == 422
    r = await client.post("/api/auth/register", json={"email": "x@example.com", "password": "1234567890"})
    assert r.status_code == 422
    await make_user(client, "x@example.com")
    r = await client.post("/api/auth/register", json={"email": "X@example.com", "password": PASSWORD})
    assert r.status_code == 409


async def test_password_is_hashed_argon2(client):
    await make_user(client)
    async with SessionLocal() as db:
        u = await db.scalar(select(User))
    assert u.password_hash.startswith("$argon2id$")


async def test_login_wrong_password_generic_and_lockout(client):
    await make_user(client)
    for _ in range(5):
        r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-password-1"})
        assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    assert r.status_code == 429  # hesap kilitli
    r = await client.post("/api/auth/login", json={"email": "nouser@example.com", "password": "whatever-123"})
    assert r.status_code == 401 and r.json()["detail"] == "E-posta veya parola hatalı."


async def test_protected_requires_token(client):
    assert (await client.get("/api/devices")).status_code == 401
    assert (await client.get("/api/devices", headers={"Authorization": "Bearer garbage"})).status_code == 401


async def test_refresh_requires_csrf_and_rotates(client):
    await make_user(client)
    csrf = client.cookies.get("mdm_csrf")
    assert (await client.post("/api/auth/refresh")).status_code == 403  # CSRF başlığı yok
    assert (await client.post("/api/auth/refresh", headers={"X-CSRF-Token": "bad"})).status_code == 403
    old_refresh = client.cookies.get("mdm_refresh")
    r = await client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["access_token"]
    new_refresh = client.cookies.get("mdm_refresh")
    assert new_refresh != old_refresh
    # Eski token yeniden kullanımı → oturum iptal
    client.cookies.set("mdm_refresh", old_refresh, path="/api/auth")
    csrf = client.cookies.get("mdm_csrf")
    assert (await client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})).status_code == 401
    client.cookies.set("mdm_refresh", new_refresh, path="/api/auth")
    assert (await client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})).status_code == 401


async def test_logout_revokes_access_token(client):
    h = await make_user(client)
    assert (await client.get("/api/auth/me", headers=h)).status_code == 200
    r = await client.post("/api/auth/logout", headers={"X-CSRF-Token": client.cookies.get("mdm_csrf")})
    assert r.status_code == 204
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401  # oturum iptal edildi


async def test_session_list_and_revoke(client):
    h = await make_user(client)
    sessions = (await client.get("/api/auth/sessions", headers=h)).json()
    assert len(sessions) == 1 and sessions[0]["current"]
    assert (await client.delete(f"/api/auth/sessions/{sessions[0]['id']}", headers=h)).status_code == 204
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401


async def test_2fa_flow(client):
    h = await make_user(client)
    setup = (await client.post("/api/auth/2fa/setup", headers=h)).json()
    code = pyotp.TOTP(setup["secret"]).now()
    assert (await client.post("/api/auth/2fa/enable", headers=h, json={"code": "000000"})).status_code == 400
    assert (await client.post("/api/auth/2fa/enable", headers=h, json={"code": code})).status_code == 200
    async with SessionLocal() as db:
        u = await db.scalar(select(User))
    assert u.totp_secret_enc != setup["secret"] and decrypt(u.totp_secret_enc) == setup["secret"]

    r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    body = r.json()
    assert body["mfa_required"] and body["access_token"] is None
    # Aynı kod tekrar kullanılamaz (replay)
    assert (await client.post("/api/auth/login/2fa", json={"mfa_token": body["mfa_token"], "code": code})
            ).status_code == 401
    # Yanlış tür token kabul edilmez
    assert (await client.post("/api/auth/login/2fa", json={"mfa_token": h["Authorization"][7:],
                                                           "code": "123456"})).status_code == 401


async def test_password_reset_revokes_sessions(client, caplog):
    import logging

    h = await make_user(client)
    with caplog.at_level(logging.WARNING, logger="mdm.auth"):
        r = await client.post("/api/auth/password-reset/request", json={"email": "a@example.com"})
        r2 = await client.post("/api/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert r.status_code == r2.status_code == 202 and r.json() == r2.json()
    token = caplog.records[-1].args[0]
    new_pw = "Brand-New-Pass-99"
    assert (await client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": new_pw})).status_code == 204
    assert (await client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": new_pw})).status_code == 400  # tek kullanım
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401
    r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": new_pw})
    assert r.status_code == 200


async def test_login_rate_limit(client):
    codes = []
    for i in range(12):
        r = await client.post("/api/auth/login", json={"email": f"u{i}@example.com", "password": "nope-nope-12"})
        codes.append(r.status_code)
    assert codes[:10] == [401] * 10 and 429 in codes[10:]


async def test_security_headers(client):
    r = await client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


async def test_change_password_revokes_other_sessions(client):
    h1 = await make_user(client)
    # İkinci oturum (aynı hesap)
    r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    h2 = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert (await client.get("/api/auth/me", headers=h2)).status_code == 200
    bad = await client.post("/api/auth/password/change", headers=h1, json={"current_password": "yanlis-Parola1", "new_password": "Yeni-Parola-2026x"})
    assert bad.status_code == 400
    same = await client.post("/api/auth/password/change", headers=h1, json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert same.status_code == 400
    weak = await client.post("/api/auth/password/change", headers=h1, json={"current_password": PASSWORD, "new_password": "1234567890"})
    assert weak.status_code == 422
    ok = await client.post("/api/auth/password/change", headers=h1, json={"current_password": PASSWORD, "new_password": "Yeni-Parola-2026x"})
    assert ok.status_code == 204
    assert (await client.get("/api/auth/me", headers=h1)).status_code == 200      # geçerli oturum sürer
    assert (await client.get("/api/auth/me", headers=h2)).status_code == 401      # diğer oturum kapandı
    assert (await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "a@example.com", "password": "Yeni-Parola-2026x"})).status_code == 200
    # Oturumsuz çağrı reddedilir
    assert (await client.post("/api/auth/password/change", json={"current_password": "x", "new_password": "Yeni-Parola-2026y"})).status_code == 401


async def test_2fa_recovery_codes_and_session_revoke(client):
    h = await make_user(client)
    r2 = await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    other = {"Authorization": f"Bearer {r2.json()['access_token']}"}
    setup = (await client.post("/api/auth/2fa/setup", headers=h)).json()
    totp = pyotp.TOTP(setup["secret"])
    r = await client.post("/api/auth/2fa/enable", headers=h, json={"code": totp.now()})
    codes = r.json()["codes"]
    assert r.status_code == 200 and len(codes) == 8 and len(set(codes)) == 8
    assert (await client.get("/api/auth/me", headers=h)).json()["recovery_codes_left"] == 8
    assert (await client.get("/api/auth/me", headers=other)).status_code == 401   # diğer oturumlar kapandı
    # Kurtarma kodu ile giriş: bir kez geçer, küçük harf/boşluk toleranslı
    async def login_with(code):
        b = (await client.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})).json()
        return await client.post("/api/auth/login/2fa", json={"mfa_token": b["mfa_token"], "code": code})
    ok = await login_with(codes[0].lower().replace("-", " "))
    assert ok.status_code == 200
    assert (await login_with(codes[0])).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
            ).json()["recovery_codes_left"] == 7
    # Kodları yenile: eskiler geçersiz; kapatma kurtarma koduyla da yapılabilir
    new = (await client.post("/api/auth/2fa/recovery-codes", headers=h,
                             json={"password": PASSWORD, "code": codes[1]})).json()["codes"]
    assert (await login_with(codes[2])).status_code == 401 and (await login_with(new[0])).status_code == 200
    assert (await client.post("/api/auth/2fa/disable", headers=h, json={"password": "yanlis-parola-1", "code": new[1]})
            ).status_code == 400
    assert (await client.post("/api/auth/2fa/disable", headers=h, json={"password": PASSWORD, "code": new[2]})
            ).status_code == 204
    me = (await client.get("/api/auth/me", headers=h)).json()
    assert me["totp_enabled"] is False and me["recovery_codes_left"] == 0
