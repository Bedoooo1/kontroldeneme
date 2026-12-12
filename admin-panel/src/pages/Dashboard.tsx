import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BatteryBar, StatusBadge, Stat } from "../components/ui";
import { useDevices } from "../lib/devices";
import { ago, bytes } from "../lib/format";

const tip = { contentStyle: { background: "#182033", border: "1px solid #232d44", borderRadius: 8, fontSize: 12 } };

export default function Dashboard() {
  const { devices, dashboard: d, loaded } = useDevices();
  if (!loaded || !d) return <p className="text-muted">Yükleniyor…</p>;
  const active = devices.filter((x) => x.status === "active");
  const pie = [{ name: "Çevrimiçi", value: d.online, c: "#34d399" }, { name: "Çevrimdışı", value: d.offline, c: "#4b5675" }];
  const batt = active.filter((x) => x.battery_level != null).map((x) => ({ name: x.name, pil: x.battery_level }));
  const usedPct = d.storage_total ? Math.round(((d.storage_total - d.storage_free) / d.storage_total) * 100) : null;
  const pending = devices.filter((x) => x.status === "pending");

  return (
    <div className="space-y-6">
      <div><h1 className="text-2xl font-semibold">Dashboard</h1><p className="text-sm text-muted">Cihazlarınızın anlık durumu</p></div>

      {pending.length > 0 && (
        <Link to="/devices" className="card flex items-center justify-between border-warn/40 bg-warn/5 p-4 text-sm">
          <span><b className="text-warn">{pending.length}</b> cihaz eşleştirme onayınızı bekliyor</span><span className="text-warn">İncele →</span>
        </Link>)}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Toplam cihaz" value={d.total} />
        <Stat label="Çevrimiçi" value={d.online} accent="text-ok" />
        <Stat label="Çevrimdışı" value={d.offline} />
        <Stat label="Ort. pil" value={d.avg_battery != null ? `${d.avg_battery}%` : "—"} hint={d.low_battery ? `${d.low_battery} cihazda pil düşük` : undefined} accent={d.low_battery ? "text-warn" : ""} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5">
          <h2 className="mb-3 text-sm font-medium text-muted">Bağlantı durumu</h2>
          {d.total === 0 ? <p className="py-10 text-center text-sm text-muted">Henüz cihaz yok</p> : (
            <div className="h-48"><ResponsiveContainer><PieChart>
              <Pie data={pie} dataKey="value" innerRadius={50} outerRadius={75} paddingAngle={3} stroke="none">{pie.map((p) => <Cell key={p.name} fill={p.c} />)}</Pie>
              <Tooltip {...tip} />
            </PieChart></ResponsiveContainer></div>)}
          <div className="flex justify-center gap-4 text-xs text-muted">{pie.map((p) => <span key={p.name}><i className="mr-1 inline-block h-2 w-2 rounded-full" style={{ background: p.c }} />{p.name}</span>)}</div>
        </div>
        <div className="card p-5 lg:col-span-2">
          <h2 className="mb-3 text-sm font-medium text-muted">Cihaz başına pil seviyesi</h2>
          {batt.length === 0 ? <p className="py-10 text-center text-sm text-muted">Pil verisi bekleniyor</p> : (
            <div className="h-52"><ResponsiveContainer><BarChart data={batt}>
              <CartesianGrid stroke="#232d44" vertical={false} /><XAxis dataKey="name" stroke="#8a96b2" fontSize={12} /><YAxis domain={[0, 100]} stroke="#8a96b2" fontSize={12} />
              <Tooltip {...tip} cursor={{ fill: "#ffffff08" }} /><Bar dataKey="pil" fill="#6366f1" radius={[6, 6, 0, 0]} />
            </BarChart></ResponsiveContainer></div>)}
        </div>
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-medium text-muted">Depolama (tüm cihazlar)</h2><span className="text-sm">{usedPct != null ? `%${usedPct} dolu` : "—"}</span></div>
        <div className="h-2.5 overflow-hidden rounded bg-panel2"><div className="h-full bg-brand" style={{ width: `${usedPct ?? 0}%` }} /></div>
        <div className="mt-2 text-xs text-muted">{bytes(d.storage_total - d.storage_free)} kullanımda / {bytes(d.storage_total)} toplam</div>
      </div>

      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-line px-5 py-3"><h2 className="text-sm font-medium text-muted">Cihazlar</h2><Link to="/devices" className="text-sm text-brand2">Tümü</Link></div>
        {active.length === 0 ? <p className="p-6 text-center text-sm text-muted">Cihaz eklemek için <Link className="text-brand2" to="/devices">Cihazlar</Link> sayfasına gidin.</p> :
          active.slice(0, 6).map((x) => (
            <Link key={x.id} to={`/devices/${x.id}`} className="flex items-center justify-between gap-3 border-b border-line px-5 py-3 last:border-0 hover:bg-panel2">
              <div className="min-w-0"><div className="truncate font-medium">{x.name}</div><div className="text-xs text-muted">{x.manufacturer} {x.model} · {ago(x.last_seen_at)}</div></div>
              <div className="hidden sm:block"><BatteryBar level={x.battery_level} charging={x.battery_charging} /></div><StatusBadge device={x} />
            </Link>))}
      </div>
    </div>
  );
}
