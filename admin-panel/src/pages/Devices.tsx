import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, type Device } from "../lib/api";
import { BatteryBar, ErrorText, Modal, StatusBadge, StorageBar } from "../components/ui";
import { useDevices } from "../lib/devices";
import { ago, PERMISSION_LABELS } from "../lib/format";

function PairModal({ onClose }: { onClose: () => void }) {
  const [data, setData] = useState<{ code: string; expires_at: string } | null>(null);
  const [error, setError] = useState(""); const [left, setLeft] = useState(0);
  useEffect(() => { api<{ code: string; expires_at: string }>("/devices/pairing-codes", { method: "POST" }).then(setData).catch((e: ApiError) => setError(e.message)); }, []);
  useEffect(() => {
    if (!data) return;
    const t = () => setLeft(Math.max(0, Math.round((new Date(data.expires_at).getTime() - Date.now()) / 1000)));
    t(); const i = setInterval(t, 1000); return () => clearInterval(i);
  }, [data]);
  return (
    <Modal title="Yeni cihaz ekle" onClose={onClose}>
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm text-muted">
        <li>Android telefonunuza MDM istemci uygulamasını kurun.</li>
        <li>Uygulamada “Hesaba bağlan”ı seçip aşağıdaki kodu girin.</li>
        <li>Cihaz görününce bu sayfadan eşleştirmeyi <b>onaylayın</b>.</li>
      </ol>
      <ErrorText msg={error} />
      {data && (<div className="rounded-xl border border-dashed border-brand/60 bg-brand/5 p-5 text-center">
        <div className="font-mono text-3xl font-bold tracking-[0.25em]">{data.code}</div>
        <div className="mt-2 text-xs text-muted">{left > 0 ? `Tek kullanımlık · ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} içinde geçerli` : "Kodun süresi doldu"}</div>
      </div>)}
      <button className="btn-ghost mt-4 w-full" onClick={onClose}>Kapat</button>
    </Modal>
  );
}

function PendingCard({ d, onDone }: { d: Device; onDone: () => void }) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const act = async (a: "approve" | "reject") => {
    setBusy(true); setError("");
    try { await api(`/devices/${d.id}/${a}`, { method: "POST" }); onDone(); } catch (e) { setError((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <div className="card border-warn/40 bg-warn/5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><div className="font-medium">{d.name}</div><div className="text-sm text-muted">{d.manufacturer} {d.model} · Android {d.android_version || "?"} · bu cihaz hesabınıza bağlanmak istiyor</div></div>
        <div className="flex gap-2"><button className="btn-primary" disabled={busy} onClick={() => act("approve")}>Onayla</button><button className="btn-danger" disabled={busy} onClick={() => act("reject")}>Reddet</button></div>
      </div>
      <div className="mt-2"><ErrorText msg={error} /></div>
    </div>
  );
}

export default function Devices() {
  const { devices, loaded, reload } = useDevices();
  const [pair, setPair] = useState(false);
  const pending = devices.filter((d) => d.status === "pending");
  const rest = devices.filter((d) => d.status !== "pending");
  const [q, setQ] = useState(""); const [filter, setFilter] = useState<"all" | "online" | "offline" | "low">("all");
  const [sort, setSort] = useState<"name" | "seen" | "battery">("name");
  const shown = rest
    .filter((d) => `${d.name} ${d.manufacturer} ${d.model}`.toLowerCase().includes(q.trim().toLowerCase()))
    .filter((d) => filter === "all" || (filter === "online" && d.online) || (filter === "offline" && !d.online)
      || (filter === "low" && d.battery_level != null && d.battery_level < 20))
    .sort((a, b) => sort === "name" ? a.name.localeCompare(b.name, "tr")
      : sort === "seen" ? (new Date(b.last_seen_at ?? 0).getTime() - new Date(a.last_seen_at ?? 0).getTime())
      : (a.battery_level ?? 101) - (b.battery_level ?? 101));
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-semibold">Cihazlar</h1><p className="text-sm text-muted">{devices.filter((d) => d.status === "active").length} bağlı cihaz</p></div>
        <button className="btn-primary" onClick={() => setPair(true)}>+ Yeni cihaz ekle</button>
      </div>
      {pending.map((d) => <PendingCard key={d.id} d={d} onDone={reload} />)}
      {rest.length > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <input className="input max-w-xs" placeholder="Cihaz ara…" value={q} onChange={(e) => setQ(e.target.value)} />
          {([["all", "Tümü"], ["online", "Çevrimiçi"], ["offline", "Çevrimdışı"], ["low", "Düşük pil"]] as const).map(([k, label]) => (
            <button key={k} onClick={() => setFilter(k)} className={`rounded-full px-3 py-1 text-xs transition ${filter === k ? "bg-brand text-white" : "bg-panel2 text-muted hover:text-text"}`}>{label}</button>))}
          <select className="input ml-auto w-auto" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>
            <option value="name">Ada göre</option><option value="seen">Son bağlantı</option><option value="battery">Pile göre</option>
          </select>
        </div>)}
      {!loaded ? <p className="text-muted">Yükleniyor…</p> : rest.length === 0 ? (
        <div className="card p-10 text-center text-muted">Henüz bağlı cihaz yok. “Yeni cihaz ekle” ile başlayın.</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {shown.length === 0 && <div className="card p-6 text-center text-sm text-muted md:col-span-2">Bu filtreyle eşleşen cihaz yok.</div>}
          {shown.map((d) => (
            <Link key={d.id} to={`/devices/${d.id}`} className="card p-5 transition hover:-translate-y-0.5 hover:border-brand/60">
              <div className="flex items-start justify-between gap-2"><div className="min-w-0"><div className="truncate text-lg font-medium">{d.name}</div><div className="text-xs text-muted">{d.manufacturer} {d.model} · Android {d.android_version || "?"}</div></div><StatusBadge device={d} /></div>
              <div className="mt-4 grid grid-cols-2 gap-4 text-sm">
                <div><div className="label">Pil</div><BatteryBar level={d.battery_level} charging={d.battery_charging} /></div>
                <div><div className="label">Depolama</div><StorageBar total={d.storage_total} free={d.storage_free} /></div>
                <div><div className="label">Ağ</div>{d.network_type ?? "—"}</div>
                <div><div className="label">Son bağlantı</div>{ago(d.last_seen_at)}</div>
              </div>
              {d.status === "active" && (
                <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
                  {Object.entries(d.permissions).filter(([k, v]) => v && ["location", "app_list"].includes(k)).map(([k]) => (
                    <span key={k} className="rounded-full bg-brand/15 px-2 py-0.5 text-brand2">{PERMISSION_LABELS[k] ?? k} paylaşılıyor</span>))}
                </div>)}
            </Link>))}
        </div>)}
      {pair && <PairModal onClose={() => setPair(false)} />}
    </div>
  );
}
