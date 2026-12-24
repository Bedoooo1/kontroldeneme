# APK Özellik Analizi (ebeveyn kontrol uygulaması)

Tarih: 24 Aralık 2026. Yöntem: yalnızca **statik analiz** (AndroidManifest, izinler, bileşenler, kaynak XML'leri, DEX içindeki sınıf/dosya adı ve metin sabitleri, paket içeriği). APK çalıştırılmadı, kod kopyalanmadı; yalnızca işlevler ve teknik yaklaşım değerlendirildi.

**Doğrulama notu:** DEX R8 ile gizlenmiş. "Kanıt" sütunu manifest girdisini ya da kaynak dosya adını (`XxxFeature.kt`, `XxxCommand.kt` gibi) gösterir. Bir özelliğin çalışma zamanında tam olarak nasıl davrandığı, cihazda denenmediği için **doğrulanmadı**. Kanıtı olmayan özellik tabloda yoktur.

## 1. İncelenen paketler

| Dosya | Paket | Sürüm | minSdk / targetSdk | Rol |
|---|---|---|---|---|
| Ayarlar_3.7.6 (child) | `com.pinaidea.pinaguardian.child` | 3.7.6 | 26 / 35 | Çocuk telefonundaki ajan |
| Pinardin_2.8.2 (parent) | `com.pinaidea.pinaguardian.parent` | 2.8.2 | 29 / 36 | Ebeveyn uygulaması (Flutter) |
| installer | `com.pinaidea.pinaguardian.child.launcher` | 0.0.9 | 26 / 36 | Çocuk APK'sını indirip kuran yükleyici (`REQUEST_INSTALL_PACKAGES`, FileProvider) |

### Teknoloji
- **Child:** Kotlin, Jetpack Compose + Fragment karışımı, Hilt (EntryPoint sınıfları), Room (`AppDataBase`, DAO'lar), WorkManager, OkHttp/Retrofit benzeri istemci, Firebase Cloud Messaging (komut kanalı), **LiveKit + WebRTC** (canlı kamera/ekran/ses), Sentry, PostHog, Coil. Asset'ler: `adult.json`, `dirty_words.json`, `danger_data.json` (içerik filtresi sözlükleri).
- **Parent:** Flutter, Firebase (FCM, Analytics), AppMetrica, Facebook/Google/Apple ile giriş, Google Play Billing, biyometrik kilit (`USE_BIOMETRIC`). Hassas cihaz izni yok; yalnızca bildirim ve ağ.
- **Veritabanı:** Room (SQLite) yerel kuyruklar için (çağrı, mesaj, konum, kilit, uyku kilidi tabloları).
- **Bildirim sistemi:** FCM ile komut alma (`MessagingService`), yerel bildirim kuyruğu (`NotificationQueueManager`), ön plan servis bildirimi.
- **Hesaplar:** Sunucu OTP ile eşleştirme (`PairingClaimModel`, `ChildOtpModel`), `ParentalConsentFragment` (ebeveyn onay ekranı).

## 2. Child APK izinleri (manifest, 42 izin)

Konum: `ACCESS_FINE/COARSE/BACKGROUND_LOCATION`, `ACTIVITY_RECOGNITION`. Medya: `CAMERA`, `RECORD_AUDIO`, `MODIFY_AUDIO_SETTINGS`. Depolama: `MANAGE_EXTERNAL_STORAGE`, `READ/WRITE_EXTERNAL_STORAGE`. Uygulama bilgisi: `QUERY_ALL_PACKAGES`, `PACKAGE_USAGE_STATS`, `GET_TASKS`. Kişi/telefon: `READ_CONTACTS`, `READ_PHONE_STATE`. Ekran: `SYSTEM_ALERT_WINDOW`, `EXPAND_STATUS_BAR`. Servis: `FOREGROUND_SERVICE` + türler (camera, dataSync, location, mediaProjection, microphone, specialUse, systemExempted). Sistem: `RECEIVE_BOOT_COMPLETED`, `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`, `REQUEST_INSTALL_PACKAGES`, `REQUEST_DELETE_PACKAGES`, `SCHEDULE_EXACT_ALARM`, `USE_EXACT_ALARM`, `WAKE_LOCK`, `POST_NOTIFICATIONS`.

Özel bileşenler: `Accessibility` (BIND_ACCESSIBILITY_SERVICE; `canRetrieveWindowContent`, `canTakeScreenshot`, `canPerformGestures`, `canRequestFilterKeyEvents`), `MyAdmin` (cihaz yöneticisi; yalnızca `force-lock` politikası), `MyNotificationListenerService`, `ScreeningService` (CallScreeningService), `KidService` (ön plan, kamera+konum+mikrofon+veri senk. türleri), `BootCompletedReceiver` (BOOT_COMPLETED, SCREEN_ON/OFF, PACKAGE_FIRST_LAUNCH, vb.).

**Pas geçilen/yok:** manifestte `READ_SMS`, `READ_CALL_LOG`, `RECORD_AUDIO` dışı çağrı kaydı izni yok; bunlar çalışma zamanı isteğiyle gelmiş olabilir ama doğrulanamadı.

## 3. Özellik envanteri

Gruplar: **A** standart Android'de uygulanabilir (kullanıcı onaylı, görünür). **B** Android Enterprise / özel yönetim gerektirir. **C** standart Android'de kısıtlı ya da uygulanamaz, veya gizli/aşan çalışma biçimi nedeniyle **bu projede yapılmayacak**.

### A grubu: uygulanabilir

| # | Özellik | Ne yapar | Kanıt (APK) | Gereken izin | Standart Android | Enterprise | Zorluk | Projemizde | Entegrasyon önerisi |
|---|---|---|---|---|---|---|---|---|---|
| A1 | Konum + bilinen yerler + geofence | Konumu periyodik/anlık gönderir, belirli bölgeye giriş-çıkışta tetikler | `LocationFeature`, `GeoSessionEngine`, `GeoTriggerReceiver`, `KnownLocation`, `DailyLocationDao`, `GpsScheduler`, FGS `location` | FINE/COARSE (+BACKGROUND), FGS location | Evet | Gerekmez | Orta | **Kısmen**: yalnız son konum | Opt-in "konum geçmişi" (saklama süresi seçilebilir) ve panelde bilinen yerler; geofence bildirimi ikinci adım |
| A2 | Ekran süresi / uygulama kullanım istatistiği | Uygulama bazlı kullanım süresi, açılma sayısı | `ScreenTimeModel`, `AppMetrics*`, `SystemUsageAccessPage`, `PACKAGE_USAGE_STATS` | Özel erişim "Kullanım erişimi" (kullanıcı Ayarlar'dan verir) | Evet | Gerekmez | Düşük-orta | **Yok** | Android `UsageStatsManager`, günlük özet; kapatılınca silme; modül anahtarı |
| A3 | Bildirim paylaşımı | Gelen bildirimlerin başlık/uygulama bilgisini iletir | `MyNotificationListenerService`, `NotificationEngine`, `SystemNotificationAccessPage` | Özel erişim "Bildirim erişimi" | Evet | Gerekmez | Orta | **Yok** (Aşama 6) | Varsayılan kapalı, **veri minimizasyonu** (varsayılan: uygulama adı + zaman; içerik ayrı açık onay), izin kalkınca durur |
| A4 | Seçili dosya/foto/video aktarımı | Kullanıcının seçtiği medyayı yükler | `FileDownloadManager`, `UploadPhotoModel`, FileProvider; galeriyi gizlice tarayan özel modül **bulunamadı** | SAF / Photo Picker (izin gerekmez) | Evet | Gerekmez | Orta | **Var** (25 MB sınırlı) | Aşama 5: parçalı, devam ettirilebilir, hash doğrulamalı aktarım |
| A5 | Panelden uzak istek/komut kanalı | Ebeveynin komut göndermesi | `CommandManager`, `CommandRouter`, `*Command`/`*CommandParser`, FCM `MessagingService` | `POST_NOTIFICATIONS`, FCM | Evet | Gerekmez | Orta | **Var** (60 sn sorgu; WS panel tarafı) | FCM isteğe bağlı iyileştirme (pil dostu); mevcut sorgu çalışıyor |
| A6 | Eşleştirme + ebeveyn onay ekranı | OTP ile bağlama, onay | `PairingClaimModel`, `ChildOtpModel`, `ParentalConsentFragment` | – | Evet | – | Düşük | **Var** | Korunacak |
| A7 | Kullanıcı başlatmalı ekran paylaşımı | MediaProjection + WebRTC ile canlı ekran | `ScreenCaptureConsentActivity`, `ScreenConsentCoordinator`, LiveKit `ScreenCaptureService`, FGS mediaProjection | MediaProjection izni (her oturum sistem diyaloğu) | Evet (oturum başına onay) | – | Yüksek | **Yok** (5d-2) | "Canlı oturum" altyapısı, her oturumda onay, kalıcı gösterge, tek dokunuşla bitirme |
| A8 | Kullanıcı onaylı kamera oturumu | WebRTC kamera akışı | `CameraCommand`, `LiveKitCameraStreamerEngine`, FGS camera | `CAMERA` | Evet, **ama** Android 14+ arka plandan kamera FGS başlatılamaz | – | Yüksek | **Yok** | Panel istek gönderir → telefonda bildirim → kullanıcı uygulamada başlatır |
| A9 | Kişiler | Rehber listesi | `ContactModel`, `READ_CONTACTS` | `READ_CONTACTS` | Evet | – | Düşük | **Yok** | Düşük öncelik; yalnızca modül anahtarı ve onayla |
| A10 | Çağrı filtreleme (engelleme/tanıma) | Arama ekranlama | `ScreeningService`, `CallScreenPolicy`, `AllowedNumbersResponse` | Rol "çağrı ekranlama uygulaması" (kullanıcı seçer) | Evet (Android 10+) | – | Orta | **Yok** | Düşük öncelik |
| A11 | Uygulama süre limiti / uyku saati (yumuşak kilit) | Belirli saatte/limitte uygulamayı örtme | `LockFeature`, `LockActivity`, `SleepLockDao`, `TimeLimiter`, `LockClassPeriodLimit`, `DefaultLockEnforcer` | `PACKAGE_USAGE_STATS` + `SYSTEM_ALERT_WINDOW` (kullanıcı verir) | Kısmen: örtü ile engelleme var, işletim sistemi düzeyinde zorlama yok | Enterprise'ta tam | Orta-yüksek | **Yok** | Önce panelde "kurallar" + telefonda görünür örtü ("Ebeveyn kuralı: …"), her zaman geçici kapatma ve kural listesi gösterilir |
| A12 | Uzaktan ekran kilitleme | `lockNow` | `MyAdmin` + `res/xml` `<force-lock/>` | Cihaz yöneticisi etkinleştirme (kullanıcı) | Evet (kullanımdan kalkma yolunda ama çalışır) | – | Düşük | **Yok** | İsteğe bağlı; cihaz yöneticisi **yalnız kilitleme** için, kaldırma engeli için **değil** |
| A13 | Sürüm kontrolü / uygulama içi güncelleme | Yeni APK'yı indirip kurdurma | `AppUpdateInstaller`, `UpdateAppFragment`, `AutoUpdateReceiver`, ayrı `installer` APK | `REQUEST_INSTALL_PACKAGES` (her kurulumda sistem onayı) | Evet | – | Orta | **Yok** (Aşama 4) | Sürüm denetimi + indirme + sistem yükleyici onayı; imzalı sürüm gerektirir |
| A14 | Web filtresi (DNS/VPN tabanlı) | Zararlı/yetişkin sitelerini engeller | `BlockedSitesResponse`, `WebFilterSettingsRepository`, `adult.json`, `dirty_words.json` | `VpnService` onayı veya Private DNS | Evet (VPN diyaloğu) | – | Yüksek | **Yok** | Uzun vadeli; APK içindeki tarayıcı tarama yöntemi (C3) **kullanılmayacak** |
| A15 | Açılışta otomatik başlatma + pil muafiyeti | Servisi yeniden kurar | `BootCompletedReceiver`, `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` | `RECEIVE_BOOT_COMPLETED` | Evet | – | Düşük | **Bilerek yok** | Yalnızca görünür bildirim + kullanıcı açık onayı ile, opt-in; Play kısıtları nedeniyle debug APK'da |

### B grubu: Android Enterprise / özel yönetim

| # | Özellik | Kanıt | Gerekçe | Projemizde |
|---|---|---|---|---|
| B1 | Uygulama askıya alma / gizleme / zorla kaldırma | `REQUEST_DELETE_PACKAGES` (yalnız kullanıcı onaylı silme isteği), diğer yöntem manifestte yok | `setPackagesSuspended`, `setApplicationHidden` için **Device/Profile Owner** gerekir | Yok. Yalnızca resmî DPC kurulu kurumsal cihazda değerlendirilir |
| B2 | Yönetim bağlantısının kaldırılmasının sistem düzeyinde engellenmesi | `UninstallProtectionState`, `UninstallLauncherFragment`, `UninstallPinDecision`, `hasUninstallProtectionEnabled` | Standart Android'de güvenilir yolu yok; Enterprise'ta `setUninstallBlocked` | Yok. Bizde "bağlantıyı kaldırma PIN ile" **uygulama içi** yapılacak (Aşama 7); OS kaldırma engellenmez |
| B3 | Kiosk / lock task, VPN/Wi‑Fi politikaları, kurulum engeli | Manifestte kanıt yok | Yalnız DPC ile mümkün | Yok |

### C grubu: bu projede yapılmayacak / uygulanamaz

| # | Özellik | Kanıt (APK) | Neden C | Bizim yaklaşım |
|---|---|---|---|---|
| C1 | **Arama kaydı** | `LocalCallRecorder`, `CallChunkFile`, `CallFileChunker`, `CallAudioRepository` | Android 9+ üçüncü taraf çağrı kaydını engeller; çalışsa bile yasal onay, karşı tarafın rızası meselesi | Yapılmaz |
| C2 | **Uzaktan gizli mikrofon dinleme** | `SoundRecordCommand`, `MicGate`, `MicrophoneCoordinator`, `GetMicrophoneData`, FGS microphone | Android 14+ arka plandan mikrofon FGS başlatmayı kısıtlar; sessiz dinleme gizli gözetimdir | Yalnız kullanıcı başlatan, görünür, bildirimli oturum (Aşama 11, sonraya) |
| C3 | **Erişilebilirlik ile başka uygulamaların içeriğini okuma** (tarayıcı geçmişi, mesaj uygulaması) | `BrowserScannerEngine`, `BrowserHistoryRepository`, `SupportedBrowsers`, `GoogleMessagesReader`, `MessageNodeInfo`; servis `canRetrieveWindowContent` | Erişilebilirlik API'sinin amaç dışı kullanımı; Android güvenlik modelini dolanmak. Play politikası yasaklar | Yapılmaz |
| C4 | **Erişilebilirlik ile ekran görüntüsü** | `AccessibilityScreenshotEngine`, `canTakeScreenshot`, `ScreenshotCommand` | Aynı sebep; kullanıcı fark etmeden ekran alma | Yapılmaz. Ekran paylaşımı yalnız A7 (MediaProjection + onay) |
| C5 | **Uygulama simgesini gizleme / varsayılan görünmez** | Tek LAUNCHER aktivitesi (`SecondaryActivity`) manifestte **`enabled="false"`**; manifestte etkin LAUNCHER girişi yok; DEX'te `setComponentEnabledSetting`; `isMonitoringTool` meta-verisi. Çalışma zamanı davranışı doğrulanmadı | Spesifikasyonumuz: uygulama gizlenmemeli | **Yapılmaz.** Bizim APK'mız her zaman başlatıcıda görünür |
| C6 | **İşletim sistemi düzeyinde kaldırma engelleme / anti-tamper** | `AntiTamperWalk`, `AntiTamperUiState`, `MyAdmin` (+ `UninstallProtectionState`) | Kullanıcının kaldırma kararını aşar. Standart Android'de aşmak için erişilebilirlik/yönetici suistimali gerekir | Yapılmaz. Yalnız uygulama içi PIN (B2 notu) |
| C7 | **SMS/mesaj içeriği toplama** | `MessagesFeature`, `DailyMessageDao`, `MessagesUseCase`; manifestte `READ_SMS` yok, yani mekanizma büyük olasılıkla C3 | Erişilebilirlikten okuma ya da kısıtlı SMS rolü | Yapılmaz |
| C8 | Panelden arka planda kameranın sessizce açılması | `CameraCommand` + FGS camera | Android 14+ "while-in-use" kısıtı; gizli kamera | Yapılmaz (A8: kullanıcı onayı ile) |

## 4. Mevcut projeyle karşılaştırma (özet)

| Alan | Pinardin child APK | Bizim proje |
|---|---|---|
| Eşleştirme + onay | Var | **Var** |
| Pil/depolama/ağ | Var | **Var** |
| Konum | Geçmiş + geofence | Yalnız son konum |
| Uygulama listesi | Var | **Var** |
| Ekran süresi / kullanım | Var | **Yok** |
| Uygulama kilidi / uyku saati | Var | **Yok** |
| Bildirim paylaşımı | Var | **Yok** |
| Dosya/foto aktarımı | Var | **Var** (25 MB sınırlı, parçalı değil) |
| Panelden istek | FCM komutları | **Var** (60 sn sorgu) |
| Web filtresi | Var (erişilebilirlik tabanlı) | Yok |
| Canlı kamera/ekran/ses | Var (LiveKit) | **Yok** (planlı, onaylı) |
| Güncelleme | Var | **Yok** |
| PIN/kaldırma koruması | OS düzeyinde (C) | Yok (uygulama içi PIN planlı) |
| Gizlilik/şeffaflık | Simge/gizleme ve anti-tamper unsurları | Zorunlu görünürlük, etkinlik günlüğü, tüm veri modülleri varsayılan kapalı |

## 5. Android sürümüne göre teknik sınırlar

- **Dosya/galeri:** Android 13+ Photo Picker (izin gerekmez); eski sürümlerde SAF (`OpenMultipleDocuments`). `MANAGE_EXTERNAL_STORAGE` kullanılmayacak (Play kısıtlı, gereksiz).
- **Bildirim erişimi:** Kullanıcı Ayarlar'dan özel erişim verir; uygulama verip verilmediğini `NotificationManagerCompat.getEnabledListenerPackages` ile denetler. Android 13+ bildirim içeriği "hassas" bildirimlerde gizlenebilir.
- **Kullanım istatistiği:** `UsageStatsManager` + özel erişim; Android 11+ paket görünürlüğü için `<queries>` kullanılır.
- **Arka plan:** Android 14+ kamera/mikrofon FGS yalnız ön plandayken (kullanıcı etkileşimiyle) başlatılabilir. Android 15 `dataSync` FGS için 6 saat sınırı (bizde `onTimeout` bildirimi var).
- **MediaProjection:** Android 14+ her oturumda yeniden onay; token yeniden kullanılamaz.

## 6. Geliştirme planı (spesifikasyondaki aşamalara göre)

1. **Aşama 4 APK Yönetimi (A13 + durum):** cihaz detayında APK sürümü, güncelleme zamanı, izin durumları, bağlantı durumu; panelden "senkronizasyonu durdur/başlat", bakım modu, bağlantı iptali, "yeni sürüm var" kontrolü. Telefon bunları açıkça gösterir.
2. **Aşama 5 Dosya/galeri:** 25 MB sınırı kalkar. Chunk'lı yükleme (oturum + parça + SHA-256), devam ettirme, diske akış (veritabanı bytea yerine disk volume), kota/disk takibi, aktarım geçmişi, duraklat/yeniden dene, tür/boyut denetimi.
3. **Aşama 6 Bildirim yönetimi (A3).**
4. **Aşama 7 PIN yönetimi:** uygulama içi PIN (argon2id), deneme sınırı; kritik işlemlerde ek doğrulama. Sunucu yetkilendirmesinin yerine geçmez.
5. **Aşama 8 Cihaz detay + veri modülleri:** tüm modüller için anahtar, izin durumu, son eşitleme, saklama süresi, silme. Ekran süresi (A2) ve konum geçmişi (A1) bu aşamada.
6. **Aşama 9 İsteğe bağlı A özellikleri:** A11 yumuşak kilit, A12, A9, A10, A1 geofence.
7. **Aşama 10 testler/regresyon, Aşama 11 VDS öncesi rapor** (VDS'ye geçilmez).
8. **Canlı oturumlar (A7/A8):** her zaman son sırada, görünür ve onaylı.

C grubu maddeler (C1–C8) hiçbir aşamada uygulanmaz.
