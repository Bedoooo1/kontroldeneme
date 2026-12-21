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
        if (store.deviceToken == null) { stopSelf(); return START_NOT_STICKY }
        createChannel()
        var type = ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        // Konum türü yalnızca paylaşım açık ve sistem izni verilmişken eklenir (aksi halde Android 14 hata verir).
        if (Build.VERSION.SDK_INT >= 29 && store.shareLocation && LocationReader.granted(this))
            type = type or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
        ServiceCompat.startForeground(this, NOTIF_ID, notification(store), type)
        if (job?.isActive != true) {
            job = scope.launch {
                while (isActive && store.deviceToken != null) {
                    Syncer.run(applicationContext, store)
                    getSystemService(NotificationManager::class.java).notify(NOTIF_ID, notification(store))
                    delay(INTERVAL_MS)
                }
                stopSelf()
            }
        }
        return START_STICKY
    }

    override fun onDestroy() { scope.cancel(); super.onDestroy() }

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
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Bu cihaz yönetiliyor")
            .setContentText("$host · son eşitleme $last · ayarlar için dokunun")
            .setOngoing(true).setOnlyAlertOnce(true).setContentIntent(open)
            .build()
    }

    companion object {
        private const val CHANNEL = "mdm_status"
        private const val NOTIF_ID = 1
        private const val INTERVAL_MS = 60_000L
    }
}
