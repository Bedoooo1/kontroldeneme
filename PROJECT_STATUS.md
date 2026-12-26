# Proje Durumu (son güncelleme: 2026-12-23)

Yeni oturumda önce bu dosyayı, sonra README.md ve ARCHITECTURE.md'yi oku. Kullanıcı Türkçe konuşur, kısa ve pratik yanıt ister.

## Çalışma düzeni
- Repo: https://github.com/Bedoooo1/kontroldeneme (özel). `main`'e push edilince `.github/workflows/android.yml` APK'yı derler (artifact: `mdm-client-debug-apk`).
- Sunucu: kullanıcının Windows PC'sinde Docker Compose (`C:\mdm\kontroldeneme-main`), panel `http://localhost:8080`. Telefon aynı LAN'dan `http://<PC IPv4>:8080` adresini kullanır (uygulama yalnız özel IP aralıklarında http kabul eder, aksi halde https ister).
- Kullanıcı kodu zip olarak indirir; güncelleme için yeni zip + `docker compose up -d --build`. Veritabanı volume'u korunur.
- Alembic YOK: şema değişikliği yalnızca YENİ TABLO ekleyerek yapılmalı (mevcut tabloya kolon eklemek `create_all` ile çalışmaz) ya da önce Alembic kurulmalı.

## Tamamlanan ve gerçek ortamda doğrulanan
- Faz 1–4: backend (auth, 2FA, oturumlar, eşleştirme, cihazlar, WebSocket), admin panel, Android istemci (eşleştirme, onay bekleme, durum ekranı, ön plan servisi, paylaşım anahtarları).
- Doğrulandı: pytest (SQLite + PostgreSQL 16), panel `tsc` + build, GitHub Actions APK derlemesi, kullanıcının PC'sinde Docker derleme/çalıştırma, telefondan LAN üzerinden panele erişim ve eşleştirme.
- Henüz doğrulanmadı: uçtan uca cihaz akışının tamamı (onay → çevrimiçi → veri → izin kapatma → iptal) kullanıcı tarafından adım adım test edilmedi.

## Faz 5 planı (risk/değer sırası; her biri cihaz sahibinin açık onayı + görünür gösterge)
- **5a Uygulama listesi** — KODLANDI, CI derlemesi geçti; cihazda test için sunucunun güncellenmesi gerekir (yeni uçlar). Android: varsayılan KAPALI anahtar + onay diyaloğu, `QUERY_ALL_PACKAGES` yok (yalnız başlatıcı uygulamalar, manifest `<queries>`). Backend: yeni `device_apps` tablosu, `PUT/DELETE /api/agent/apps`, `GET /api/devices/{id}/apps` (sahiplik kontrollü). Kapatınca, bağlantı iptalinde ve cihaz silinince liste silinir. Panel: cihaz detayında aranabilir liste.
- **5b Konum** — KODLANDI (CI derlemesi doğrulanacak, cihazda test edilmedi). Anahtar varsayılan KAPALI + onay diyaloğu + sistem konum izni. Yalnız SON konum tutulur (geçmiş yok), ~5 dk'da bir gönderilir (`LocationManagerCompat.getCurrentLocation`, Play Services yok). Servis türü `location` yalnızca paylaşım açık ve izin verilmişken eklenir. Backend: yeni `device_locations` tablosu, `PUT/DELETE /api/agent/location`, `GET /api/devices/{id}/location`; kapatınca/iptalde/silmede kayıt silinir. Panel: "Son konum" kartı (koordinat, doğruluk, zaman, OpenStreetMap bağlantısı). Ek veri hataları ana eşitlemeyi bozmaz, ayrı mesaj gösterir.
- **5c Seçilen dosya/fotoğraf aktarımı** — KODLANDI (CI doğrulanacak, cihazda test edilmedi). Android: sistem seçicisi (`OpenMultipleDocuments`, depolama izni YOK), göndermeden önce liste + onay diyaloğu, akışla yükleme, dosya başına 25 MB, tek seferde 20 dosya. Backend: `PUT /api/agent/files` (ham gövde, `X-File-Name`), yeni `device_files` tablosu (dosya içeriği veritabanında bytea; ek volume gerekmez, 25 MB/dosya, cihaz başına 200 MB ve 100 dosya kotası), panelde `GET /devices/{id}/files`, indirme (her zaman attachment + octet-stream), silme; sahiplik kontrollü (başka kullanıcı 404). nginx `client_max_body_size 30m`. Dosyalar bağlantı kesilince korunur (kullanıcının verisi), cihaz kaydı silinince gider. Panelde "Cihazdan aktarılan dosyalar" kartı.
- **5d-1 Panelden fotoğraf/dosya isteği** — KODLANDI (CI doğrulanacak, cihazda test edilmedi). Panel "Fotoğraf iste/Dosya iste" (not ≤200 karakter, en fazla 3 bekleyen, 24 saat geçerli, iptal edilebilir). Yeni `device_requests` tablosu; `POST/GET/DELETE /api/devices/{id}/requests`, cihaz tarafı `GET /api/agent/requests` (60 sn eşitleme döngüsünde çekilir), `POST /api/agent/requests/{id}/decline`; dosya yüklemesi `X-Request-Id` ile isteği kapatır. Android: yüksek öncelikli bildirim + durum ekranında kart; "Fotoğraf çek" sistem kamerası (`TakePicture` + FileProvider, CAMERA izni YOK, arka planda açılmaz) ya da "Dosya seç"; gönderim öncesi son onay; "Reddet".
- **5d-2 Canlı kamera/ekran akışı** — YAPILMADI, bilinçli ertelendi: WebRTC/MediaProjection gerektirir, ayrı büyük iş. Yapılırsa: her oturum telefonda anlık onay, kalıcı görünür gösterge, tek dokunuşla bitirme, ekran için MediaProjection onayı; kamera arka planda açılmaz.
- **Faz 6** — güvenlik gözden geçirme, Alembic, Redis (rate limit/hub), SMTP, cihaz token döndürme, boot sonrası servis, release imzası, production build.

