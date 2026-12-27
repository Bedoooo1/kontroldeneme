# DEVİR NOTU — Android Multi-Device Management Platform

Bu belge, projeyi başka bir araca/kişiye devretmek içindir. Yazıldığı tarih: 26 Aralık 2026.
Son commit: `d27beb4`. Repo: `https://github.com/Bedoooo1/kontroldeneme` (push edildi).

## 1. Projenin amacı ve zorunlu kurallar

Kullanıcının **kendi veya açıkça izin verdiği** Android cihazları için çoklu cihaz yönetim platformu.
Aşağıdaki kurallar **hiçbir şart altında kaldırılmamalı**; bunları gevşetmek projeyi stalkerware'e çevirir:

1. **Uygulama gizli çalışmaz.** Her zaman görünür bir ön plan servisi/bildirimi, başlatıcıda görünen bir
   simge, ve telefonda bir etkinlik günlüğü olmalı.
2. **Hiçbir veri modülü varsayılan açık değildir.** Kullanıcı telefonda açıkça açmalı; kapatınca sunucudaki
   ilgili veri silinir.
3. **Android izin/güvenlik mekanizmaları aşılmaz.** Erişilebilirlik servisiyle başka uygulama okuma/ekran
   görüntüsü alma, gizli mikrofon/kamera dinleme, simge gizleme, işletim sistemi düzeyinde kaldırma engeli,
   çağrı kaydı **asla eklenmez** (bkz. `APK_FEATURE_ANALYSIS.md`, C grubu). Bu konu bu oturumda kullanıcı
   tarafından birkaç kez tekrar istendi ve her seferinde reddedildi; yeni araç da aynı şekilde reddetmeli.
4. **Kullanıcı izolasyonu.** Her istekte `user_id` token'dan çözülür; başkasının cihazına erişim 404 döner.
5. Yarım kalan özellik bitmiş gibi sunulmaz; gereksiz dosya oluşturulmaz.

## 2. Teknik yığın

