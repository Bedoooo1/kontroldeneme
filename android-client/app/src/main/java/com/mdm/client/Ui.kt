package com.mdm.client

import android.Manifest
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun MdmApp(store: Store, onPaired: () -> Unit, onStop: () -> Unit) {
    when (AppState.screen) {
        Screen.PAIR -> PairScreen(store)
        Screen.WAITING -> WaitingScreen(store, onPaired)
        Screen.STATUS -> StatusScreen(store, onStop)
    }
}

@Composable
private fun Page(content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) { content() }
}

@Composable
private fun PairScreen(store: Store) {
    var url by rememberSaveable { mutableStateOf(store.serverUrl ?: "") }
    var name by rememberSaveable { mutableStateOf(android.os.Build.MODEL ?: "") }
    var code by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(AppState.message) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current

    Page {
        Text("MDM İstemci", style = MaterialTheme.typography.headlineMedium)
        Text("Bu uygulama telefonunuzu kendi yönetim panelinize bağlar. Gizli çalışmaz: bağlıyken bildirim çubuğunda her zaman \"Bu cihaz yönetiliyor\" görünür ve bağlantıyı istediğiniz an kaldırabilirsiniz.")
        OutlinedTextField(url, { url = it }, label = { Text("Sunucu adresi") }, singleLine = true,
            modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
        OutlinedTextField(name, { name = it }, label = { Text("Cihaz adı") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(code, { code = it.uppercase() }, label = { Text("Eşleştirme kodu (panelden)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        error?.let { Text(it, color = if (it.startsWith("Bağlantı kaldırıldı")) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error) }
        Button(
            enabled = !busy && code.isNotBlank() && url.isNotBlank() && name.isNotBlank(), modifier = Modifier.fillMaxWidth(),
            onClick = {
                scope.launch {
                    busy = true; error = null; AppState.message = null
                    try {
                        val base = UrlUtil.normalize(url)
                        val claim = withContext(Dispatchers.IO) {
                            Api(base).pair(code.trim(), name.trim(), ReportBuilder.appVersion(ctx))
                        }
                        store.serverUrl = base; store.deviceId = claim.deviceId; store.pollSecret = claim.pollSecret
                        AppState.screen = Screen.WAITING
                    } catch (e: Exception) { error = e.friendly("E") } finally { busy = false }
                }
            },
        ) { Text(if (busy) "Bağlanılıyor…" else "Eşleştir") }
        Text("Eşleştirmeden sonra paneldeki hesap sahibinin onayı gerekir; onay gelmeden hiçbir veri gönderilmez. Onaydan sonra varsayılan olarak yalnızca pil, depolama ve ağ türü paylaşılır; bunları ve diğer tüm paylaşımları uygulamadan istediğiniz an kapatabilirsiniz. Uygulama listesi, konum ve dosyalar kapalı gelir.",
            style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun WaitingScreen(store: Store, onPaired: () -> Unit) {
    var info by remember { mutableStateOf("Panelde onay bekleniyor…") }
    fun back(msg: String) { store.clearPairing(); AppState.message = msg; AppState.screen = Screen.PAIR }

    LaunchedEffect(Unit) {
        val api = Api(store.serverUrl ?: return@LaunchedEffect back("Sunucu adresi bulunamadı."))
        while (true) {
            try {
                val st = withContext(Dispatchers.IO) { api.pairStatus(store.deviceId!!, store.pollSecret!!) }
                when {
                    st.status == "active" && st.token != null -> {
                        store.deviceToken = st.token; store.tokenAt = System.currentTimeMillis(); store.pollSecret = null
                        onPaired(); AppState.screen = Screen.STATUS; return@LaunchedEffect
                    }
                    st.status == "pending" -> info = "Panelde onay bekleniyor…"
                    st.status == "rejected" -> return@LaunchedEffect back("Eşleştirme panelde reddedildi.")
                    else -> return@LaunchedEffect back("Eşleştirme süresi doldu veya iptal edildi. Yeni kod isteyin.")
                }
            } catch (e: ApiException) {
                if (e.code == 404) return@LaunchedEffect back("Eşleştirme bulunamadı. Yeniden deneyin.")
                info = e.friendly("E")
            } catch (e: IOException) { info = "Sunucuya ulaşılamıyor, tekrar denenecek…"
            } catch (e: kotlinx.coroutines.CancellationException) { throw e
            } catch (e: Exception) { info = e.friendly("E") }
            delay(3000)
        }
    }

    Page {
        Text("Onay bekleniyor", style = MaterialTheme.typography.headlineMedium)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            CircularProgressIndicator(Modifier.padding(4.dp)); Text(info)
        }
        Text("Yönetim panelindeki \"Cihazlar\" sayfasında bu cihazı onaylayın. Süre 10 dakikadır.")
        OutlinedButton(onClick = { back("Eşleştirme iptal edildi.") }) { Text("Vazgeç") }
    }
}

@Composable
private fun StatusScreen(store: Store, onStop: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var battery by remember { mutableStateOf(store.shareBattery) }
    var storage by remember { mutableStateOf(store.shareStorage) }
    var network by remember { mutableStateOf(store.shareNetwork) }
    var apps by remember { mutableStateOf(store.shareApps) }
    var appsConfirm by remember { mutableStateOf(false) }
    var loc by remember { mutableStateOf(store.shareLocation && LocationReader.granted(ctx)) }
    var locConfirm by remember { mutableStateOf(false) }
    var picked by remember { mutableStateOf<List<Picked>>(emptyList()) }
    var pickedReq by rememberSaveable { mutableStateOf<String?>(null) }
    var shotUri by rememberSaveable { mutableStateOf<String?>(null) }   // ekran dönse/süreç ölse de fotoğraf akışı kaybolmaz
    var shotReq by rememberSaveable { mutableStateOf<String?>(null) }
    var reqFileFor by rememberSaveable { mutableStateOf<String?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val uri = shotUri?.let { Uri.parse(it) }
        val req = shotReq
        shotUri = null
        if (ok && uri != null) scope.launch { picked = listOf(withContext(Dispatchers.IO) { FileSender.describe(ctx, uri) }); pickedReq = req }
    }
    val reqPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val req = reqFileFor
        if (uri != null) scope.launch { picked = listOf(withContext(Dispatchers.IO) { FileSender.describe(ctx, uri) }); pickedReq = req }
    }
    var sending by remember { mutableStateOf(false) }
    var sendMsg by rememberSaveable { mutableStateOf<String?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) scope.launch {
            pickedReq = null
            if (uris.size > FileSender.MAX_FILES) sendMsg = "En fazla ${FileSender.MAX_FILES} dosya seçilebilir; ilk ${FileSender.MAX_FILES} tanesi alındı."
            picked = withContext(Dispatchers.IO) { uris.take(FileSender.MAX_FILES).map { FileSender.describe(ctx, it) } }
        }
    }
    val locLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { res ->
        if (res.values.any { it }) {
            loc = true; store.shareLocation = true
            MainActivity.startSync(ctx)
            scope.launch { Syncer.run(ctx, store) }
        } else { loc = false; store.shareLocation = false }
    }
    var confirm by remember { mutableStateOf(false) }
    var syncing by remember { mutableStateOf(false) }
    var notifOk by remember { mutableStateOf(ReportBuilder.notificationsGranted(ctx)) }
    val notifLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { notifOk = ReportBuilder.notificationsGranted(ctx) }
    LaunchedEffect(Unit) { if (!notifOk) MainActivity.notificationPermission?.let { notifLauncher.launch(it) } }
    val fmt = remember { SimpleDateFormat("dd.MM.yyyy HH:mm:ss", Locale("tr", "TR")) }

    Page {
        Text("Bu cihaz yönetiliyor", style = MaterialTheme.typography.headlineMedium)
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Sunucu: ${store.serverUrl}")
                Text("Son eşitleme: " + if (AppState.lastSync > 0) fmt.format(Date(AppState.lastSync)) else "henüz yok")
                val err = AppState.syncError
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.size(10.dp).clip(CircleShape).background(if (err == null) Color(0xFF4ADE80) else Color(0xFFF87171)))
                    if (err == null) Text("Bağlı") else Text("Bağlantı sorunu: $err", color = MaterialTheme.colorScheme.error)
                }
            }
        }
        if (AppState.paused) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Bakım modu açık", style = MaterialTheme.typography.titleMedium)
                    Text("Panel bu cihazdan ek veri paylaşımını geçici olarak durdurdu. Uygulama görünür ve bağlı kalmaya devam ediyor.")
                }
            }
        }
        if (AppState.lockRequested) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Uzaktan kilit isteği", style = MaterialTheme.typography.titleMedium)
                    Text("Panelden ekran kilidi istendi. Bu özellik henüz bu sürümde etkin değil; isterseniz ekranı kendiniz kilitleyebilirsiniz.")
                }
            }
        }
        if (!notifOk) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Bildirim izni kapalı: \"yönetiliyor\" bildirimi görünmeyebilir. Şeffaflık için izin vermeniz önerilir.")
                    MainActivity.notificationPermission?.let { p -> Button(onClick = { notifLauncher.launch(p) }) { Text("Bildirim iznini ver") } }
                }
            }
        }
        Button(enabled = !syncing, modifier = Modifier.fillMaxWidth(), onClick = {
            scope.launch { syncing = true; Syncer.run(ctx, store); syncing = false }
        }) { Text(if (syncing) "Eşitleniyor…" else "Şimdi eşitle") }

        AppState.requests.forEach { req ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Yönetim paneli ${if (req.kind == "photo") "bir fotoğraf" else "bir dosya"} istiyor", style = MaterialTheme.typography.titleSmall)
                    if (req.note.isNotBlank()) Text(req.note, style = MaterialTheme.typography.bodyMedium)
                    Text("Kabul ederseniz ${if (req.kind == "photo") "kamerayla kendiniz çekersiniz" else "dosyayı kendiniz seçersiniz"}; göndermeden önce son bir onay sorulur.",
                        style = MaterialTheme.typography.bodySmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            if (req.kind == "photo") {
                                try {
                                    val dir = File(ctx.cacheDir, "shots").apply { mkdirs(); listFiles()?.forEach { it.delete() } }
                                    val f = File(dir, "foto_${System.currentTimeMillis()}.jpg")
                                    val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", f)
                                    shotUri = uri.toString(); shotReq = req.id; camera.launch(uri)
                                } catch (e: Exception) { sendMsg = "Kamera açılamadı (Kod: I-KAMERA:${e.javaClass.simpleName})" }
                            } else { reqFileFor = req.id; reqPicker.launch(arrayOf("*/*")) }
                        }) { Text(if (req.kind == "photo") "Fotoğraf çek" else "Dosya seç") }
                        OutlinedButton(onClick = {
                            scope.launch {
                                try { withContext(Dispatchers.IO) { Api(store.serverUrl!!).declineRequest(store.deviceToken!!, req.id) }; store.addLog("İstek reddedildi") }
                                catch (e: Exception) { sendMsg = "Reddedilemedi: ${e.friendly("I")}" }
                                Syncer.run(ctx, store)
                            }
                        }) { Text("Reddet") }
                    }
                }
            }
        }

        Text("Veri paylaşım tercihleri", style = MaterialTheme.typography.titleMedium)
        PrefRow("Pil bilgisi", battery) { battery = it; store.shareBattery = it; store.addLog("Pil bilgisi paylaşımı ${if (it) "açıldı" else "kapatıldı"}") }
        PrefRow("Depolama bilgisi", storage) { storage = it; store.shareStorage = it; store.addLog("Depolama bilgisi paylaşımı ${if (it) "açıldı" else "kapatıldı"}") }
        PrefRow("Ağ türü (Wi-Fi/mobil)", network) { network = it; store.shareNetwork = it; store.addLog("Ağ türü paylaşımı ${if (it) "açıldı" else "kapatıldı"}") }
        PrefRow("Konum (yalnızca son konum)", loc) {
            if (it) locConfirm = true
            else {
                loc = false; store.shareLocation = false
                MainActivity.startSync(ctx)
                scope.launch { Syncer.run(ctx, store) }
            }
        }
        PrefRow("Yüklü uygulama listesi", apps) {
            if (it) appsConfirm = true
            else { apps = false; store.shareApps = false; scope.launch { Syncer.run(ctx, store) } }
        }
        Text("Gizlilik: Sunucuya yalnızca model, üretici, Android sürümü, uygulama sürümü ve yukarıda açık bıraktığınız bilgiler gönderilir. Uygulama listesi varsayılan olarak kapalıdır; yalnızca siz açarsanız gönderilir ve kapatınca sunucudan silinir. Konum da varsayılan olarak kapalıdır; açarsanız yalnızca son konum tutulur (geçmiş yok) ve kapatınca silinir. Dosyalar yalnızca sizin elle seçip onaylayarak göndereceğiniz kadarıyla paylaşılır. Panel fotoğraf ya da dosya isteyebilir; bu yalnızca bildirim olarak görünür, siz kabul edip kendiniz çekmeden/seçmeden hiçbir şey gönderilmez. Kamera arka planda çalışmaz, ekran paylaşımı yoktur.",
            style = MaterialTheme.typography.bodySmall)

        if (AppState.activity.isNotEmpty()) {
            Text("Son etkinlikler (bu cihazda tutulur)", style = MaterialTheme.typography.titleMedium)
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    AppState.activity.forEach { (ts, text) ->
                        Text("${SimpleDateFormat("dd.MM HH:mm", Locale("tr", "TR")).format(Date(ts))}  $text", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }

        Text("Dosya gönder", style = MaterialTheme.typography.titleMedium)
        Text("Yalnızca sizin seçtiğiniz dosyalar ve fotoğraflar, göndermeden önce listelenip onayınız alınarak gönderilir. Uygulama depolamayı tarayamaz.",
            style = MaterialTheme.typography.bodySmall)
        OutlinedButton(enabled = !sending, modifier = Modifier.fillMaxWidth(), onClick = { picker.launch(arrayOf("*/*")) }) {
            Text(if (sending) "Gönderiliyor…" else "Dosya veya fotoğraf seç")
        }
        sendMsg?.let { Text(it, style = MaterialTheme.typography.bodySmall) }

        OutlinedButton(onClick = { confirm = true }, modifier = Modifier.fillMaxWidth()) { Text("Bağlantıyı kaldır") }
    }

    if (picked.isNotEmpty()) AlertDialog(
        onDismissRequest = { picked = emptyList(); pickedReq = null; Cleanup.purgeShots(ctx) },
        title = { Text("${picked.size} dosya gönderilsin mi?") },
        text = {
            Text(picked.take(8).joinToString("\n") { "• ${it.name} (${FileSender.readable(it.size)})" } +
                (if (picked.size > 8) "\n… ve ${picked.size - 8} dosya daha" else "") +
                "\n\nBu dosyalar yönetim panelinde hesabınıza görünür ve oradan indirilebilir.")
        },
        confirmButton = {
            TextButton(onClick = {
                val items = picked; val rid = pickedReq; picked = emptyList(); pickedReq = null
                scope.launch {
                    sending = true; sendMsg = null
                    sendMsg = FileSender.send(ctx, store, items, rid); sending = false
                    Cleanup.purgeShots(ctx)
                    if (rid != null) Syncer.run(ctx, store)
                }
            }) { Text("Gönder") }
        },
        dismissButton = { TextButton(onClick = { picked = emptyList(); pickedReq = null; Cleanup.purgeShots(ctx) }) { Text("Vazgeç") } },
    )

    if (locConfirm) AlertDialog(
        onDismissRequest = { locConfirm = false },
        title = { Text("Konumu paylaş") },
        text = { Text("Yaklaşık 5 dakikada bir bu cihazın konumu alınır ve yönetim panelinde hesabınıza yalnızca SON konum olarak görünür; geçmiş tutulmaz. Konum kullanılırken \"Bu cihaz yönetiliyor\" bildirimi görünür. İstediğiniz an kapatabilirsiniz; kapatınca sunucudaki konum silinir. Devam ederseniz Android konum izni isteyecek.") },
        confirmButton = {
            TextButton(onClick = {
                locConfirm = false
                locLauncher.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
            }) { Text("Devam") }
        },
        dismissButton = { TextButton(onClick = { locConfirm = false }) { Text("Vazgeç") } },
    )

    if (appsConfirm) AlertDialog(
        onDismissRequest = { appsConfirm = false },
        title = { Text("Uygulama listesini paylaş") },
        text = { Text("Bu cihazda başlatılabilen uygulamaların adı, paket adı ve sürümü yönetim panelinde hesabınıza görünür. İstediğiniz an kapatabilirsiniz; kapatınca sunucudaki liste silinir.") },
        confirmButton = {
            TextButton(onClick = {
                appsConfirm = false; apps = true; store.shareApps = true
                scope.launch { Syncer.run(ctx, store) }
            }) { Text("Paylaş") }
        },
        dismissButton = { TextButton(onClick = { appsConfirm = false }) { Text("Vazgeç") } },
    )

    if (confirm) AlertDialog(
        onDismissRequest = { confirm = false },
        title = { Text("Bağlantıyı kaldır") },
        text = { Text("Bu cihaz panelden çıkarılır ve veri göndermeyi durdurur. Yeniden bağlamak için yeni bir eşleştirme kodu gerekir.") },
        confirmButton = {
            TextButton(onClick = {
                confirm = false
                scope.launch {
                    val token = store.deviceToken; val server = store.serverUrl
                    var unpaired = false
                    if (token != null && server != null) {
                        // Sunucuya ulaşılamasa bile yerel bağlantı her koşulda silinir.
                        try { withContext(Dispatchers.IO) { Api(server).unpair(token) }; unpaired = true } catch (_: Exception) {}
                    }
                    onStop(); store.clearAll(); Cleanup.purge(ctx); AppState.lastSync = 0
                    AppState.message = if (unpaired) "Bağlantı kaldırıldı."
                        else "Bağlantı bu telefondan kaldırıldı ancak sunucuya ulaşılamadı. Panelden de cihazı kaldırın (Kod: E-UNPAIR-AG)."
                    AppState.screen = Screen.PAIR
                }
            }) { Text("Kaldır") }
        },
        dismissButton = { TextButton(onClick = { confirm = false }) { Text("Vazgeç") } },
    )
}

@Composable
private fun PrefRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label); Switch(checked, onChange)
    }
}
