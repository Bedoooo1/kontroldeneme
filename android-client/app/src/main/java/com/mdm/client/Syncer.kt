package com.mdm.client

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.BatteryManager
import android.os.Build
import android.os.Environment
import android.os.StatFs
import androidx.core.content.ContextCompat
import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

enum class Screen { PAIR, WAITING, STATUS }

/** Arayüzün gözlemlediği ortak durum. */
object AppState {
    var screen by mutableStateOf(Screen.PAIR)
    var message by mutableStateOf<String?>(null)
    var lastSync by mutableLongStateOf(0L)
    var syncError by mutableStateOf<String?>(null)
    var requests by mutableStateOf<List<ReqItem>>(emptyList())
    var activity by mutableStateOf<List<Pair<Long, String>>>(emptyList())
    /** Panelden bakım modu açıldı mı (true iken ek veri gönderilmez, servis/bildirim görünür kalır). */
    var paused by mutableStateOf(false)
    /** Panelden uzaktan kilit istendi mi (uygulanması cihaz yöneticisi iznini gerektirir, henüz ayrı adımda eklenecek). */
    var lockRequested by mutableStateOf(false)
}

object ReportBuilder {
    fun appVersion(ctx: Context): String =
        try { ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName ?: "" } catch (e: Exception) { "" }

    /** Yalnızca kullanıcının paylaşıma açtığı alanlar eklenir. */
    fun build(ctx: Context, store: Store): JSONObject {
        val o = JSONObject()
            .put("model", Build.MODEL ?: "").put("manufacturer", Build.MANUFACTURER ?: "")
            .put("android_version", Build.VERSION.RELEASE ?: "").put("app_version", appVersion(ctx))
        if (store.shareBattery) {
            val i = ctx.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
            val level = i?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
            val scale = i?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
            if (level >= 0 && scale > 0) o.put("battery_level", (level * 100) / scale)
            val st = i?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
            o.put("battery_charging", st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL)
        }
        if (store.shareStorage) {
            val s = StatFs(Environment.getDataDirectory().path)
            o.put("storage_total", s.totalBytes).put("storage_free", s.availableBytes)
        }
        if (store.shareNetwork) o.put("network_type", network(ctx))
        o.put("permissions", JSONObject().put("notifications", notificationsGranted(ctx)).put("app_list", store.shareApps).put("location", store.shareLocation && LocationReader.granted(ctx)))
        return o
    }

    /** Yalnızca başlatıcıda görünen uygulamalar (manifest <queries> ile); QUERY_ALL_PACKAGES kullanılmaz. */
    fun installedApps(ctx: Context): JSONArray {
        val pm = ctx.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val seen = HashSet<String>()
        val arr = JSONArray()
        for (ri in pm.queryIntentActivities(intent, 0)) {
            val pkg = ri.activityInfo.packageName
            if (arr.length() >= 1500 || !seen.add(pkg)) continue
            val ver = try { pm.getPackageInfo(pkg, 0).versionName ?: "" } catch (e: Exception) { "" }
            arr.put(JSONObject().put("package", pkg).put("name", ri.loadLabel(pm).toString().take(120)).put("version", ver.take(64)))
        }
        return arr
    }

    /** Bildirim izni ve uygulama bildirimleri açık mı (Android 13 öncesinde yalnızca ayar). */
    fun notificationsGranted(ctx: Context): Boolean =
        androidx.core.app.NotificationManagerCompat.from(ctx).areNotificationsEnabled() && permissionGranted(ctx)

    private fun permissionGranted(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun network(ctx: Context): String {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return "none"
        return when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "cellular"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> "ethernet"
            else -> "other"
        }
    }
}

object Syncer {
    private const val APPS_REFRESH_MS = 6 * 60 * 60 * 1000L