- **Backend:** Python, FastAPI, SQLAlchemy 2 (async), PostgreSQL (prod) / SQLite (test), Alembic, WebSocket.
- **Admin panel:** React + TypeScript + Tailwind + Vite.
- **Android:** Kotlin, Jetpack Compose, minSdk 26 / target 35.
- **Dağıtım:** Docker Compose (kullanıcının kendi Windows PC'si, LAN üzerinden `http://<IP>:8080`),
  GitHub Actions ile APK derlemesi (`.github/workflows/android.yml`).

## 3. Dosya yapısı

```
backend/app/
  models.py          # SQLAlchemy modelleri (tüm tablolar burada)
  schemas.py          # Pydantic şemaları (API giriş/çıkış)
  core/config.py      # Ayarlar (MDM_ önekli ortam değişkenleri)
  core/security.py    # Hash, token, 2FA, pairing kodu üretimi
  core/ratelimit.py    # IP bazlı hız sınırlama
  deps.py             # current_user / current_device / owned_device bağımlılıkları
  services/common.py   # add_event, audit, device_out, push_device, is_online yardımcıları
  routers/auth.py      # Kayıt, giriş, 2FA, parola, oturum
  routers/devices.py    # Panel tarafı: cihaz listesi/detay/komutlar, dosya indirme, denetim kaydı
  routers/agent.py      # Telefon (Android) tarafı: eşleştirme, rapor, yükleme, veri modülleri
  routers/ws.py        # Panel WebSocket (canlı güncelleme)
  migrations/versions/  # Alembic göçleri (0001-0004), hepsi idempotent
  migrate.py           # prepare_database(): legacy DB'de stamp+upgrade, yeni DB'de upgrade head

admin-panel/src/        # React panel (Dashboard, Devices, DeviceDetail, Security, Audit, Layout, ui.tsx)
android-client/app/     # Kotlin istemci (Store, Api, SyncService, Ui, MainActivity vb.)
deploy/nginx/           # Nginx yapılandırması ve TLS şablonu
docker-compose.yml, .env.example
README.md, ARCHITECTURE.md, PROJECT_STATUS.md, SECURITY.md, CHANGELOG.md,
HATA_KODLARI.md, APK_FEATURE_ANALYSIS.md
```

`PROJECT_STATUS.md` en güncel ve en ayrıntılı durum kaydıdır — yeni araç **önce onu okumalı**.
`APK_FEATURE_ANALYSIS.md` üçüncü taraf bir ebeveyn kontrol APK'sının statik analizidir ve hangi
özelliklerin neden eklenip eklenmediğini (A/B/C grupları) açıklar.

## 4. Şu ana kadar TAMAMLANAN ve test edilen

- Hesap: kayıt/giriş, argon2id, JWT (15 dk) + httpOnly refresh çerezi + CSRF, TOTP 2FA + kurtarma
  kodları, giriş kilidi/hız sınırı, parola değiştirme.
- Cihaz eşleştirme: 10 dk tek kullanımlık kod (atomik tek kullanım), token hash'li saklama, 30 günde
  bir token döndürme.
- Android istemci: ön plan servisi, 60 sn eşitleme, pil/depolama/ağ raporu, uygulama listesi, son konum,
  seçili dosya/foto gönderme (eski yol), panelden foto/dosya isteği, etkinlik günlüğü, tema.
- Panel: dashboard, cihaz listesi/arama/filtre, cihaz detayı, denetim kaydı, yeni tasarım.
- **Aşama 4-9 backend temeli (bu oturumda eklendi, yalnız backend; bkz. aşağıdaki eksik liste):**
  - Bakım modu (`sync_paused`) ve uzaktan kilitleme isteği (`lock_requested_at`) + `/agent/commands`.
  - Parçalı (resumable) dosya yükleme: `/agent/uploads` (POST oluştur, PUT parça, POST complete,
    GET durum, DELETE iptal). Diske akışla yazar, sha256 doğrular. 25 MB sınırı kalktı (üst sınır
    2 GB, cihaz kotası 5 GB, ayarlanabilir). Eski tek seferlik `/agent/files` yolu da hâlâ çalışıyor
    (küçük dosyalar için, geriye dönük uyum).
  - Yeni veri modülleri (yalnız **agent tarafı**, yani telefon→sunucu yönü hazır): kişiler
    (`/agent/contacts`), ekran süresi (`/agent/usage`), konum geçmişi (`/agent/location-history`,
    30 gün saklama), bildirimler (`/agent/notifications`, veri minimizasyonlu), çağrı/kilit kuralları
    için **okuma** uçları (`/agent/call-rules`, `/agent/lock-rules`), klasör bazlı kalıcı erişim
    (`/agent/folder` — yalnız görünür ad saklanır, içerik taranmaz).
  - Migration `0004`: tüm yeni tablolar + `devices.sync_paused`/`lock_requested_at` +
    `device_files.storage_path`/`sha256`. **PostgreSQL 16'da modellerle birebir eşleştiği doğrulandı**
    (`test_fresh_database_matches_models` testi `diff == []` ile geçti).
  - İzin geri alınınca ilgili yeni tabloların da silinmesi (`report`, `unpair`, `revoke`, `delete_device`).
  - Test durumu: **SQLite 33 geçti/2 atlandı, PostgreSQL 16'da 35/35 geçti** (26 Aralık 2026,
    bu oturumda doğrulandı).

## 5. HENÜZ YAPILMAYAN (bir sonraki aracın önceliği)

Bunlar **yarım bırakılmış özellik olarak sunulmamalı** — kullanıcıya hiçbiri "bitti" denmedi, backend'in
agent tarafı dışında hiçbiri panelde veya telefonda görünmüyor:

1. ~~Panel tarafı CRUD/görüntüleme uçları eksik~~ → **TAMAMLANDI** (27 Aralık): geofence, kilit kuralı,
   çağrı kuralı için panelden GET/POST/DELETE; kişiler/kullanım/konum geçmişi/bildirim/klasör için
   panelden GET görünümleri `devices.py`'ye eklendi. Testler: `tests/test_new_modules.py`
   (SQLite 40 passed/2 skipped, PostgreSQL 42 passed/0 skipped). Not: Android'in geofence tanımlarını
   okuyacağı bir `/agent/geofences` ucu henüz yok — yalnızca panel CRUD'u var.
2. **Admin panel arayüzü:** yukarıdaki hiçbir yeni modül için React tarafında sayfa/bileşen yok.
   APK Yönetimi kartı (bakım modu aç/kapa, kilitle düğmesi, sürüm bilgisi) da eklenmedi.