## Hata kodları
Android ve panel hata mesajları `(Kod: ...)` ile biter; anlamları `HATA_KODLARI.md` içinde. Kullanıcı kodu yazınca o tablodan çözüm bul. Yeni özellik eklerken hataları `friendly("<ALAN>")` ya da `AppError("<KOD>", ...)` ile üret ve tabloya ekle.

## Eklenenler (Aralık 23)
- **Alembic**: şema değişikliği artık `backend/app/migrations/versions/` içine yeni dosyayla yapılır (create_all değil). Açılışta `prepare_database()` otomatik yükseltir; eski (Alembic'siz) PostgreSQL veritabanı damgalanıp yükseltilir.
- **Parola değiştirme** (`POST /auth/password/change`, panel > Güvenlik): diğer oturumlar kapanır.
- **Cihaz token döndürme**: telefon 30 günde bir yeniler; eski token 10 dk tolerans, ama yalnız güncel token yenileme yapabilir.
- **Telefonda etkinlik günlüğü**, durum göstergesi, tema; panelde cihaz arama/filtre/sıralama/paylaşım rozetleri.
- **Güvenlik denetimi düzeltmeleri**: Unicode dosya adı indirme 500'ü (RFC 5987), WS'te ping dışı mesajda bağlantı kesme, izin geri alınınca sunucudaki konum/uygulama listesinin silinmesi, eşleştirme kodunun atomik tek kullanımı, kota/istek limiti yarışlarına karşı cihaz satırı kilidi, 35 günden eski metriklerin silinmesi, Argon2'nin event loop'u bloklamaması, hız sınırı belleğinin temizlenmesi, metrik uç noktasında en yeni noktaların döndürülmesi.
- Test: SQLite 32 geçti; PostgreSQL 16'da 34 geçti (göç testleri dahil).

## 24 Aralık
- **2FA düzeltildi**: panelde kurulum QR'ı hemen siliniyordu (kurulum hiç tamamlanamıyordu). Ayrıca 8 adet tek kullanımlık **kurtarma kodu** (girişte ve kapatmada kullanılır, yenilenebilir), açma/kapatmada diğer oturumlar kapanır, 2FA'lı hesapta parola doğru girilince hata sayacı sıfırlanmaz. Göç 0003.
- **Panel yenilendi**: SVG ikonlar, gradyan logo, kullanıcı rozeti, karşılama + "Hesap güvenliği" ve "Son etkinlikler" kartları, iskelet yükleme, kopyala/indir düğmeleri.

## Denetimde bulunup bilerek ertelenenler
- Refresh token eşzamanlı yenileme yarışı (iki sekme) nadiren oturumu düşürebilir; satır kilidi + kısa tolerans planlı.
- Hesap başına giriş kovası, hedefli kilitleme (DoS) yapabilir; 2FA için ayrı sayaç yok.
- 2FA sırları ve eşleştirme HMAC'i `SECRET_KEY`'den türer: anahtar değişirse 2FA sıfırlanır (anahtar döndürme yok).
- Hesap silme ucu ve denetim/olay kayıtları için saklama süresi yok.
- WS gönderimlerinde zaman aşımı / kullanıcı başına bağlantı sınırı yok; oturum iptali açık WS'i hemen kapatmaz (en geç sonraki ping'de kapanır).
- `docker-compose.yml` varsayılanı `MDM_ENV=development` (LAN/http için); bu modda parola sıfırlama jetonu loga yazılır, internete açarken `production` yapın.

