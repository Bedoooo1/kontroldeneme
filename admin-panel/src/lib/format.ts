export const bytes = (n: number | null | undefined) => {
  if (n == null) return "—";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${u[i]}`;
};
export const ago = (iso: string | null) => {
  if (!iso) return "Hiç";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "az önce";
  if (s < 3600) return `${Math.floor(s / 60)} dk önce`;
  if (s < 86400) return `${Math.floor(s / 3600)} sa önce`;
  return new Date(iso).toLocaleDateString("tr-TR");
};
export const dateTime = (iso: string) => new Date(iso).toLocaleString("tr-TR");
export const PERMISSION_LABELS: Record<string, string> = {
  location: "Konum", notifications: "Bildirim bilgisi", storage_files: "Seçilen dosyalar",
  photos: "Seçilen fotoğraflar", camera: "Kamera oturumu", screen_capture: "Ekran paylaşımı", app_list: "Yüklü uygulamalar",
};
export const EVENT_LABELS: Record<string, string> = {
  pair_requested: "Eşleştirme istendi", approved: "Eşleştirme onaylandı", rejected: "Eşleştirme reddedildi",
  revoked: "Bağlantı iptal edildi", renamed: "Yeniden adlandırıldı", permission_changed: "İzin değişti",
  unpaired_by_device: "Cihazdan bağlantı kaldırıldı", file_received: "Cihazdan dosya alındı", request_created: "Panelden istek gönderildi", request_declined: "Cihaz sahibi isteği reddetti",
};
export const AUDIT_LABELS: Record<string, string> = {
  login: "Giriş yapıldı", login_failed: "Başarısız giriş", logout: "Çıkış yapıldı", logout_all: "Tüm oturumlar kapatıldı",
  register: "Hesap oluşturuldu", account_locked: "Hesap kilitlendi", session_revoked: "Oturum sonlandırıldı",
  refresh_reuse_detected: "Oturum token yeniden kullanımı tespit edildi", password_reset_requested: "Şifre sıfırlama istendi",
  password_reset_done: "Şifre sıfırlandı", "2fa_enabled": "2FA açıldı", "2fa_disabled": "2FA kapatıldı", "2fa_failed": "Başarısız 2FA kodu",
  pairing_code_created: "Eşleştirme kodu üretildi", pairing_key_rotated: "Eşleştirme anahtarı yenilendi",
  device_pair_requested: "Cihaz eşleştirme istedi", device_approved: "Cihaz onaylandı", device_rejected: "Cihaz reddedildi",
  device_revoked: "Cihaz bağlantısı iptal edildi", device_deleted: "Cihaz silindi", device_renamed: "Cihaz yeniden adlandırıldı",
  device_unpaired_by_device: "Cihaz bağlantıyı kaldırdı", file_downloaded: "Dosya indirildi", password_changed: "Parola değiştirildi", recovery_codes_renewed: "2FA kurtarma kodları yenilendi", password_change_failed: "Parola değiştirme denemesi başarısız", request_created: "İstek gönderildi", file_deleted: "Dosya silindi",
};
