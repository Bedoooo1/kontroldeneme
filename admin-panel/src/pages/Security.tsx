import { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import { api, ApiError, type SessionInfo } from "../lib/api";
import { ErrorText } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";

function TwoFactor() {
  const { user, reloadUser } = useAuth();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState(""); const [code, setCode] = useState(""); const [password, setPassword] = useState(""); const [error, setError] = useState("");
  const run = async (fn: () => Promise<unknown>) => { setError(""); try { await fn(); await reloadUser(); setSetup(null); setCode(""); setPassword(""); } catch (e) { setError((e as ApiError).message); } };
  useEffect(() => { if (setup) QRCode.toDataURL(setup.otpauth_uri, { margin: 1, width: 180 }).then(setQr); }, [setup]);
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between"><div><h2 className="font-medium">İki aşamalı doğrulama (TOTP)</h2><p className="text-sm text-muted">Authenticator uygulamasıyla ek koruma</p></div>
        <span className={`rounded-full px-2.5 py-0.5 text-xs ${user?.totp_enabled ? "bg-ok/10 text-ok" : "bg-panel2 text-muted"}`}>{user?.totp_enabled ? "Açık" : "Kapalı"}</span></div>
      <div className="mt-4 space-y-3"><ErrorText msg={error} />
        {!user?.totp_enabled && !setup && <button className="btn-primary" onClick={() => run(async () => { setSetup(await api("/auth/2fa/setup", { method: "POST" })); }).then(() => {})}>Kurulumu başlat</button>}
        {setup && !user?.totp_enabled && (<div className="flex flex-wrap items-start gap-5">
          {qr && <img src={qr} alt="2FA QR" className="rounded-lg bg-white p-1" width={180} height={180} />}
          <div className="min-w-60 flex-1 space-y-3"><p className="text-sm text-muted">QR kodu okutun veya anahtarı elle girin:</p><code className="block break-all rounded bg-bg p-2 text-xs">{setup.secret}</code>
            <input className="input" placeholder="6 haneli kod" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
            <button className="btn-primary" onClick={() => api("/auth/2fa/enable", { method: "POST", json: { code } }).then(reloadUser).then(() => { setSetup(null); setCode(""); }).catch((e: ApiError) => setError(e.message))}>Etkinleştir</button></div></div>)}
        {user?.totp_enabled && (<div className="grid max-w-md gap-2"><input className="input" type="password" placeholder="Parola" value={password} onChange={(e) => setPassword(e.target.value)} /><input className="input" placeholder="Güncel 6 haneli kod" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn-danger" onClick={() => run(() => api("/auth/2fa/disable", { method: "POST", json: { password, code } }))}>2FA'yı kapat</button></div>)}
      </div>
    </div>
  );
}

function ChangePassword({ onDone }: { onDone: () => void }) {
  const [cur, setCur] = useState(""); const [next, setNext] = useState(""); const [again, setAgain] = useState("");
  const [error, setError] = useState(""); const [ok, setOk] = useState(false);
  const submit = async () => {
    setError(""); setOk(false);
    if (next !== again) { setError("Yeni parolalar aynı değil."); return; }
    try {
      await api("/auth/password/change", { method: "POST", json: { current_password: cur, new_password: next } });
      setOk(true); setCur(""); setNext(""); setAgain(""); onDone();
    } catch (e) { setError((e as ApiError).message); }
  };
  return (
    <div className="card p-5">
      <h2 className="font-medium">Parolayı değiştir</h2>
      <p className="mb-3 text-sm text-muted">Değiştirince bu oturum dışındaki tüm oturumlar kapatılır.</p>
      <div className="grid max-w-md gap-2">
        <ErrorText msg={error} />
        {ok && <p className="text-sm text-ok">Parola değiştirildi; diğer oturumlar kapatıldı.</p>}
        <input className="input" type="password" placeholder="Güncel parola" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} />
        <input className="input" type="password" placeholder="Yeni parola (en az 10 karakter)" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        <input className="input" type="password" placeholder="Yeni parola (tekrar)" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
        <button className="btn-primary" disabled={!cur || next.length < 10} onClick={submit}>Parolayı değiştir</button>
      </div>
    </div>
  );
}

export default function Security() {
  const { logout } = useAuth();
  const [sessions, setSessions] = useState<SessionInfo[]>([]); const [msg, setMsg] = useState("");
  const load = useCallback(() => api<SessionInfo[]>("/auth/sessions").then(setSessions).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="space-y-6">
      <div><h1 className="text-2xl font-semibold">Güvenlik</h1><p className="text-sm text-muted">Hesap ve oturum ayarları</p></div>
      <ChangePassword onDone={load} />
      <TwoFactor />
      <div className="card p-5">
        <h2 className="mb-3 font-medium">Aktif oturumlar</h2>
        {sessions.map((s) => (
          <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-3 text-sm last:border-0">
            <div className="min-w-0"><div className="truncate">{s.user_agent || "Bilinmeyen tarayıcı"} {s.current && <span className="ml-1 rounded bg-brand/20 px-1.5 text-xs text-brand2">bu oturum</span>}</div><div className="text-xs text-muted">{s.ip} · son kullanım {dateTime(s.last_used_at)}</div></div>
            {!s.current && <button className="btn-danger" onClick={() => api(`/auth/sessions/${s.id}`, { method: "DELETE" }).then(load)}>Sonlandır</button>}
          </div>))}
        <button className="btn-ghost mt-3" onClick={async () => { await api("/auth/logout-all", { method: "POST" }); await logout(); }}>Tüm oturumları kapat</button>
      </div>
      <div className="card p-5">
        <h2 className="font-medium">Eşleştirme anahtarı</h2>
        <p className="mb-3 text-sm text-muted">Yenilediğinizde üretilmiş ama kullanılmamış tüm eşleştirme kodları geçersiz olur. Mevcut bağlı cihazlar etkilenmez.</p>
        <button className="btn-ghost" onClick={() => api("/devices/pairing-key/rotate", { method: "POST" }).then(() => setMsg("Anahtar yenilendi, açık kodlar iptal edildi."))}>Anahtarı yenile</button>
        {msg && <p className="mt-2 text-sm text-ok">{msg}</p>}
      </div>
    </div>
  );
}