## Güncelleme prosedürü (Windows, Docker)
1. Yeni zip'i aç; **eski `.env` dosyasını yeni klasöre kopyala** (parola farklı olursa backend düşer).
2. `docker compose up -d --build` (Alembic şemayı kendisi yükseltir; veri korunur). `down -v` KULLANMA.
3. APK: GitHub Actions çıktısından yeni `mdm-client-debug-apk` indirilip telefona kurulur.

## Bilinen eksikler (dürüst liste)
- Redis, SMTP yok.
- Android 15'te `dataSync` servisi 6 saat/24 saat sınırına tabidir; süre dolunca `onTimeout` bildirim gösterir, kullanıcı uygulamayı açınca yeniden başlar (`specialUse` türü gerçek cihazda test edilmeden eklenmedi).
- Android: açılışta servis kendiliğinden başlamaz; release imzası yok (yalnız debug APK, cleartext http yalnız debug).
- Android uygulaması yeni özellikler için CI'da derlenir ama gerçek cihazda her yeni özellik kullanıcıyla test edilmeli.
- İnternete açık sunucu (alan adı + HTTPS) ertelendi; `deploy/nginx/tls.conf.example` hazır şablon.


## 24 Aralık (ikinci oturum): APK analizi ve yeni plan
- `APK_FEATURE_ANALYSIS.md` yazıldı (3 APK, statik analiz). C grubu (gizli mikrofon/kamera, erişilebilirlik ile okuma/ekran görüntüsü, simge gizleme, OS düzeyinde kaldırma engeli, çağrı kaydı) yapılmayacak.
- Sıra: Aşama 4 APK Yönetimi, 5 parçalı dosya aktarımı (25 MB sınırı kalkar), 6 Bildirim, 7 PIN, 8 Cihaz detay/veri modülleri (ekran süresi, konum geçmişi), 9 isteğe bağlı A özellikleri, 10 regresyon, 11 VDS öncesi rapor. VDS'ye geçilmez.
- Taban test: SQLite 33 geçti, 2 atlandı.


## 26 Aralık: Devir hazırlığı
- Proje başka bir araca devredildi. Tüm durum, kurallar ve kalan işler `DEVIR.md` dosyasında.
- Bu oturumda eklenen: Aşama 4-9 backend temeli (bakım modu, uzaktan kilit isteği, parçalı/resumable dosya yükleme — 25 MB sınırı kalktı, sha256 doğrulamalı, diske yazılıyor; kişiler/kullanım/konum geçmişi/bildirim/klasör erişimi için agent uçları; migration 0004). PostgreSQL 16'da 35/35 test geçti.
- Eksik: panel CRUD/görüntüleme uçları, panel arayüzü, Android istemci entegrasyonu, PIN yönetimi, APK güncelleme indirme, canlı oturum. Ayrıntı DEVIR.md.
- Reddedilen istekler (tekrar sorulursa yine reddedilmeli): C grubu özellikler, üçüncü taraf APK decompile, sınırsız/sürekli dosya-galeri erişimi.
