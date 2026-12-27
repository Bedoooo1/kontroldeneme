package com.mdm.client

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/** Token ve eşleştirme bilgileri Android Keystore destekli şifreli depoda tutulur. */
class Store(context: Context) {
    private val prefs: SharedPreferences = create(context)

    private companion object {
        fun build(context: Context): SharedPreferences = EncryptedSharedPreferences.create(
            context, "mdm_secure",
            MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )

        /** Keystore anahtarı bozulduysa (yedekten dönüş, kilit değişimi) çökmek yerine depoyu sıfırlar; yeniden eşleştirme gerekir. */
        fun create(context: Context): SharedPreferences = try { build(context) } catch (e: Exception) {
            context.deleteSharedPreferences("mdm_secure")
            build(context)
        }
    }

    var serverUrl: String?
        get() = prefs.getString("server_url", null)
        set(v) = prefs.edit { putString("server_url", v) }
    var deviceId: String?
        get() = prefs.getString("device_id", null)
        set(v) = prefs.edit { putString("device_id", v) }
    var pollSecret: String?
        get() = prefs.getString("poll_secret", null)
        set(v) = prefs.edit { putString("poll_secret", v) }
    var deviceToken: String?
        get() = prefs.getString("device_token", null)
        set(v) = prefs.edit { putString("device_token", v) }
    var tokenAt: Long   // tokenın son yenilendiği zaman (0 = henüz kaydedilmedi)
        get() = prefs.getLong("token_at", 0L)
        set(v) = prefs.edit { putLong("token_at", v) }
    var lastSync: Long
        get() = prefs.getLong("last_sync", 0L)
        set(v) = prefs.edit { putLong("last_sync", v) }

    /** Panelin bakım modu (veri gönderimini durdur, servis/bildirim görünür kalır). Yalnızca sunucudan okunur. */
    var paused: Boolean
        get() = prefs.getBoolean("paused", false)
        set(v) = prefs.edit { putBoolean("paused", v) }

    // Veri paylaşım tercihleri: kapalıysa ilgili alan rapora hiç eklenmez.
    var shareBattery: Boolean
        get() = prefs.getBoolean("share_battery", true)
        set(v) = prefs.edit { putBoolean("share_battery", v) }
    var shareStorage: Boolean
        get() = prefs.getBoolean("share_storage", true)
        set(v) = prefs.edit { putBoolean("share_storage", v) }
    var shareNetwork: Boolean
        get() = prefs.getBoolean("share_network", true)
        set(v) = prefs.edit { putBoolean("share_network", v) }

    // Uygulama listesi: varsayılan KAPALI; yalnızca kullanıcı açıkça onaylarsa paylaşılır.
    var shareApps: Boolean
        get() = prefs.getBoolean("share_apps", false)
        set(v) = prefs.edit { putBoolean("share_apps", v) }
    var appsHash: Int
        get() = prefs.getInt("apps_hash", 0)
        set(v) = prefs.edit { putInt("apps_hash", v) }
    var appsPushedAt: Long
        get() = prefs.getLong("apps_pushed_at", 0L)
        set(v) = prefs.edit { putLong("apps_pushed_at", v) }
    var appsOnServer: Boolean
        get() = prefs.getBoolean("apps_on_server", false)
        set(v) = prefs.edit { putBoolean("apps_on_server", v) }

    // Konum: varsayılan KAPALI; yalnızca kullanıcı açıkça onaylar ve sistem izni verirse gönderilir.
    var shareLocation: Boolean
        get() = prefs.getBoolean("share_location", false)
        set(v) = prefs.edit { putBoolean("share_location", v) }
    var locPushedAt: Long
        get() = prefs.getLong("loc_pushed_at", 0L)
        set(v) = prefs.edit { putLong("loc_pushed_at", v) }
    var locOnServer: Boolean
        get() = prefs.getBoolean("loc_on_server", false)
        set(v) = prefs.edit { putBoolean("loc_on_server", v) }

    /** Bildirimi gösterilmiş bekleyen istek kimlikleri (süreç yeniden başlasa da tekrar bildirilmez). */
    var seenRequests: Set<String>
        get() = prefs.getStringSet("seen_requests", emptySet()) ?: emptySet()
        set(v) = prefs.edit { putStringSet("seen_requests", v) }

    /** Cihazda tutulan, kullanıcının "neler paylaşıldı" şeffaflık günlüğü (son 30 kayıt). */
    fun addLog(text: String) {
        val lines = (prefs.getString("activity", "") ?: "").lines().filter { it.isNotBlank() }
        val updated = (listOf("${System.currentTimeMillis()}|${text.replace('\n', ' ')}") + lines).take(30)
        prefs.edit { putString("activity", updated.joinToString("\n")) }
        AppState.activity = recentLog()
    }

    fun recentLog(n: Int = 8): List<Pair<Long, String>> =
        (prefs.getString("activity", "") ?: "").lines().filter { it.contains('|') }.take(n).map {
            (it.substringBefore('|').toLongOrNull() ?: 0L) to it.substringAfter('|')
        }

    fun clearPairing() = prefs.edit { remove("device_id"); remove("poll_secret") }

    /** Bağlantıyı tamamen unutur (sunucu adresi kolaylık için kalır). */
    fun clearAll() = prefs.edit {
        remove("device_id"); remove("poll_secret"); remove("device_token"); remove("last_sync")
        remove("apps_hash"); remove("apps_pushed_at"); remove("apps_on_server"); remove("share_apps")
        remove("share_location"); remove("loc_pushed_at"); remove("loc_on_server"); remove("seen_requests"); remove("token_at"); remove("activity"); remove("paused")
    }
}
