// Erişim token'ı yalnızca bellekte tutulur (XSS ile localStorage'dan çalınamaz).
// Yenileme token'ı httpOnly çerezdedir; /auth/refresh çağrısı CSRF başlığı ister.

export interface User { id: string; email: string; totp_enabled: boolean; recovery_codes_left: number; created_at: string }
export interface Device {
  id: string; name: string; status: "pending" | "active" | "revoked" | "rejected"; online: boolean;
  model: string; manufacturer: string; android_version: string; app_version: string;
  battery_level: number | null; battery_charging: boolean | null;
  storage_total: number | null; storage_free: number | null; network_type: string | null;
  permissions: Record<string, boolean>; last_seen_at: string | null; last_sync_at: string | null; created_at: string;
}
export interface Dashboard {
  total: number; online: number; offline: number; pending: number; revoked: number;
  avg_battery: number | null; low_battery: number; storage_total: number; storage_free: number;
}
export interface DeviceEvent { id: number; type: string; detail: string; created_at: string }
export interface Metric { ts: string; battery_level: number | null; storage_free: number | null; storage_total: number | null }
export interface AppItem { package: string; name: string; version: string }
export interface AppsList { shared: boolean; updated_at: string | null; apps: AppItem[] }
export interface LocationInfo { shared: boolean; lat: number | null; lon: number | null; accuracy: number | null; captured_at: string | null; updated_at: string | null }
export interface FileItem { id: string; name: string; mime: string; size: number; created_at: string }
export interface RequestItem { id: string; kind: "photo" | "file"; note: string; status: string; created_at: string; resolved_at: string | null; file_id: string | null }
export interface AuditEntry { id: number; action: string; target: string; ip: string; created_at: string }
export interface SessionInfo { id: string; user_agent: string; ip: string; created_at: string; last_used_at: string; current: boolean }
export interface TokenResponse { access_token: string | null; expires_in: number | null; user: User | null; mfa_required: boolean; mfa_token: string | null }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

let accessToken: string | null = null;
let onAuthLost: () => void = () => {};
export const setAccessToken = (t: string | null) => { accessToken = t; };
export const getAccessToken = () => accessToken;
export const setAuthLostHandler = (fn: () => void) => { onAuthLost = fn; };

const csrf = () => document.cookie.split("; ").find((c) => c.startsWith("mdm_csrf="))?.split("=")[1] ?? "";

function errorMessage(body: unknown, status: number): string {
  const d = (body as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg).replace(/^Value error, /, "");
  return `İstek başarısız (${status})`;
}

let refreshing: Promise<boolean> | null = null;
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const r = await fetch("/api/auth/refresh", { method: "POST", credentials: "include", headers: { "X-CSRF-Token": csrf() } });
      if (!r.ok) return false;
      accessToken = ((await r.json()) as TokenResponse).access_token;
      return true;
    } catch { return false; } finally { setTimeout(() => (refreshing = null), 0); }
  })();
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.json !== undefined) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const r = await fetch(`/api${path}`, { ...init, headers, credentials: "include",
    body: init.json !== undefined ? JSON.stringify(init.json) : init.body });
  if (r.status === 401 && retry && accessToken) {
    if (await refreshSession()) return api<T>(path, init, false);
    accessToken = null; onAuthLost();
  }
  if (!r.ok) throw new ApiError(r.status, `${errorMessage(await r.json().catch(() => null), r.status)} (Kod: P-${r.status})`);
  return r.status === 204 ? (undefined as T) : ((await r.json()) as T);
}

/** Kimlik doğrulamalı dosya indirir (tarayıcı bağlantısı Authorization başlığı gönderemez). */
export async function downloadFile(path: string, filename: string, retry = true): Promise<void> {
  const r = await fetch(`/api${path}`, { credentials: "include", headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {} });
  if (r.status === 401 && retry && accessToken && (await refreshSession())) return downloadFile(path, filename, false);
  if (!r.ok) throw new ApiError(r.status, `${errorMessage(await r.json().catch(() => null), r.status)} (Kod: P-D-${r.status})`);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a"); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export const logoutRequest = () =>
  fetch("/api/auth/logout", { method: "POST", credentials: "include", headers: { "X-CSRF-Token": csrf() } });
