import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, type Device } from "../lib/api";
import { BatteryBar, ErrorText, Modal, StatusBadge, StorageBar } from "../components/ui";
import { useDevices } from "../lib/devices";
import { ago } from "../lib/format";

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
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-semibold">Cihazlar</h1><p className="text-sm text-muted">{devices.filter((d) => d.status === "active").length} bağlı cihaz</p></div>
        <button className="btn-primary" onClick={() => setPair(true)}>+ Yeni cihaz ekle</button>
      </div>
      {pending.map((d) => <PendingCard key={d.id} d={d} onDone={reload} />)}
      {!loaded ? <p className="text-muted">Yükleniyor…</p> : rest.length === 0 ? (
        <div className="card p-10 text-center text-muted">Henüz bağlı cihaz yok. “Yeni cihaz ekle” ile başlayın.</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {rest.map((d) => (
            <Link key={d.id} to={`/devices/${d.id}`} className="card p-5 transition hover:-translate-y-0.5 hover:border-brand/60">
              <div className="flex items-start justify-between gap-2"><div className="min-w-0"><div className="truncate text-lg font-medium">{d.name}</div><div className="text-xs text-muted">{d.manufacturer} {d.model} · Android {d.android_version || "?"}</div></div><StatusBadge device={d} /></div>
              <div className="mt-4 grid grid-cols-2 gap-4 text-sm">
                <div><div className="label">Pil</div><BatteryBar level={d.battery_level} charging={d.battery_charging} /></div>
                <div><div className="label">Depolama</div><StorageBar total={d.storage_total} free={d.storage_free} /></div>
                <div><div className="label">Ağ</div>{d.network_type ?? "—"}</div>
                <div><div className="label">Son bağlantı</div>{ago(d.last_seen_at)}</div>
              </div>
            </Link>))}
        </div>)}
      {pair && <PairModal onClose={() => setPair(false)} />}
    </div>
  );
}
