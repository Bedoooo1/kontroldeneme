import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, logoutRequest, refreshSession, setAccessToken, setAuthLostHandler, type TokenResponse, type User } from "./api";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<{ mfaToken?: string }>;
  login2fa: (mfaToken: string, code: string) => Promise<void>;
  logout: () => Promise<void>;
  reloadUser: () => Promise<void>;
}
const Ctx = createContext<AuthCtx>(null!);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const finish = (t: TokenResponse) => { setAccessToken(t.access_token); setUser(t.user); };

  useEffect(() => {
    setAuthLostHandler(() => setUser(null));
    (async () => {
      if (await refreshSession()) {
        try { setUser(await api<User>("/auth/me")); } catch { /* oturum yok */ }
      }
      setLoading(false);
    })();
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const t = await api<TokenResponse>("/auth/login", { method: "POST", json: { email, password } });
    if (t.mfa_required) return { mfaToken: t.mfa_token! };
    finish(t);
    return {};
  }, []);
  const login2fa = useCallback(async (mfa_token: string, code: string) => {
    finish(await api<TokenResponse>("/auth/login/2fa", { method: "POST", json: { mfa_token, code } }));
  }, []);
  const logout = useCallback(async () => {
    await logoutRequest().catch(() => {});
    setAccessToken(null); setUser(null);
  }, []);
  const reloadUser = useCallback(async () => setUser(await api<User>("/auth/me")), []);

  const value = useMemo(() => ({ user, loading, login, login2fa, logout, reloadUser }), [user, loading, login, login2fa, logout, reloadUser]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
