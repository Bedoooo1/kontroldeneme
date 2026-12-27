package com.mdm.client

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Ön plan servisi: kalıcı bildirimle "bu cihaz yönetiliyor" bilgisini her zaman gösterir
 * ve düzenli aralıkla cihaz durumunu sunucuya raporlar.
 */
class SyncService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val store = Store(applicationContext)
        createChannel()
        getSystemService(NotificationManager::class.java).cancel(STOPPED_ID)
        var type = ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        // Konum türü yalnızca paylaşım açık ve sistem izni verilmişken eklenir (aksi halde Android 14 hata verir).
        if (Build.VERSION.SDK_INT >= 29 && store.shareLocation && LocationReader.granted(this))
            type = type or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
        // startForeground, startForegroundService'ten sonra her koşulda ve ilk iş çağrılır (aksi halde 5 sn sonra çöker).
        if (!enterForeground(store, type)) { stopSelf(); return START_NOT_STICKY }
        if (store.deviceToken == null) { stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); return START_NOT_STICKY }
        if (job?.isActive != true) {
            job = scope.launch {
                while (isActive && store.deviceToken != null) {
                    Syncer.run(applicationContext, store)
                    if (isActive && store.deviceToken != null)
                        getSystemService(NotificationManager::class.java).notify(NOTIF_ID, notification(store))
                    delay(INTERVAL_MS)
                }
                stopSelf()
            }
        }
        return START_STICKY
    }

    private fun enterForeground(store: Store, type: Int): Boolean {
        fun start(t: Int) = ServiceCompat.startForeground(this, NOTIF_ID, notification(store), t)
        return try { start(type); true } catch (e: Exception) {
            // Konum türü reddedildiyse yalnız veri eşitleme türüyle yeniden dene; arka plandan başlatma yasaksa vazgeç.
            if (type != ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) {
                try { start(ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC); return true } catch (_: Exception) {}
            }
            AppState.syncError = "Servis arka planda başlatılamadı; uygulamayı açın (Kod: S-FGS)"
            false
        }
    }

    /** Android 15+: veri eşitleme ön plan servisi günde yaklaşık 6 saatle sınırlıdır; süre dolunca durup kullanıcıyı bilgilendirir. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        getSystemService(NotificationManager::class.java).notify(STOPPED_ID, NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Eşitleme durdu")
            .setContentText("Android'in arka plan süre sınırı doldu. Yeniden başlatmak için dokunun.")
            .setAutoCancel(true).setContentIntent(open).build())
        stopSelf()
    }

    override fun onDestroy() {
        scope.cancel()
        stopForeground(STOP_FOREGROUND_REMOVE)
        getSystemService(NotificationManager::class.java).cancel(NOTIF_ID)
        super.onDestroy()
    }

    private fun createChannel() {
        val ch = NotificationChannel(CHANNEL, "Yönetim durumu", NotificationManager.IMPORTANCE_LOW)
        ch.description = "Bu cihazın yönetim paneline bağlı olduğunu gösterir."
        getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
    }

    private fun notification(store: Store): Notification {
        val host = store.serverUrl?.substringAfter("://")?.substringBefore("/") ?: ""
        val last = store.lastSync.takeIf { it > 0 }
            ?.let { SimpleDateFormat("HH:mm", Locale("tr", "TR")).format(Date(it)) } ?: "—"
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        // Bakım modunda da servis/bildirim görünür kalır; yalnızca metin durumu yansıtır (gizli çalışma yok).
        val title = if (store.paused) "Bu cihaz yönetiliyor · Bakım modu" else "Bu cihaz yönetiliyor"
        val text = if (store.paused) "Veri paylaşımı panelden durduruldu · ayarlar için dokunun"
                   else "$host · son eşitleme $last · ayarlar için dokunun"
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open)
            .build()
    }

    companion object {
        private const val CHANNEL = "mdm_status"
        private const val NOTIF_ID = 1
        private const val STOPPED_ID = 2
        private const val INTERVAL_MS = 60_000L
    }
}
