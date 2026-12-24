import { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import { api, ApiError, type SessionInfo } from "../lib/api";
import { CopyButton, ErrorText, Icon, PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";

function downloadCodes(codes: string[]) {
  const blob = new Blob([`MDM Panel 2FA kurtarma kodları\nHer kod yalnızca bir kez kullanılır.\n\n${codes.join("\n")}\n`], { type: "text/plain" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "mdm-kurtarma-kodlari.txt"; a.click(); URL.revokeObjectURL(a.href);
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [saved, setSaved] = useState(false);
  return (
    <div className="space-y-3 rounded-lg border border-warn/40 bg-warn/5 p-4">
      <p className="text-sm"><b className="text-warn">Kurtarma kodlarınızı şimdi kaydedin.</b> Telefonunuzu kaybederseniz hesaba bu kodlarla girersiniz. Her kod bir kez çalışır ve bir daha gösterilmez.</p>
      <div className="grid grid-cols-2 gap-2 font-mono text-sm sm:grid-cols-4">{codes.map((c) => <code key={c} className="rounded bg-bg px-2 py-1.5 text-center">{c}</code>)}</div>
      <div className="flex flex-wrap gap-2"><CopyButton text={codes.join("\n")} label="Hepsini kopyala" />
        <button type="button" className="btn-ghost" onClick={() => downloadCodes(codes)}><Icon name="download" className="h-4 w-4" />İndir (.txt)</button></div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />Kodları güvenli bir yere kaydettim</label>
      <button className="btn-primary" disabled={!saved} onClick={onDone}>Tamam</button>
    </div>
  );
}

function TwoFactor() {
  const { user, reloadUser } = useAuth();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState(""); const [code, setCode] = useState(""); const [password, setPassword] = useState("");
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [mode, setMode] = useState<"" | "regen" | "disable">("");
  useEffect(() => { if (setup) QRCode.toDataURL(setup.otpauth_uri, { margin: 1, width: 180 }).then(setQr); else setQr(""); }, [setup]);
  const act = async (fn: () => Promise<void>) => {
    setError(""); setBusy(true);
    try { await fn(); } catch (e) { setError((e as ApiError).message ?? "İşlem başarısız."); } finally { setBusy(false); }
  };
  const reset = () => { setCode(""); setPassword(""); setMode(""); };
  const digits = (v: string) => v.replace(/\D/g, "").slice(0, 6);
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between"><div><h2 className="font-medium">İki aşamalı doğrulama (TOTP)</h2><p className="text-sm text-muted">Authenticator uygulamasıyla ek koruma</p></div>
        <span className={`rounded-full px-2.5 py-0.5 text-xs ${user?.totp_enabled ? "bg-ok/10 text-ok" : "bg-panel2 text-muted"}`}>{user?.totp_enabled ? "Açık" : "Kapalı"}</span></div>
      <div className="mt-4 space-y-3"><ErrorText msg={error} />
        {codes && <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />}
        {!user?.totp_enabled && !setup && <button className="btn-primary" disabled={busy}
          onClick={() => act(async () => { setSetup(await api("/auth/2fa/setup", { method: "POST" })); })}>Kurulumu başlat</button>}
        {setup && !user?.totp_enabled && (<div className="flex flex-wrap items-start gap-5">
          {qr ? <img src={qr} alt="2FA QR" className="rounded-lg bg-white p-1" width={180} height={180} /> : <div className="skeleton h-[180px] w-[180px]" />}
          <div className="min-w-60 flex-1 space-y-3">
            <p className="text-sm text-muted">1) Authenticator uygulamanızla (Google Authenticator, Microsoft Authenticator, Aegis…) QR kodu okutun ya da anahtarı elle girin:</p>
            <div className="flex items-center gap-2"><code className="block flex-1 break-all rounded bg-bg p-2 text-xs">{setup.secret}</code><CopyButton text={setup.secret} /></div>
            <p className="text-sm text-muted">2) Uygulamada görünen 6 haneli kodu girin:</p>
            <input className="input tracking-widest" placeholder="123456" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(digits(e.target.value))} />
            <div className="flex gap-2"><button className="btn-primary" disabled={busy || code.length !== 6}
              onClick={() => act(async () => { const r = await api<{ codes: string[] }>("/auth/2fa/enable", { method: "POST", json: { code } }); setCodes(r.codes); setSetup(null); setCode(""); await reloadUser(); })}>Etkinleştir</button>
              <button className="btn-ghost" onClick={() => { setSetup(null); setCode(""); setError(""); }}>Vazgeç</button></div></div></div>)}
        {user?.totp_enabled && !codes && (<div className="space-y-3">
          <p className="text-sm text-muted">Kalan kurtarma kodu: <b className={user.recovery_codes_left <= 2 ? "text-warn" : "text-slate-200"}>{user.recovery_codes_left}</b>{user.recovery_codes_left <= 2 && " — az kaldı, yenilemeniz önerilir."}</p>
          {!mode && <div className="flex flex-wrap gap-2"><button className="btn-ghost" onClick={() => { setMode("regen"); setError(""); }}><Icon name="key" className="h-4 w-4" />Kurtarma kodlarını yenile</button>
            <button className="btn-danger" onClick={() => { setMode("disable"); setError(""); }}>2FA'yı kapat</button></div>}
          {mode && (<div className="grid max-w-md gap-2">
            <input className="input" type="password" placeholder="Parola" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            <input className="input" placeholder="6 haneli kod veya kurtarma kodu" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
            <p className="text-xs text-muted">Giriş yaptığınız kod az önce kullanıldıysa yeni kodun çıkmasını (≤30 sn) bekleyin ya da bir kurtarma kodu girin.</p>
            <div className="flex gap-2">
              {mode === "regen"
                ? <button className="btn-primary" disabled={busy || !password || !code} onClick={() => act(async () => { const r = await api<{ codes: string[] }>("/auth/2fa/recovery-codes", { method: "POST", json: { password, code } }); setCodes(r.codes); reset(); await reloadUser(); })}>Yenile</button>
                : <button className="btn-danger" disabled={busy || !password || !code} onClick={() => act(async () => { await api("/auth/2fa/disable", { method: "POST", json: { password, code } }); reset(); await reloadUser(); })}>Kapat</button>}
              <button className="btn-ghost" onClick={() => { reset(); setError(""); }}>Vazgeç</button></div></div>)}
        </div>)}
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
      <PageHeader title="Güvenlik" sub="Hesap ve oturum ayarları" />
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
