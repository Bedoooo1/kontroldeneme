package com.mdm.client

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import androidx.core.os.CancellationSignal
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

/** Konumu yalnızca kullanıcı sistem iznini verdiyse ve paylaşım açıksa okur. İzinleri atlatmaya çalışmaz. */
object LocationReader {
    fun granted(ctx: Context): Boolean =
        ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    @SuppressLint("MissingPermission")
    suspend fun read(ctx: Context): Location? {
        if (!granted(ctx)) return null
        val lm = ctx.getSystemService(LocationManager::class.java) ?: return null
        val enabled = listOf(LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER).filter {
            try { lm.isProviderEnabled(it) } catch (e: Exception) { false }
        }
        var best: Location? = null
        for (p in enabled) {
            val loc = try {
                withTimeoutOrNull(10_000L) {
                    suspendCancellableCoroutine<Location?> { c ->
                        val sig = CancellationSignal()
                        c.invokeOnCancellation { sig.cancel() }
                        LocationManagerCompat.getCurrentLocation(lm, p, sig, ContextCompat.getMainExecutor(ctx)) { c.resume(it) }
                    }
                }
            } catch (e: SecurityException) { null }
            if (loc != null && (best == null || loc.accuracy < best.accuracy)) best = loc
            if (best != null && best.accuracy < 100f) break
        }
        if (best != null) return best
        return enabled.mapNotNull { try { lm.getLastKnownLocation(it) } catch (e: SecurityException) { null } }.maxByOrNull { it.time }
    }
}
