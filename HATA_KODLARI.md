# Hata kodları

Uygulama ve panel hata mesajlarının sonunda `(Kod: ...)` yazar. Sorun bildirirken bu kodu (ve varsa dosya adını) yazmanız yeterlidir.

## Android uygulaması

Kod biçimi: `<ALAN>-<NEDEN>`

| Alan | Anlamı |
|---|---|
| E | Eşleştirme (kod girme, onay bekleme) |
| S | Eşitleme (pil/depolama/ağ raporu) |
| U | Uygulama listesi gönderimi |
| L | Konum gönderimi |
| I | Panel istekleri (fotoğraf/dosya iste) |
| T | Cihaz anahtarı yenileme |
| D | Dosya gönderimi |

| Neden | Anlamı | Ne yapmalı |
|---|---|---|
| `-400` | Sunucu isteği geçersiz buldu (ör. eşleştirme kodu yanlış/süresi dolmuş) | Panelden yeni kod üret |
| `-401` | Cihaz yetkisi yok veya bağlantı panelden kaldırıldı | Yeniden eşleştir |
| `-404` | Sunucuda bu uç yok: sunucu eski sürüm | Sunucuyu yeni zip ile `docker compose up -d --build` yap |
| `-405` | Yöntem desteklenmiyor: sunucu eski sürüm | Aynı (sunucuyu güncelle) |
| `-409` | Kota doldu (dosya) | Panelden eski dosyaları sil |
| `-413` | Dosya çok büyük ya da nginx sınırı | Sunucuyu `--build` ile güncelle; dosya ≤ 25 MB |
| `-422` | Gönderilen veri geçersiz | Kodu ve ekran görüntüsünü gönder |
| `-429` | Çok sık istek (hız sınırı) | 1 dakika bekle |
| `-500` | Sunucu içi hata | `docker compose logs backend --tail 40` çıktısını gönder |
| `-502`, `-503`, `-504` | Backend çalışmıyor / yanıt vermiyor | `docker compose ps -a` ve backend logu |
| `-AG` | Ağ hatası: sunucuya ulaşılamadı | Aynı Wi-Fi, doğru IP, güvenlik duvarı |
| `S-FGS` | Servis arka planda başlatılamadı (Android kısıtı) | Uygulamayı aç; servis öne gelince başlar |
| `-GECERSIZ` | Girilen ya da uygulamanın ürettiği değer geçersiz (ör. sunucu adresi); metin nedeni söyler | Metni ve kodu gönder |
| `-HATA:<Sınıf>` | Beklenmeyen uygulama hatası; `<Sınıf>` istisna adıdır | Kodu aynen gönder |

Yalnızca dosya gönderimine özel kodlar:

| Kod | Anlamı |
|---|---|
| `D-BOYUT` | Dosya 25 MB sınırını aşıyor |
| `D-BOS` | Dosya boş |
| `D-ACMA` | Dosya açılamadı (seçici izni kaybolmuş olabilir; yeniden seç) |
| `I-KAMERA:<Sınıf>` | Kamera uygulaması açılamadı (cihazda kamera uygulaması yok ya da FileProvider hatası) |
| `D-BAGLANTI-YOK` | Cihaz sunucuya bağlı değil (eşleştirme yok) |

## Yönetim paneli

| Kod | Anlamı |
|---|---|
| `P-<durum>` | Panelin API isteği `<durum>` HTTP koduyla başarısız oldu (ör. `P-502` backend çalışmıyor) |
| `P-D-<durum>` | Panelden dosya indirme başarısız oldu |

HTTP durum kodlarının anlamı yukarıdaki tablodaki `-<durum>` satırlarıyla aynıdır.
