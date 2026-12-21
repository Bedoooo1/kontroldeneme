package com.mdm.client

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

data class Picked(val uri: Uri, val name: String, val size: Long)

/** Yalnızca kullanıcının sistem seçicisinden KENDİSİNİN seçtiği dosyaları gönderir; tarama yapmaz, depolama izni istemez. */
object FileSender {
    const val MAX_BYTES = 25L * 1024 * 1024
    const val MAX_FILES = 20

    fun describe(ctx: Context, uri: Uri): Picked {
        var name = "dosya"; var size = -1L
        ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val ni = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val si = c.getColumnIndex(OpenableColumns.SIZE)
                if (ni >= 0 && !c.isNull(ni)) name = c.getString(ni)
                if (si >= 0 && !c.isNull(si)) size = c.getLong(si)
            }
        }
        return Picked(uri, name, size)
    }

    fun readable(bytes: Long): String = when {
        bytes < 0 -> "?"
        bytes < 1024 * 1024 -> "${bytes / 1024 + 1} KB"
        else -> "%.1f MB".format(bytes / 1048576.0)
    }

    suspend fun send(ctx: Context, store: Store, items: List<Picked>): String = withContext(Dispatchers.IO) {
        val token = store.deviceToken; val server = store.serverUrl
        if (token == null || server == null) return@withContext "Bağlantı yok."
        val api = Api(server)
        var ok = 0
        val problems = mutableListOf<String>()
        for (p in items) {
            if (p.size <= 0 || p.size > MAX_BYTES) {
                problems += "${p.name}: boş, okunamadı ya da 25 MB sınırını aşıyor"; continue
            }
            try {
                val mime = ctx.contentResolver.getType(p.uri) ?: "application/octet-stream"
                api.uploadFile(token, p.name, mime, p.size) {
                    ctx.contentResolver.openInputStream(p.uri) ?: throw IOException("Dosya açılamadı")
                }
                ok++
            } catch (e: Exception) { problems += "${p.name}: ${e.friendly()}" }
        }
        buildString {
            append("$ok dosya gönderildi.")
            if (problems.isNotEmpty()) append("\nGönderilemeyenler:\n" + problems.joinToString("\n"))
        }
    }
}
