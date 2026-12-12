import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../lib/api";
import { AUDIT_LABELS, dateTime } from "../lib/format";

export default function Audit() {
  const [rows, setRows] = useState<AuditEntry[] | null>(null);
  useEffect(() => { api<AuditEntry[]>("/audit?limit=200").then(setRows).catch(() => setRows([])); }, []);
  return (
    <div className="space-y-6">
      <div><h1 className="text-2xl font-semibold">Denetim Kaydı</h1><p className="text-sm text-muted">Hesabınızdaki güvenlik ve yönetim olayları</p></div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm"><thead><tr className="border-b border-line text-left text-xs text-muted"><th className="p-3">Zaman</th><th className="p-3">Olay</th><th className="p-3">IP</th></tr></thead>
          <tbody>{rows?.map((r) => <tr key={r.id} className="border-b border-line last:border-0"><td className="whitespace-nowrap p-3 text-muted">{dateTime(r.created_at)}</td><td className="p-3">{AUDIT_LABELS[r.action] ?? r.action}</td><td className="p-3 text-muted">{r.ip}</td></tr>)}</tbody></table>
        {rows && rows.length === 0 && <p className="p-6 text-center text-muted">Kayıt yok</p>}
      </div>
    </div>
  );
}
