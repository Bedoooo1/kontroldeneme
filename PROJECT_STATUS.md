# Proje Durumu (son güncelleme: 2026-12-09)

## Tamamlanan
**Faz 1 — ortam/altyapı**: Python 3.13, Node 22, PostgreSQL 16, Redis 7, Docker CLI, Java 21, Gradle 8.14 mevcut. Proje yapısı + belgeler.
**Faz 2 — kullanıcı sistemi, auth, DB, admin panel (ilk sürüm)**: kayıt, giriş, 2FA (TOTP), oturum yönetimi, şifre sıfırlama, cihaz eşleştirme (panel + agent uçları), cihaz listesi/detay/yeniden adlandırma/iptal/silme, aktivite geçmişi, pil-depolama metrikleri, denetim kaydı, WebSocket canlı güncelleme, dashboard + grafikler, dark mode, responsive.
**Faz 4'ün backend yarısı**: `/agent/report` (cihaz bilgisi, pil, depolama, ağ, izin durumu), `/agent/heartbeat`.

## Doğrulama (bu oturumda gerçekten çalıştırıldı)
- Backend: 23 pytest testi — SQLite **ve** PostgreSQL 16 üzerinde geçti.
- Panel: `tsc` temiz, `vite build` başarılı.
- Tarayıcı (headless Chrome) uçtan uca: kayıt → kod üretimi → (taklit istemci) eşleştirme isteği panelde **canlı** belirdi → onay → token → rapor → dashboard/ayrıntı güncel → iptal → cihaz 401 → yenilemede oturum korundu. Mobil görünüm denendi.

## Henüz YAPILMAYAN / doğrulanmayan (dürüst liste)
- **Android istemci (Faz 3) KOD OLARAK YAZILDI AMA HİÇ DERLENMEDİ.** Derleme `.github/workflows/android.yml` (GitHub Actions) ile yapılacak; ilk derlemede hata çıkması olasıdır. İçerik: şifreli token deposu (Keystore), eşleştirme + onay bekleme + durum ekranları, paylaşım tercihleri (kapalı alan rapora eklenmez), kalıcı "Bu cihaz yönetiliyor" bildirimi olan ön plan servisi (60 sn), bağlantıyı kaldır. Bilinen sınırlar: cihaz yeniden başlayınca servis kendiliğinden başlamaz (uygulama açılmalı); release imzası yok (yalnız debug APK). Bu ortamda Android SDK yok ve `dl.google.com` / `maven.google.com` ağ izni yok; APK burada derlenemez. Seçenekler: (a) kod burada yazılıp kullanıcının bilgisayarında Android Studio ile derlenir, (b) ağ izni verilirse SDK burada kurulur.
- Docker imajları derlenmedi/çalıştırılmadı (bu ortamda Docker daemon yok); yalnız `docker compose config` doğrulandı.
- Şifre sıfırlama **e-postası gönderilmiyor** (SMTP yok; geliştirmede bağlantı log'a yazılır).
- Alembic yok: tablolar `create_all` ile oluşuyor. Şema değişikliği öncesi Alembic'e geçilmeli.
- Rate limiter ve WebSocket hub süreç içi; çoklu worker için Redis gerekli (Redis servisi compose'a henüz eklenmedi).
- Parola değiştirme (oturum açıkken) ucu yok; yalnız sıfırlama akışı var.
- Cihaz token'ı süresiz; döndürme (rotation) yok.
- Panel JS paketi tek parça (~230 KB gzip); kod bölme yapılmadı.
- Faz 5 (yüklü uygulama listesi, seçilen dosya/fotoğraf aktarımı, konum, kamera/ekran oturumu) ve Faz 6 (güvenlik testleri, performans, APK build) başlamadı.

## Sıradaki adımlar
1. Android istemci: Gradle projesi, Compose arayüz (eşleştirme kodu girişi, bağlantı durumu, izin/gizlilik ekranı, bağlantıyı kaldır), Keystore ile token saklama, WorkManager/ön plan servisi ile heartbeat+report, kalıcı "yönetiliyor" bildirimi.
2. Alembic + Redis (pub/sub, rate limit) + SMTP.
3. Faz 5: yetenekler, her biri cihaz sahibinin açık onayı ve görünür gösterge ile.
4. Faz 6: güvenlik gözden geçirme, yük testi, production build.
