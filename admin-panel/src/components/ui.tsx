import type { ReactNode } from "react";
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
