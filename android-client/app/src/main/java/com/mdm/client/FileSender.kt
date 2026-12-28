package com.mdm.client

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.security.MessageDigest

data class Picked(val uri: Uri, val name: String, val size: Long)

/** Yalnızca kullanıcının sistem seçicisinden KENDİSİNİN seçtiği dosyaları gönderir; tarama yapmaz, depolama izni istemez. */
object FileSender {
    /** Sunucudaki mutlak tavan (bkz. backend max_file_bytes). */
    const val MAX_BYTES = 2L * 1024 * 1024 * 1024
    const val MAX_FILES = 20

    /** Bu boyutun altı tek seferde (eski /agent/files), üstü parçalı/devam edilebilir yükleme (/agent/uploads) kullanır. */
    private const val CHUNKED_THRESHOLD = 24L * 1024 * 1024
    private const val CHUNK_BYTES = 8 * 1024 * 1024
    private const val MAX_RESYNC_RETRY = 3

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

    data class Staged(val file: java.io.File, val sha256: String)

    /** İçeriği önce geçici dosyaya kopyalar: boyutu bilmeyen sağlayıcılarda da çalışır, gönderilen uzunluk kesin olur
     * ve aynı geçişte sha256 hesaplanır (bütünlük doğrulaması için). */
    private fun stage(ctx: Context, p: Picked): Staged {
        val tmp = java.io.File.createTempFile("upload", ".tmp", ctx.cacheDir)
        try {
            val input = ctx.contentResolver.openInputStream(p.uri) ?: throw AppError("D-ACMA", "Dosya açılamadı")
            val digest = MessageDigest.getInstance("SHA-256")
            var n = 0L
            input.use { ins ->
                tmp.outputStream().use { out ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val r = ins.read(buf)
                        if (r < 0) break
                        n += r
                        if (n > MAX_BYTES) throw AppError("D-BOYUT", "${MAX_BYTES / (1024 * 1024)} MB sınırını aşıyor")
                        out.write(buf, 0, r)
                        digest.update(buf, 0, r)
                    }
                }
            }
            if (n == 0L) throw AppError("D-BOS", "Dosya boş")
            return Staged(tmp, digest.digest().joinToString("") { "%02x".format(it) })
        } catch (e: Exception) { tmp.delete(); throw e }
    }

    /** Büyük dosyayı parça parça, kaldığı yerden devam edebilecek şekilde gönderir (bağlantı kopması, uygulama
     * kapanması fark etmez: GET ile gerçek received_bytes öğrenilip oradan sürdürülür). */
    private fun sendChunked(api: Api, token: String, name: String, mime: String, file: java.io.File, sha256: String, requestId: String?) {
        val session = api.createUpload(token, name, mime, file.length(), sha256, requestId)
        var offset = session.receivedBytes
        val chunkSize = minOf(session.chunkMaxBytes, CHUNK_BYTES)
        var resyncLeft = MAX_RESYNC_RETRY
        file.inputStream().use { ins ->
            if (offset > 0) ins.skip(offset)
            val buf = ByteArray(chunkSize)
            while (offset < file.length()) {
                val n = ins.read(buf)
                if (n <= 0) break
                try {
                    api.uploadChunk(token, session.uploadId, offset, buf, n)
                    offset += n
                } catch (e: ApiException) {
                    if (e.code == 409 && resyncLeft > 0) {
                        resyncLeft--
                        val real = api.uploadStatus(token, session.uploadId).receivedBytes
                        ins.close()
                        return sendChunkedResume(api, token, session.uploadId, file, real)
                    }
                    throw e
                }
            }
        }
        api.completeUpload(token, session.uploadId)
    }

    /** 409 ofset uyuşmazlığından sonra sunucunun bildirdiği gerçek noktadan akışı yeniden açıp sürdürür. */
    private fun sendChunkedResume(api: Api, token: String, uploadId: String, file: java.io.File, startAt: Long) {
        var offset = startAt
        file.inputStream().use { ins ->
            if (offset > 0) ins.skip(offset)
            val buf = ByteArray(CHUNK_BYTES)
            while (offset < file.length()) {
                val n = ins.read(buf)
                if (n <= 0) break
                api.uploadChunk(token, uploadId, offset, buf, n)
                offset += n
            }
        }
        api.completeUpload(token, uploadId)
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
                val staged = stage(ctx, p)
                tmp = staged.file
                val mime = ctx.contentResolver.getType(p.uri) ?: "application/octet-stream"
                if (tmp.length() > CHUNKED_THRESHOLD) {
                    sendChunked(api, token, p.name, mime, tmp, staged.sha256, requestId)
                } else {
                    api.uploadFile(token, p.name, mime, tmp.length(), requestId) { tmp!!.inputStream() }
                }
                ok++
                store.addLog("Dosya gönderildi: ${p.name} (${readable(tmp.length())})")
            } catch (e: Exception) { problems += "${p.name}: ${e.friendly("D")}" }
            finally { tmp?.delete() }
        }
        buildString {
            append("Gönderilen: $ok / ${items.size}")
            if (problems.isNotEmpty()) append("\nGönderilemeyenler:\n" + problems.joinToString("\n"))
        }
    }
}
