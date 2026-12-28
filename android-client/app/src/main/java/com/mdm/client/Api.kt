package com.mdm.client

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source
import java.io.InputStream
import java.net.URLEncoder
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : Exception(message)

/** Uygulamanın kendi ürettiği, kodu belli hatalar (bkz. HATA_KODLARI.md). */
class AppError(val errCode: String, message: String) : Exception(message)

data class ReqItem(val id: String, val kind: String, val note: String)
data class PairClaim(val deviceId: String, val pollSecret: String)
data class PairStatus(val status: String, val token: String?)
data class Commands(val paused: Boolean, val lockRequested: Boolean)
data class UploadSession(val uploadId: String, val receivedBytes: Long, val chunkMaxBytes: Int)
data class UploadStatus(val receivedBytes: Long, val totalSize: Long?)

object UrlUtil {
    private val privateHost = Regex("""^(localhost|127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|.+\.local)$""")

    /** https zorunlu; http yalnızca yerel/özel ağ adresleri için kabul edilir. */
    fun normalize(input: String): String {
        var s = input.trim().trimEnd('/')
        require(s.isNotEmpty()) { "Sunucu adresi girin." }
        if (!s.contains("://")) s = "https://$s"
        val uri = try { URI(s) } catch (e: Exception) { throw IllegalArgumentException("Sunucu adresi geçersiz.") }
        val host = uri.host ?: throw IllegalArgumentException("Sunucu adresi geçersiz.")
        require(uri.scheme == "https" || uri.scheme == "http") { "Adres http(s):// ile başlamalı." }
        require(uri.scheme == "https" || privateHost.matches(host)) {
            "Güvenlik için internet üzerindeki sunucular HTTPS olmalı (http yalnızca yerel ağda kabul edilir)."
        }
        return s
    }
}

