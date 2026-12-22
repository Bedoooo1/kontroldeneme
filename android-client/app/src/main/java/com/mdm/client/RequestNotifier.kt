package com.mdm.client

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat

/** Panelden gelen isteği bildirim olarak gösterir; dokununca uygulama açılır ve kullanıcı kabul eder ya da reddeder. */
object RequestNotifier {
    private const val CHANNEL = "mdm_requests"

    fun cancel(ctx: Context, id: String) {
        ctx.getSystemService(NotificationManager::class.java).cancel(id.hashCode())
    }

    fun show(ctx: Context, r: ReqItem) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Panel istekleri", NotificationManager.IMPORTANCE_HIGH))
        val what = if (r.kind == "photo") "bir fotoğraf" else "bir dosya"
        val open = PendingIntent.getActivity(ctx, r.id.hashCode(), Intent(ctx, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        nm.notify(r.id.hashCode(), NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Yönetim paneli $what istiyor")
            .setContentText(if (r.note.isBlank()) "Kabul etmek ya da reddetmek için dokunun." else r.note)
            .setAutoCancel(true).setContentIntent(open).build())
    }
}