3. **Android istemci tarafı:** yeni uçların hiçbiri Android'den çağrılmıyor. Eklenmesi gerekenler:
   - `/agent/commands` sorgusu ve bakım modunda senk döngüsünü durdurma (servis görünür kalmalı).
   - Parçalı yükleme istemcisi (chunk'lara bölme, sha256 hesaplama, 409'da GET ile resync).
     **Not:** şu anki tasarım yalnızca "bağlantı oturum içindeyken kesilirse" devam ettirir; uygulama
     tamamen kapanıp yeniden açılırsa yeni oturum başlar (gerçek "uygulama yeniden başlasa da kaldığı
     yerden devam" için istemci tarafında oturum kalıcılığı eklenmeli — bu da yapılmadı, dürüstçe not
     düşülüyor).
   - SAF ile klasör seçme ekranı + kalıcı URI izni + `/agent/folder` çağrısı.
   - UsageStatsManager entegrasyonu (ekran süresi), kullanıcı "kullanım erişimi" ayarını açmalı.
   - NotificationListenerService (zaten tasarlanmıştı, Aşama 6) + veri minimizasyonu anahtarı.
   - Konum geçmişi: mevcut `LocationFeature`'a ek olarak `/agent/location-history`'yi de çağırma
     (yalnız ayrı modül açıksa).
   - Geofence tetikleyici (Android `Geofencing` API) + bildirim.
   - Yumuşak kilit (`LockActivity`, görünür örtü, geçici kapatma).
   - Çağrı filtreleme: `CallScreeningService` + rol isteme ekranı.
   - Uzaktan kilit: `DeviceAdminReceiver` (yalnız `force-lock` politikası) + kullanıcının Ayarlar'dan
     etkinleştirmesi + `/agent/commands` kontrolü + `lock-ack`.
4. **PIN yönetimi (Aşama 7):** hiç başlanmadı. Panel tarafında (admin/ebeveyn PIN'i, kritik işlemler
   için ek onay) `User` modeline alan eklenip uç yazılmalı.
5. **APK güncelleme indirme/kurdurma akışı:** yalnızca "yeni sürüm var" bayrağı var
   (`latest_app_version` ayarı + `DeviceOut.update_available`); gerçek indirme/kurdurma yok.
6. **Onaylı canlı ekran/kamera oturumu:** hiç başlanmadı. En son yapılacak, en riskli parça — her
   oturumda sistem onayı, kalıcı gösterge, tek dokunuşla bitirme şart.
7. Daha önceki denetimden ertelenen maddeler (refresh token yarışı, hesap seviyesi giriş kilidi, WS
   zaman aşımı, vb.) — ayrıntı `PROJECT_STATUS.md`'de.

## 6. Reddedilen istekler (yeni araç bunları da reddetmeli)

Bu oturumda kullanıcı sırasıyla şunları istedi, hepsi reddedildi, gerekçe her seferinde aynıydı
(gizli çalışma/izin aşımı = stalkerware):
- C grubu özelliklerin (gizli mikrofon/kamera, erişilebilirlik ile okuma/ekran görüntüsü, simge
  gizleme, kaldırma engeli, çağrı kaydı) "kullanıcı başta onay verdi" gerekçesiyle eklenmesi.
- Üçüncü taraf ticari bir APK'nın (Pina Guardian/Pinardin) decompile edilip sunucu bağlantısının
  değiştirilerek yeniden kullanılması.
- Dosya/galeriye tek seferlik onayla **sınırsız, sürekli** erişim (yalnızca belirli klasör/öğe
  bazlı kalıcı erişim kabul edildi — Aşama 5 kapsamında, henüz Android tarafı yazılmadı).

Bu üç madde gelecekte tekrar sorulursa, gerekçe aynı kalmalı: onay diyaloğu veya "kendi cihazım"
denmesi, mimarinin kendisini (gizli/denetlenemez erişim) meşrulaştırmaz.

## 7. Ortam / sırlar

- `.env` dosyası PC'de duruyor; **asla "orijinal .env" dışında bir şeyle değiştirilmemeli** (Postgres
  şifresi yalnız ilk volume init'inde set edilir, farklı `.env` backend'i crash-loop'a sokar).
- Docker Compose volume adı: `kontroldeneme-main_pgdata` (asla `docker compose down -v` ile silinmez).
- Yeni eklenen `uploads_data` volume'u dosyaların diskte kalıcı saklanması için gerekli.
- GitHub Actions `android.yml` debug APK üretir (artifact: `mdm-client-debug-apk`).

## 8. Hemen yapılacak ilk iş (öneri)

1. `git clone` + `PROJECT_STATUS.md` + bu dosyayı oku.
2. Backend testlerini çalıştır (`pytest`, SQLite varsayılan; PostgreSQL için `MDM_TEST_DATABASE_URL`).
3. Madde 5'teki panel CRUD uçlarını yaz (şemalar hazır), sonra panel arayüzünü, sonra Android'i.
4. Her aşamada test ekle/çalıştır, commit mesajında ne test edildiğini yaz.
