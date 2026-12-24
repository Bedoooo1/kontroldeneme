# Güvenlik

## İlkeler
- Uygulama gizli çalışmaz: telefonda ön plan bildirimi, durum ekranı ve etkinlik günlüğü vardır; başlatıcı simgesi her zaman görünür.
- Tüm veri modülleri (uygulama listesi, konum, dosya, bildirim...) varsayılan KAPALI; telefonda açık onayla açılır, kapatınca sunucudaki verisi silinir.
- Android izinleri/güvenlik mekanizmaları aşılmaz. Erişilebilirlik servisi, cihaz yöneticisiyle kaldırma engeli, gizli kamera/mikrofon/ekran yoktur (bkz. `APK_FEATURE_ANALYSIS.md`, C grubu).
- Kullanıcılar birbirinden izole; her istekte sahiplik denetlenir (başkasının kaynağı 404).

## Kimlik doğrulama
Argon2id, 15 dk JWT (oturum DB'de her istekte doğrulanır), döndürülen httpOnly refresh çerezi, CSRF çift gönderim, TOTP 2FA + kurtarma kodları, giriş kilidi, IP hız sınırı.

## Cihaz
Tek kullanımlık 10 dk eşleştirme kodu (HMAC, atomik tek kullanım), cihaz token'ı yalnız hash'li saklanır ve 30 günde döner.

## Bilinen sınırlar
`PROJECT_STATUS.md` > "Denetimde bulunup bilerek ertelenenler" ve "Bilinen eksikler".

## Açık bildirimi
Güvenlik açığı bulursanız depo sahibine özel olarak bildirin.
