import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, downloadFile, type FileItem, type RequestItem, type AppsList, type DeviceEvent, type LocationInfo, type Metric } from "../lib/api";
import { BatteryBar, ErrorText, Modal, StatusBadge, StorageBar } from "../components/ui";
import { useDevices } from "../lib/devices";
import { ago, bytes, dateTime, EVENT_LABELS, PERMISSION_LABELS } from "../lib/format";

const tip = { contentStyle: { background: "#182033", border: "1px solid #232d44", borderRadius: 8, fontSize: 12 } };

export default function DeviceDetail() {
  const { id } = useParams(); const nav = useNavigate();
  const { devices, loaded, reload } = useDevices();
  const d = devices.find((x) => x.id === id);
  const [events, setEvents] = useState<DeviceEvent[]>([]); const [metrics, setMetrics] = useState<Metric[]>([]);
  const [reqs, setReqs] = useState<RequestItem[]>([]); const [reqNote, setReqNote] = useState(""); const [files, setFiles] = useState<FileItem[]>([]); const [loc, setLoc] = useState<LocationInfo | null>(null); const [apps, setApps] = useState<AppsList | null>(null); const [q, setQ] = useState("");
  const [name, setName] = useState(""); const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<"revoke" | "delete" | null>(null); const [error, setError] = useState("");

  const lastSync = d?.last_sync_at;
  useEffect(() => {
    if (!id) return;
    api<DeviceEvent[]>(`/devices/${id}/events`).then(setEvents).catch(() => {});
    api<Metric[]>(`/devices/${id}/metrics?hours=24`).then(setMetrics).catch(() => {});
    api<AppsList>(`/devices/${id}/apps`).then(setApps).catch(() => {});
    api<LocationInfo>(`/devices/${id}/location`).then(setLoc).catch(() => {});
    api<FileItem[]>(`/devices/${id}/files`).then(setFiles).catch(() => {});
    api<RequestItem[]>(`/devices/${id}/requests`).then(setReqs).catch(() => {});
  }, [id, lastSync, d?.status, d?.name]);

  if (!loaded) return <p className="text-muted">Yükleniyor…</p>;
  if (!d) return <p className="text-muted">Cihaz bulunamadı.</p>;

  const run = async (fn: () => Promise<unknown>) => { setError(""); try { await fn(); await reload(); } catch (e) { setError((e as ApiError).message); } };
  const rename = () => run(async () => { await api(`/devices/${d.id}`, { method: "PATCH", json: { name } }); setEditing(false); });
  const chart = metrics.map((m) => ({ t: new Date(m.ts).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }), pil: m.battery_level, used: m.storage_total && m.storage_free != null ? +((m.storage_total - m.storage_free) / 1e9).toFixed(1) : null }));
  const info: [string, string][] = [["Üretici / Model", `${d.manufacturer} ${d.model}`.trim() || "—"], ["Android sürümü", d.android_version || "—"], ["İstemci sürümü", d.app_version || "—"], ["Ağ", d.network_type ?? "—"], ["Son bağlantı", ago(d.last_seen_at)], ["Son senkronizasyon", d.last_sync_at ? dateTime(d.last_sync_at) : "—"], ["Eklenme", dateTime(d.created_at)]];

  return (
    <div className="space-y-6">
      <button className="text-sm text-muted hover:text-white" onClick={() => nav("/devices")}>← Cihazlar</button>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          {editing ? (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); rename(); }}>
              <input className="input" autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /><button className="btn-primary">Kaydet</button><button type="button" className="btn-ghost" onClick={() => setEditing(false)}>İptal</button>
            </form>) : (
            <h1 className="flex items-center gap-3 text-2xl font-semibold"><span className="truncate">{d.name}</span><button className="text-sm text-muted hover:text-white" onClick={() => { setName(d.name); setEditing(true); }}>✎ Adı değiştir</button></h1>)}
          <div className="mt-2"><StatusBadge device={d} /></div>
        </div>
        <div className="flex gap-2">
          {d.status === "active" && <button className="btn-danger" onClick={() => setConfirm("revoke")}>Bağlantıyı kes</button>}
          {d.status !== "active" && d.status !== "pending" && <button className="btn-danger" onClick={() => setConfirm("delete")}>Cihazı sil</button>}
        </div>
      </div>
      <ErrorText msg={error} />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <h2 className="mb-3 text-sm font-medium text-muted">Cihaz bilgileri</h2>
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">{info.map(([k, v]) => <div key={k}><dt className="text-xs text-muted">{k}</dt><dd className="text-sm">{v}</dd></div>)}</dl>
          <div className="mt-5 grid grid-cols-2 gap-6 border-t border-line pt-5"><div><div className="label">Pil</div><BatteryBar level={d.battery_level} charging={d.battery_charging} /></div><div><div className="label">Depolama (boş: {bytes(d.storage_free)})</div><StorageBar total={d.storage_total} free={d.storage_free} /></div></div>
        </div>
        <div className="card p-5">
          <h2 className="mb-3 text-sm font-medium text-muted">İzin durumları</h2>
          {Object.keys(PERMISSION_LABELS).map((k) => {
            const v = d.permissions[k];
            return <div key={k} className="flex items-center justify-between border-b border-line py-2 text-sm last:border-0"><span>{PERMISSION_LABELS[k]}</span><span className={v ? "text-ok" : "text-muted"}>{v === undefined ? "Bildirilmedi" : v ? "Verildi" : "Verilmedi"}</span></div>;
          })}
          <p className="mt-3 text-xs text-muted">İzinleri yalnızca cihaz sahibi telefondan verir veya geri alır.</p>
        </div>
      </div>

      <div className="card p-5">
        <h2 className="mb-3 text-sm font-medium text-muted">Son 24 saat: pil (%) ve kullanılan depolama (GB)</h2>
        {chart.length < 2 ? <p className="py-8 text-center text-sm text-muted">Grafik için yeterli veri yok</p> : (
          <div className="h-56"><ResponsiveContainer><AreaChart data={chart}>
            <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6366f1" stopOpacity={0.5} /><stop offset="100%" stopColor="#6366f1" stopOpacity={0} /></linearGradient></defs>
            <CartesianGrid stroke="#232d44" vertical={false} /><XAxis dataKey="t" stroke="#8a96b2" fontSize={12} /><YAxis yAxisId="l" domain={[0, 100]} stroke="#8a96b2" fontSize={12} /><YAxis yAxisId="r" orientation="right" stroke="#8a96b2" fontSize={12} />
            <Tooltip {...tip} /><Area yAxisId="l" type="monotone" dataKey="pil" name="Pil %" stroke="#818cf8" fill="url(#g)" /><Area yAxisId="r" type="monotone" dataKey="used" name="Kullanılan GB" stroke="#34d399" fill="none" />
          </AreaChart></ResponsiveContainer></div>)}
      </div>

      <div className="card p-5">
        <h2 className="mb-1 text-sm font-medium text-muted">Cihaz sahibinden iste</h2>
        <p className="mb-3 text-xs text-muted">İstek telefonda bildirim olarak görünür. Cihaz sahibi kabul edip kendisi çeker/seçer, göndermeden önce bir kez daha onaylar; reddedebilir. Kamera arka planda açılmaz.</p>
        <div className="flex flex-wrap gap-2">
          <input className="input max-w-xs" maxLength={200} placeholder="Not (isteğe bağlı)" value={reqNote} onChange={(e) => setReqNote(e.target.value)} />
          {(["photo", "file"] as const).map((k) => (
            <button key={k} className="btn-primary" disabled={d.status !== "active"} onClick={() => run(async () => {
              const r = await api<RequestItem>(`/devices/${d.id}/requests`, { method: "POST", json: { kind: k, note: reqNote } });
              setReqs((x) => [r, ...x]); setReqNote("");
            })}>{k === "photo" ? "Fotoğraf iste" : "Dosya iste"}</button>))}
        </div>
        {reqs.length > 0 && <div className="mt-3">{reqs.map((r) => (
          <div key={r.id} className="flex items-center justify-between gap-3 border-t border-line py-2 text-sm">
            <div className="min-w-0"><span>{r.kind === "photo" ? "Fotoğraf" : "Dosya"}</span>{r.note && <span className="text-muted"> · {r.note}</span>}<div className="text-xs text-muted">{dateTime(r.created_at)} · {({ pending: "Cevap bekleniyor", done: "Gönderildi", declined: "Reddedildi", cancelled: "İptal edildi", expired: "Süresi doldu" } as Record<string, string>)[r.status] ?? r.status}</div></div>
            {r.status === "pending" && <button className="btn-ghost" onClick={() => run(async () => { await api(`/devices/${d.id}/requests/${r.id}`, { method: "DELETE" }); setReqs((x) => x.map((y) => (y.id === r.id ? { ...y, status: "cancelled" } : y))); })}>İptal</button>}
          </div>))}</div>}
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-medium text-muted">Cihazdan aktarılan dosyalar ({files.length})</h2>
          <button className="btn-ghost" onClick={() => api<FileItem[]>(`/devices/${d.id}/files`).then(setFiles).catch(() => {})}>Yenile</button>
        </div>
        {files.length === 0 ? <p className="text-sm text-muted">Dosya yok. Dosyalar yalnızca cihaz sahibi telefondan elle seçip gönderince görünür; cihaz arka planda dosya tarayamaz.</p> : files.map((f) => (
          <div key={f.id} className="flex items-center justify-between gap-3 border-b border-line py-2 text-sm last:border-0">
            <div className="min-w-0"><div className="truncate">{f.name}</div><div className="text-xs text-muted">{bytes(f.size)} · {dateTime(f.created_at)}</div></div>
            <div className="flex shrink-0 gap-2">
              <button className="btn-ghost" onClick={() => run(() => downloadFile(`/devices/${d.id}/files/${f.id}`, f.name))}>İndir</button>
              <button className="btn-danger" onClick={() => run(async () => { await api(`/devices/${d.id}/files/${f.id}`, { method: "DELETE" }); setFiles((x) => x.filter((y) => y.id !== f.id)); })}>Sil</button>
            </div>
          </div>))}
      </div>

      <div className="card p-5">
        <h2 className="mb-3 text-sm font-medium text-muted">Son konum</h2>
        {!loc?.shared || loc.lat == null || loc.lon == null ? <p className="text-sm text-muted">Cihaz sahibi konum paylaşmıyor. Paylaşım yalnızca telefondaki uygulamadan açılır; yalnızca son konum tutulur, geçmiş tutulmaz.</p> : (
          <div className="space-y-1 text-sm">
            <div>{loc.lat.toFixed(5)}, {loc.lon.toFixed(5)}{loc.accuracy != null && <span className="text-muted"> · ±{Math.round(loc.accuracy)} m</span>}</div>
            <div className="text-xs text-muted">Alınma: {loc.captured_at ? `${dateTime(loc.captured_at)} (${ago(loc.captured_at)})` : "—"}</div>
            <a className="text-xs text-indigo-400 hover:underline" target="_blank" rel="noopener noreferrer" href={`https://www.openstreetmap.org/?mlat=${loc.lat}&mlon=${loc.lon}#map=16/${loc.lat}/${loc.lon}`}>Haritada aç (OpenStreetMap)</a>
          </div>)}
      </div>

      <div className="card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-muted">Yüklü uygulamalar{apps?.shared ? ` (${apps.apps.length})` : ""}</h2>
          {apps?.shared && <input className="input max-w-xs" placeholder="Ara…" value={q} onChange={(e) => setQ(e.target.value)} />}
        </div>
        {!apps?.shared ? <p className="text-sm text-muted">Cihaz sahibi uygulama listesini paylaşmıyor. Paylaşım yalnızca telefondaki uygulamadan açılır.</p> : (
          <>
            <div className="max-h-80 overflow-y-auto">
              {apps.apps.filter((a) => `${a.name} ${a.package}`.toLowerCase().includes(q.trim().toLowerCase())).map((a) => (
                <div key={a.package} className="flex items-center justify-between gap-3 border-b border-line py-2 text-sm last:border-0"><div className="min-w-0"><div className="truncate">{a.name || a.package}</div><div className="truncate text-xs text-muted">{a.package}</div></div><div className="shrink-0 text-xs text-muted">{a.version}</div></div>))}
            </div>
            <p className="mt-3 text-xs text-muted">Son güncelleme: {apps.updated_at ? dateTime(apps.updated_at) : "—"}</p>
          </>)}
      </div>

      <div className="card p-5">
        <h2 className="mb-3 text-sm font-medium text-muted">Aktivite geçmişi</h2>
        {events.length === 0 ? <p className="text-sm text-muted">Kayıt yok</p> : events.map((e) => (
          <div key={e.id} className="flex items-start justify-between gap-3 border-b border-line py-2 text-sm last:border-0"><div><div>{EVENT_LABELS[e.type] ?? e.type}</div>{e.detail && <div className="text-xs text-muted">{e.detail}</div>}</div><div className="shrink-0 text-xs text-muted">{dateTime(e.created_at)}</div></div>))}
      </div>

      {confirm && (
        <Modal title={confirm === "revoke" ? "Bağlantıyı kes" : "Cihazı sil"} onClose={() => setConfirm(null)}>
          <p className="mb-5 text-sm text-muted">{confirm === "revoke" ? "Cihazın erişimi hemen sonlanır. Tekrar bağlamak için yeni eşleştirme gerekir." : "Cihaz kaydı ve geçmişi kalıcı olarak silinir."}</p>
          <div className="flex justify-end gap-2"><button className="btn-ghost" onClick={() => setConfirm(null)}>Vazgeç</button>
            <button className="btn-danger" onClick={() => run(async () => { await api(`/devices/${d.id}${confirm === "revoke" ? "/revoke" : ""}`, { method: confirm === "revoke" ? "POST" : "DELETE" }); setConfirm(null); if (confirm === "delete") nav("/devices"); })}>Onayla</button></div>
        </Modal>)}
    </div>
  );
}
