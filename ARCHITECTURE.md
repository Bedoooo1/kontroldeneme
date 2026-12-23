# Mimari ve Kararlar

## Genel
```
Android istemci ──HTTPS──▶ nginx ──▶ FastAPI ──▶ PostgreSQL
Admin panel (SPA) ─HTTPS/WSS┘        └─ WebSocket hub (panele canlı güncelleme)
```
İki ayrı kimlik tipi: **kullanıcı** (panel; kısa ömürlü JWT) ve **cihaz** (opak token, `Bearer dvc_...`).
Bir tipin token'ı diğerinin uçlarında geçersizdir (testle doğrulanır).

## Kimlik doğrulama (kullanıcı)
- Parola: argon2id. Politika: min 10 karakter, yalnız rakam/harf olamaz, e-postadan türetilemez.
- Access token: JWT HS256, 15 dk, `sid` (oturum kimliği) içerir. **Her istekte oturumun iptal edilmemiş olduğu DB'den doğrulanır** → logout/oturum sonlandırma anında etkili.
- Refresh token: opak, DB'de yalnız SHA-256 hash'i; **httpOnly, SameSite=Strict, path=/api/auth** çerezi. Her yenilemede döner (rotation); eski token tekrar sunulursa oturum iptal edilir (çalıntı tespiti).
- CSRF: refresh/logout için double-submit çerez + `X-CSRF-Token` başlığı. Diğer uçlar çerez değil `Authorization` başlığı kullanır.
- Access token SPA'da yalnız bellekte tutulur (localStorage yok).
- 2FA: TOTP; sır Fernet ile şifreli saklanır; kod tekrar kullanımı (replay) engellenir. Girişte 2 adımlı akış (`mfa_token`, 5 dk).
- Brute force: IP başına rate limit, e-posta başına limit, 5 hatalı denemede 15 dk hesap kilidi; mesajlar genel (kullanıcı numaralandırma yok).
- Şifre sıfırlama: tek kullanımlık, 30 dk, hash'li token; her zaman aynı yanıt; tamamlanınca tüm oturumlar kapanır.

## Cihaz eşleştirme
1. Panel `POST /devices/pairing-codes` → `XXXX-XXXX` kod (10 dk, tek kullanım). DB'de **HMAC** hash'i saklanır, düz kod yalnız o yanıtta görünür.
2. Kullanıcıya özel **eşleştirme anahtarı** (`pairing_key_id`): yenilenince açık kodlar geçersiz olur.
3. Android `POST /agent/pair` (IP rate limit) → cihaz `pending` kaydı + `poll_secret`. **Henüz yetkisiz.**
4. Kullanıcı panelde onaylar/reddeder (`pending` 10 dk sonra düşer).
5. Cihaz `GET /agent/pair/status` ile sorar; onay sonrası **ilk sorguda** `device_token` bir kez teslim edilir (DB'de yalnız hash).
6. İptal (`/devices/{id}/revoke`) veya cihazdan `/agent/unpair`: token anında geçersiz.

## Yetkilendirme / izolasyon
Tüm panel uçları `current_user` ister; cihaz kaynakları `owned_device` bağımlılığından geçer (başkasının cihazı → **404**, varlık sızdırılmaz). Sorgular `user_id` ile filtrelenir. İzolasyon testleri `tests/test_devices.py::test_user_isolation`.

## Gerçek zamanlı
- `/api/ws/panel`: ilk mesaj `{"type":"auth","token"}` (token URL'de taşınmaz). 30 sn'de bir `ping` ile oturum yeniden doğrulanır.
- Cihaz güncellemeleri sahibi kullanıcıya itilir. Presence taraması (20 sn) çevrimiçi→çevrimdışı geçişini bildirir. Çevrimiçi eşiği: son temastan 120 sn.
- Hub ve rate limiter **süreç içi**. Çoklu worker için Redis (pub/sub + sayaç) gerekir.

## Veri modeli
`users, auth_sessions, password_resets, pairing_codes, devices, device_events (aktivite), device_metrics (pil/depolama zaman serisi), audit_logs`.
Cihaz izinleri `devices.permissions` JSON'ında; anahtarlar beyaz listeden (`location, notifications, storage_files, photos, camera, screen_capture, app_list`). İzinleri **cihaz bildirir**; panel yalnız görüntüler (izin vermek/almak cihaz sahibinin işidir).

## Göçler, parola ve cihaz token'ı
Şema Alembic ile yönetilir (SQLite testlerde `create_all`). Parola oturum içinde değiştirilebilir (mevcut parola gerekir, diğer oturumlar iptal). Cihaz token'ı 30 günde bir döner; eski token 10 dk tolerans taşır ama yalnız güncel token yeniler. İzin geri alınınca (`report`) sunucudaki konum/uygulama listesi silinir. Dosya kotası ve bekleyen istek sınırı cihaz satırı kilidiyle yarışa karşı korunur.

## Güvenlik başlıkları / diğer
CORS beyaz liste, `nosniff`, `X-Frame-Options: DENY`, CSP, `Cache-Control: no-store`, HSTS (cookie_secure). SQLi: yalnız ORM/parametreli sorgu. XSS: React kaçışlaması, dinamik HTML yok. Production'da config doğrulaması: secret ≥32 karakter, `cookie_secure` zorunlu, `/docs` kapalı.

## Android istemci tasarım ilkeleri (Faz 3+)
Kotlin + Compose; kalıcı bildirim ile "yönetiliyor" durumu **her zaman görünür**; token Android Keystore ile şifreli saklanır; her hassas yetenek (konum, dosya/fotoğraf seçici, kamera, ekran paylaşımı) yalnız ilgili Android izni/sistem onayıyla ve kullanıcının uygulamada açtığı anahtarla çalışır; kamera/ekran oturumu kullanıcı tarafından başlatılır ve sistem göstergesi görünür. Uygulama içinde "Bağlantıyı kaldır" her zaman çalışır. Android güvenlik mekanizmaları atlatılmaz.