class Api(private val base: String) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    private val json = "application/json".toMediaType()

    private fun call(method: String, path: String, body: JSONObject? = null,
                     headers: Map<String, String> = emptyMap()): JSONObject? {
        val rb = Request.Builder().url("$base/api$path")
        headers.forEach { (k, v) -> rb.header(k, v) }
        when (method) {
            "POST", "PUT" -> rb.method(method, (body?.toString() ?: "{}").toRequestBody(json))
            "DELETE" -> rb.delete()
            else -> rb.get()
        }
        return client.newCall(rb.build()).execute().use { r ->
            val text = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw ApiException(r.code, detail(text) ?: "Sunucu hatası (${r.code})")
            if (text.isBlank()) null else JSONObject(text)
        }
    }

    private fun detail(text: String): String? = try {
        val d = JSONObject(text).opt("detail")
        if (d is String) d else null
    } catch (e: Exception) { null }

    fun pair(code: String, deviceName: String, appVersion: String): PairClaim {
        val b = JSONObject()
            .put("code", code).put("device_name", deviceName)
            .put("model", android.os.Build.MODEL ?: "").put("manufacturer", android.os.Build.MANUFACTURER ?: "")
            .put("android_version", android.os.Build.VERSION.RELEASE ?: "").put("app_version", appVersion)
        val r = call("POST", "/agent/pair", b)!!
        return PairClaim(r.getString("device_id"), r.getString("poll_secret"))
    }

    fun pairStatus(deviceId: String, pollSecret: String): PairStatus {
        val r = call("GET", "/agent/pair/status?device_id=$deviceId", headers = mapOf("X-Poll-Secret" to pollSecret))!!
        return PairStatus(r.getString("status"), if (r.isNull("device_token")) null else r.getString("device_token"))
    }

    fun report(token: String, payload: JSONObject) {
        call("POST", "/agent/report", payload, mapOf("Authorization" to "Bearer $token"))
    }

    fun putApps(token: String, apps: org.json.JSONArray) {
        call("PUT", "/agent/apps", JSONObject().put("apps", apps), mapOf("Authorization" to "Bearer $token"))
    }

    fun deleteApps(token: String) {
        call("DELETE", "/agent/apps", headers = mapOf("Authorization" to "Bearer $token"))
    }

    fun putLocation(token: String, lat: Double, lon: Double, accuracy: Float?, capturedAtMs: Long) {
        val b = JSONObject().put("lat", lat).put("lon", lon).put("captured_at_ms", capturedAtMs)
        if (accuracy != null) b.put("accuracy", accuracy.toDouble())
        call("PUT", "/agent/location", b, mapOf("Authorization" to "Bearer $token"))
    }

    fun deleteLocation(token: String) {
        call("DELETE", "/agent/location", headers = mapOf("Authorization" to "Bearer $token"))
    }

    /** Kullanıcının seçtiği TEK dosyayı akış olarak gönderir (belleğe tamamen yüklenmez). */
    fun uploadFile(token: String, name: String, mime: String, length: Long, requestId: String? = null, open: () -> InputStream) {
        val body = object : RequestBody() {
            override fun contentType() = mime.toMediaTypeOrNull() ?: "application/octet-stream".toMediaType()
            override fun contentLength() = length
            override fun writeTo(sink: BufferedSink) { open().use { sink.writeAll(it.source()) } }
        }
        val req = Request.Builder().url("$base/api/agent/files").put(body)
            .header("Authorization", "Bearer $token")
            .header("X-File-Name", URLEncoder.encode(name, "UTF-8").replace("+", "%20"))
            .apply { if (requestId != null) header("X-Request-Id", requestId) }.build()
        client.newBuilder().writeTimeout(120, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS).build()
            .newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, detail(r.body?.string().orEmpty()) ?: "Sunucu hatası (${r.code})")
            }
    }

    /** Parçalı/devam edilebilir yükleme oturumu açar. */
    fun createUpload(token: String, name: String, mime: String, totalSize: Long, sha256: String?, requestId: String? = null): UploadSession {
        val b = JSONObject().put("name", name).put("mime", mime).put("total_size", totalSize)
        if (sha256 != null) b.put("sha256", sha256)
        if (requestId != null) b.put("request_id", requestId)
        val r = call("POST", "/agent/uploads", b, mapOf("Authorization" to "Bearer $token"))!!
        return UploadSession(r.getString("upload_id"), r.getLong("received_bytes"), r.getInt("chunk_max_bytes"))
    }

    fun uploadStatus(token: String, uploadId: String): UploadStatus {
        val r = call("GET", "/agent/uploads/$uploadId", headers = mapOf("Authorization" to "Bearer $token"))!!
        return UploadStatus(r.getLong("received_bytes"), if (r.isNull("total_size")) null else r.getLong("total_size"))
    }

    /** Tek bir parçayı belirtilen ofsete yazar. Ofset uyuşmazsa ApiException(409) fırlatır; çağıran uploadStatus ile gerçek ofseti öğrenip yeniden dener. */
    fun uploadChunk(token: String, uploadId: String, offset: Long, bytes: ByteArray, length: Int) {
        val body = object : RequestBody() {
            override fun contentType() = "application/octet-stream".toMediaType()
            override fun contentLength() = length.toLong()
            override fun writeTo(sink: BufferedSink) { sink.write(bytes, 0, length) }
        }
        val req = Request.Builder().url("$base/api/agent/uploads/$uploadId").put(body)
            .header("Authorization", "Bearer $token").header("X-Offset", offset.toString()).build()
        client.newBuilder().writeTimeout(60, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()
            .newCall(req).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, detail(r.body?.string().orEmpty()) ?: "Sunucu hatası (${r.code})")
            }
    }

    fun completeUpload(token: String, uploadId: String) {
        call("POST", "/agent/uploads/$uploadId/complete", headers = mapOf("Authorization" to "Bearer $token"))
    }

    fun cancelUpload(token: String, uploadId: String) {
        call("DELETE", "/agent/uploads/$uploadId", headers = mapOf("Authorization" to "Bearer $token"))
    }

    fun requests(token: String): List<ReqItem> {
        val arr = call("GET", "/agent/requests", headers = mapOf("Authorization" to "Bearer $token"))?.optJSONArray("items")
        return (0 until (arr?.length() ?: 0)).map { val o = arr!!.getJSONObject(it); ReqItem(o.getString("id"), o.getString("kind"), o.optString("note")) }
    }

    fun declineRequest(token: String, id: String) {
        call("POST", "/agent/requests/$id/decline", headers = mapOf("Authorization" to "Bearer $token"))
    }

    /** Yeni cihaz tokenını alır; eski token sunucuda kısa süre daha geçerli kalır. */
    fun rotateToken(token: String): String =
        call("POST", "/agent/rotate-token", headers = mapOf("Authorization" to "Bearer $token"))!!.getString("device_token")

    fun unpair(token: String) {
        call("POST", "/agent/unpair", headers = mapOf("Authorization" to "Bearer $token"))
    }

    /** Panelden gelen bakım modu / uzaktan kilit bayraklarını okur. */
    fun commands(token: String): Commands {
        val r = call("GET", "/agent/commands", headers = mapOf("Authorization" to "Bearer $token"))!!
        return Commands(r.getBoolean("paused"), r.getBoolean("lock_requested"))
    }

    /** Kilit isteğini yerine getirdikten sonra sunucudaki bayrağı temizler. */
    fun ackLock(token: String) {
        call("POST", "/agent/commands/lock-ack", headers = mapOf("Authorization" to "Bearer $token"))
    }
}

/**
 * Kullanıcıya gösterilen hata metni + "Kod". Alan harfleri: E eşleştirme, S eşitleme, U uygulama listesi,
 * L konum, D dosya. HTTP hatalarında kod "<alan>-<HTTP durumu>", ağ hatasında "<alan>-AG".
 */
fun Exception.friendly(area: String = "S"): String {
    val (text, code) = when (this) {
        is AppError -> (message ?: "Hata") to errCode
        is ApiException -> (message ?: "Sunucu hatası") to "$area-$code"
        is IllegalArgumentException -> (message ?: "Geçersiz değer") to "$area-GECERSIZ"
        is IOException -> "Sunucuya ulaşılamadı. Adresi ve ağ bağlantısını kontrol edin." to "$area-AG"
        else -> "Beklenmeyen hata" to "$area-HATA:${javaClass.simpleName}"
    }
    return "$text (Kod: $code)"
}