    /** Ek verilerin hatası ana eşitlemeyi bozmaz; 401 ise bağlantı kaldırılmıştır ve yukarı fırlatılır. */
    private suspend fun extra(area: String, label: String, block: suspend () -> Unit) {
        try { block() } catch (e: ApiException) {
            if (e.code == 401) throw e
            AppState.syncError = "$label gönderilemedi: ${e.friendly(area)}"
        } catch (e: IOException) { AppState.syncError = "$label gönderilemedi: ${e.friendly(area)}"
        } catch (e: kotlinx.coroutines.CancellationException) { throw e
        } catch (e: Exception) { AppState.syncError = "$label gönderilemedi: ${e.friendly(area)}" }
    }

    /** Panelden gelen istekleri çeker ve her yeni istek için bildirim gösterir. Hiçbir veri kendiliğinden gönderilmez. */
    private fun syncRequests(ctx: Context, store: Store, api: Api, token: String) {
        val list = api.requests(token)
        AppState.requests = list
        val seen = store.seenRequests
        val ids = list.map { it.id }.toSet()
        list.filter { it.id !in seen }.forEach { RequestNotifier.show(ctx, it) }
        (seen - ids).forEach { RequestNotifier.cancel(ctx, it) }   // panelden iptal edilen/kapanan isteklerin bildirimi kalkar
        store.seenRequests = ids
    }

    private const val TOKEN_MAX_AGE_MS = 30L * 24 * 60 * 60 * 1000

    /** Cihaz tokenı 30 günde bir yenilenir; çalınmış bir token sınırsız süre geçerli kalmaz. */
    private fun rotateTokenIfDue(store: Store, api: Api, token: String) {
        val now = System.currentTimeMillis()
        if (store.tokenAt == 0L) { store.tokenAt = now; return }
        if (now - store.tokenAt < TOKEN_MAX_AGE_MS) return
        store.deviceToken = api.rotateToken(token)
        store.tokenAt = now
        store.addLog("Cihaz anahtarı yenilendi")
    }

    private const val LOC_INTERVAL_MS = 5 * 60 * 1000L

    /** Açıksa son konum ~5 dakikada bir gönderilir; kapalıysa ya da sistem izni geri alındıysa sunucudaki kopya silinir. */
    private suspend fun syncLocation(ctx: Context, store: Store, api: Api, token: String) {
        // Sistem izni geri alındıysa tercih de kapanır: izin tekrar verilince onaysız yeniden başlamaz.
        if (store.shareLocation && !LocationReader.granted(ctx)) store.shareLocation = false
        if (store.shareLocation) {
            val now = System.currentTimeMillis()
            if (!store.locOnServer || now - store.locPushedAt >= LOC_INTERVAL_MS) {
                val loc = LocationReader.read(ctx) ?: return
                api.putLocation(token, loc.latitude, loc.longitude, if (loc.hasAccuracy()) loc.accuracy else null, loc.time)
                if (!store.locOnServer) store.addLog("Konum paylaşılmaya başladı (yaklaşık 5 dakikada bir, yalnızca son konum)")
                store.locPushedAt = now; store.locOnServer = true
            }
        } else if (store.locOnServer) {
            api.deleteLocation(token)
            store.locOnServer = false
            store.addLog("Konum sunucudan silindi")
        }
    }

    /** Açıksa liste (değişince ya da 6 saatte bir) gönderilir; kapatılınca sunucudaki kopya silinir. */
    private fun syncApps(ctx: Context, store: Store, api: Api, token: String) {
        if (store.shareApps) {
            val apps = ReportBuilder.installedApps(ctx)
            val h = apps.toString().hashCode()
            val now = System.currentTimeMillis()
            if (!store.appsOnServer || h != store.appsHash || now - store.appsPushedAt > APPS_REFRESH_MS) {
                api.putApps(token, apps)
                if (!store.appsOnServer) store.addLog("Uygulama listesi paylaşılmaya başladı (${apps.length()} uygulama)")
                else if (h != store.appsHash) store.addLog("Uygulama listesi güncellendi (${apps.length()} uygulama)")
                store.appsHash = h; store.appsPushedAt = now; store.appsOnServer = true
            }
        } else if (store.appsOnServer) {
            api.deleteApps(token)
            store.appsOnServer = false
            store.addLog("Uygulama listesi sunucudan silindi")
        }
    }

