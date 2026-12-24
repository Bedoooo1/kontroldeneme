import { useState, type ReactNode } from "react";
import type { Device } from "../lib/api";
import { bytes } from "../lib/format";

export function StatusBadge({ device }: { device: Pick<Device, "status" | "online"> }) {
  const map = {
    active: device.online ? ["Çevrimiçi", "text-ok bg-ok/10"] : ["Çevrimdışı", "text-muted bg-panel2"],
    pending: ["Onay bekliyor", "text-warn bg-warn/10"],
    revoked: ["Bağlantı kesildi", "text-bad bg-bad/10"],
    rejected: ["Reddedildi", "text-bad bg-bad/10"],
  } as const;
  const [label, cls] = map[device.status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${device.status === "active" && device.online ? "dot-live" : ""}`} />
      {label}
    </span>
  );
}

export function BatteryBar({ level, charging }: { level: number | null; charging?: boolean | null }) {
  if (level == null) return <span className="text-muted">—</span>;
  const color = level <= 20 ? "bg-bad" : level <= 50 ? "bg-warn" : "bg-ok";
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-16 overflow-hidden rounded bg-panel2"><div className={`h-full ${color}`} style={{ width: `${level}%` }} /></div>
      <span className="text-xs tabular-nums">{level}%{charging ? " ⚡" : ""}</span>
    </div>
  );
}

export function StorageBar({ total, free }: { total: number | null; free: number | null }) {
  if (!total || free == null) return <span className="text-muted">—</span>;
  const used = total - free, pct = Math.round((used / total) * 100);
  return (
    <div>
      <div className="h-2 w-28 overflow-hidden rounded bg-panel2"><div className={`h-full ${pct > 90 ? "bg-bad" : "bg-brand"}`} style={{ width: `${pct}%` }} /></div>
      <div className="mt-1 text-xs text-muted">{bytes(used)} / {bytes(total)}</div>
    </div>
  );
}

export function Stat({ label, value, hint, accent }: { label: string; value: ReactNode; hint?: string; accent?: string }) {
  return (
    <div className="card p-4 transition hover:border-brand/50">
      <div className="text-xs font-medium uppercase tracking-wide text-muted">{label}</div>
      <div className={`mt-2 text-3xl font-semibold tabular-nums ${accent ?? ""}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onMouseDown={onClose}>
      <div className="card page-enter w-full max-w-md p-6" onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold">{title}</h3>
          <button className="text-muted hover:text-white" onClick={onClose} aria-label="Kapat">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export const ErrorText = ({ msg }: { msg: string }) => msg ? <p role="alert" className="rounded-lg bg-bad/10 px-3 py-2 text-sm text-bad">{msg}</p> : null;

const PATHS: Record<string, string> = {
  dash: "M3 13h8V3H3v10Zm0 8h8v-6H3v6Zm10 0h8V11h-8v10Zm0-18v6h8V3h-8Z",
  phone: "M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm5 18.2a1 1 0 1 0 0-2 1 1 0 0 0 0 2ZM7 5v11h10V5H7Z",
  shield: "M12 2 4 5v6c0 5 3.4 9.7 8 11 4.6-1.3 8-6 8-11V5l-8-3Zm-1 14-4-4 1.4-1.4L11 13.2l5.6-5.6L18 9l-7 7Z",
  log: "M6 2h9l5 5v13a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm8 1.5V8h4.5L14 3.5ZM7 12h10v1.6H7V12Zm0 4h10v1.6H7V16Z",
  logout: "M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5v-2H5V5h5V3Zm6.6 4.4L15.2 8.8 17.4 11H9v2h8.4l-2.2 2.2 1.4 1.4L21.2 12l-4.6-4.6Z",
  copy: "M16 1H4a2 2 0 0 0-2 2v14h2V3h12V1Zm3 4H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2Zm0 16H8V7h11v14Z",
  check: "M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4L9 16.2Z",
  download: "M5 20h14v-2H5v2ZM19 9h-4V3H9v6H5l7 7 7-7Z",
  key: "M12.7 10A6 6 0 1 0 12.7 14H16v3h3v-3h2v-4h-8.3ZM7 14a2 2 0 1 1 0-4 2 2 0 0 1 0 4Z",
};
export function Icon({ name, className = "h-5 w-5" }: { name: keyof typeof PATHS | string; className?: string }) {
  return <svg viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true"><path d={PATHS[name]} /></svg>;
}

export function CopyButton({ text, label = "Kopyala" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="btn-ghost" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1800); } catch { /* pano izni yok */ }
    }}><Icon name={done ? "check" : "copy"} className="h-4 w-4" />{done ? "Kopyalandı" : label}</button>
  );
}

export function PageHeader({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{sub && <p className="mt-0.5 text-sm text-muted">{sub}</p>}</div>
      {children}
    </div>
  );
}
