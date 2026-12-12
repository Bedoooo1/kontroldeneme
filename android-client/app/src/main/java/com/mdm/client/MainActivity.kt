package com.mdm.client

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.ui.Modifier
import androidx.core.content.ContextCompat

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = Store(applicationContext)
        AppState.lastSync = store.lastSync
        AppState.screen = when {
            store.deviceToken != null -> Screen.STATUS
            store.deviceId != null && store.pollSecret != null -> Screen.WAITING
            else -> Screen.PAIR
        }
        if (store.deviceToken != null) startSync(this)

        setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                Surface(Modifier.safeDrawingPadding(), color = MaterialTheme.colorScheme.background) {
                    MdmApp(store, onPaired = { startSync(this) }, onStop = { stopService(Intent(this, SyncService::class.java)) })
                }
            }
        }
    }

    companion object {
        fun startSync(ctx: Context) =
            ContextCompat.startForegroundService(ctx, Intent(ctx, SyncService::class.java))

        val notificationPermission: String? =
            if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS else null
    }
}