    /** Bir rapor gönderir. 401 gelirse bağlantı panelden kaldırılmış demektir: yerel veriyi siler. */
    private val lock = Mutex()

    /** Aynı anda tek eşitleme çalışır (servis döngüsü, düğme ve izin geri çağrıları çakışmasın). */
    suspend fun run(ctx: Context, store: Store) = lock.withLock { withContext(Dispatchers.IO) { runOnce(ctx, store) } }

    /** Bakım modu ve uzaktan kilit bayraklarını okur; sunucuyla bağlantının koptuğunu göstermez (ayrı try). */
    private suspend fun syncCommands(store: Store, api: Api, token: String) {
        val c = api.commands(token)
        if (c.paused != store.paused) {
            store.paused = c.paused
            store.addLog(if (c.paused) "Bakım modu açıldı: panelden ek veri paylaşımı durduruldu" else "Bakım modu kapatıldı: paylaşım normal şekilde sürüyor")
        }
        AppState.paused = c.paused
        AppState.lockRequested = c.lockRequested
    }

    private suspend fun runOnce(ctx: Context, store: Store) {
        val token = store.deviceToken ?: return
        val server = store.serverUrl ?: return
        try {
            val api = Api(server)
            // Kalp atışı (report) bakım modunda da gönderilir: panel cihazın hâlâ çevrimiçi olduğunu görsün.
            api.report(token, ReportBuilder.build(ctx, store))
            store.lastSync = System.currentTimeMillis()
            AppState.lastSync = store.lastSync
            AppState.syncError = null
            extra("C", "Komutlar") { syncCommands(store, api, token) }
            if (!store.paused) {
                extra("U", "Uygulama listesi") { syncApps(ctx, store, api, token) }
                extra("I", "İstekler") { syncRequests(ctx, store, api, token) }
                extra("L", "Konum") { syncLocation(ctx, store, api, token) }
            }
            extra("T", "Anahtar yenileme") { rotateTokenIfDue(store, api, token) }   // en sonda: diğer istekler eski tokenla biter
        } catch (e: ApiException) {
            if (e.code == 401) {
                store.clearAll()
                Cleanup.purge(ctx)
                ctx.stopService(Intent(ctx, SyncService::class.java))
                AppState.message = "Bağlantı panelden kaldırıldı. Yeniden eşleştirmeniz gerekir."
                AppState.screen = Screen.PAIR
            } else AppState.syncError = e.friendly("S")
        } catch (e: IOException) {
            AppState.syncError = e.friendly("S")
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {   // ör. sunucu yerine captive portal HTML'i dönerse JSON hatası: çökme yerine kodlu mesaj
            AppState.syncError = e.friendly("S")
        }
    }
}

/** Gizli/geçici verileri (çekilen fotoğraflar, yarım kalan yüklemeler, istek bildirimleri) temizler. */
object Cleanup {
    /** Açılışta yarım kalmış yükleme kopyalarını (upload*.tmp) siler. Çekilen fotoğraflar kamera dönüşü için korunur. */
    fun purgeStale(ctx: Context) {
        try {
            ctx.cacheDir.listFiles { f -> f.name.startsWith("upload") }?.forEach { it.delete() }
        } catch (_: Exception) {}
    }

    /** Çekilen fotoğrafı gönderim/vazgeçme sonrası siler. */
    fun purgeShots(ctx: Context) { try { java.io.File(ctx.cacheDir, "shots").deleteRecursively() } catch (_: Exception) {} }

    fun purge(ctx: Context) {
        try {
            java.io.File(ctx.cacheDir, "shots").deleteRecursively()
            ctx.cacheDir.listFiles { f -> f.name.startsWith("upload") }?.forEach { it.delete() }
            AppState.requests = emptyList()
            ctx.getSystemService(android.app.NotificationManager::class.java).cancelAll()
        } catch (_: Exception) {}
    }
}
