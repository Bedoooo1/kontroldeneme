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

    /** İçeriği önce geçici dosyaya kopyalar: boyutu bilmeyen sağlayıcılarda da çalışır ve gönderilen uzunluk kesin olur. */
    private fun stage(ctx: Context, p: Picked): java.io.File {
        val tmp = java.io.File.createTempFile("upload", ".tmp", ctx.cacheDir)
        try {
            val input = ctx.contentResolver.openInputStream(p.uri) ?: throw AppError("D-ACMA", "Dosya açılamadı")
            var n = 0L
            input.use { ins ->
                tmp.outputStream().use { out ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val r = ins.read(buf)
                        if (r < 0) break
                        n += r
                        if (n > MAX_BYTES) throw AppError("D-BOYUT", "25 MB sınırını aşıyor")
                        out.write(buf, 0, r)
                    }
                }
            }
            if (n == 0L) throw AppError("D-BOS", "Dosya boş")
            return tmp
        } catch (e: Exception) { tmp.delete(); throw e }
    }

    suspend fun send(ctx: Context, store: Store, items: List<Picked>, requestId: String? = null): String = withContext(Dispatchers.IO) {
        val token = store.deviceToken; val server = store.serverUrl
        if (token == null || server == null) return@withContext "Bağlantı yok (Kod: D-BAGLANTI-YOK)."
        val api = Api(server)
        var ok = 0
        val problems = mutableListOf<String>()
        for (p in items) {
            var tmp: java.io.File? = null
            try {
                tmp = stage(ctx, p)
                val mime = ctx.contentResolver.getType(p.uri) ?: "application/octet-stream"
                val file = tmp
                api.uploadFile(token, p.name, mime, file.length(), requestId) { file.inputStream() }
                ok++
                store.addLog("Dosya gönderildi: ${p.name}")
            } catch (e: Exception) { problems += "${p.name}: ${e.friendly("D")}" }
            finally { tmp?.delete() }
        }
        buildString {
            append("Gönderilen: $ok / ${items.size}")
            if (problems.isNotEmpty()) append("\nGönderilemeyenler:\n" + problems.joinToString("\n"))
        }
    }
}
