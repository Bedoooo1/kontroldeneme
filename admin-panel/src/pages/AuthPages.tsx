import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ErrorText } from "../components/ui";

function Shell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-full place-items-center p-4">
      <div className="card page-enter w-full max-w-sm p-7">
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 grid h-11 w-11 place-items-center rounded-xl bg-brand text-lg font-bold text-white">M</div>
          <h1 className="text-xl font-semibold">{title}</h1>
          <p className="mt-1 text-sm text-muted">{subtitle}</p>
        </div>
        {children}
      </div>
    </div>
  );
}

function useSubmit(fn: () => Promise<void>) {
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setError(""); setBusy(true);
    try { await fn(); } catch (err) { setError(err instanceof ApiError ? err.message : "Sunucuya ulaşılamadı."); } finally { setBusy(false); }
  };
  return { error, busy, submit };
}

export function Login() {
  const { login, login2fa } = useAuth();
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [mfa, setMfa] = useState<string | null>(null); const [code, setCode] = useState("");
  const { error, busy, submit } = useSubmit(async () => {
    if (mfa) { await login2fa(mfa, code); return; }
    const r = await login(email, password); if (r.mfaToken) setMfa(r.mfaToken);
  });
  return (
    <Shell title="Yönetim Paneli" subtitle={mfa ? "İki aşamalı doğrulama kodunu girin" : "Hesabınıza giriş yapın"}>
      <form onSubmit={submit} className="space-y-4">
        {!mfa ? (<>
          <div><label className="label">E-posta</label><input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <div><label className="label">Parola</label><input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        </>) : (
          <div><label className="label">Doğrulama kodu</label><input className="input text-center text-xl tracking-widest" autoComplete="one-time-code" autoFocus maxLength={24} required value={code} onChange={(e) => setCode(e.target.value)} />
            <p className="mt-2 text-xs text-muted">Authenticator'daki 6 haneli kodu girin. Telefonunuza erişemiyorsanız <b>kurtarma kodlarınızdan</b> birini yazın.</p></div>
        )}
        <ErrorText msg={error} />
        <button className="btn-primary w-full" disabled={busy}>{busy ? "…" : mfa ? "Doğrula" : "Giriş yap"}</button>
        {mfa && <button type="button" className="btn-ghost w-full" onClick={() => { setMfa(null); setCode(""); }}>← Geri dön</button>}
      </form>
      <div className="mt-5 flex justify-between text-sm text-muted">
        <Link className="hover:text-white" to="/forgot-password">Şifremi unuttum</Link>
        <Link className="hover:text-white" to="/register">Kayıt ol</Link>
      </div>
    </Shell>
  );
}

export function Register() {
  const nav = useNavigate(); const { login } = useAuth();
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const { error, busy, submit } = useSubmit(async () => {
    await api("/auth/register", { method: "POST", json: { email, password } });
    await login(email, password); nav("/");
  });
  return (
    <Shell title="Hesap oluştur" subtitle="Kendi cihazlarınızı yönetmeye başlayın">
      <form onSubmit={submit} className="space-y-4">
        <div><label className="label">E-posta</label><input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><label className="label">Parola (en az 10 karakter)</label><input className="input" type="password" autoComplete="new-password" minLength={10} required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        <ErrorText msg={error} />
        <button className="btn-primary w-full" disabled={busy}>{busy ? "…" : "Kayıt ol"}</button>
      </form>
      <p className="mt-5 text-center text-sm text-muted">Zaten hesabınız var mı? <Link className="text-brand2" to="/login">Giriş yap</Link></p>
    </Shell>
  );
}

export function ForgotPassword() {
  const [email, setEmail] = useState(""); const [sent, setSent] = useState(false);
  const { error, busy, submit } = useSubmit(async () => { await api("/auth/password-reset/request", { method: "POST", json: { email } }); setSent(true); });
  return (
    <Shell title="Şifre yenileme" subtitle="E-posta adresinizi girin">
      {sent ? <p className="rounded-lg bg-ok/10 p-3 text-sm text-ok">Kayıtlı bir hesap varsa sıfırlama bağlantısı gönderilecektir.</p> : (
        <form onSubmit={submit} className="space-y-4">
          <div><label className="label">E-posta</label><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <ErrorText msg={error} /><button className="btn-primary w-full" disabled={busy}>Bağlantı iste</button>
        </form>)}
      <p className="mt-5 text-center text-sm"><Link className="text-brand2" to="/login">Girişe dön</Link></p>
    </Shell>
  );
}

export function ResetPassword() {
  const [params] = useSearchParams(); const nav = useNavigate();
  const [pw, setPw] = useState(""); const [done, setDone] = useState(false);
  const { error, busy, submit } = useSubmit(async () => {
    await api("/auth/password-reset/confirm", { method: "POST", json: { token: params.get("token") ?? "", new_password: pw } });
    setDone(true); setTimeout(() => nav("/login"), 1500);
  });
  return (
    <Shell title="Yeni parola" subtitle="Hesabınız için yeni bir parola belirleyin">
      {done ? <p className="rounded-lg bg-ok/10 p-3 text-sm text-ok">Parola güncellendi. Girişe yönlendiriliyorsunuz…</p> : (
        <form onSubmit={submit} className="space-y-4">
          <div><label className="label">Yeni parola</label><input className="input" type="password" autoComplete="new-password" minLength={10} required value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          <ErrorText msg={error} /><button className="btn-primary w-full" disabled={busy}>Parolayı güncelle</button>
        </form>)}
    </Shell>
  );
}
