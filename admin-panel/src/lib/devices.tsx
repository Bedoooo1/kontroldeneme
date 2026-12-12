import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, getAccessToken, refreshSession, type Dashboard, type Device } from "./api";

interface Ctx { devices: Device[]; dashboard: Dashboard | null; loaded: boolean; live: boolean; reload: () => Promise<void> }
const DevicesCtx = createContext<Ctx>(null!);
export const useDevices = () => useContext(DevicesCtx);

/** Cihaz listesi + özet; WebSocket ile gerçek zamanlı güncellenir. */
export function DevicesProvider({ children }: { children: ReactNode }) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [live, setLive] = useState(false);
  const dashTimer = useRef<number | undefined>(undefined);

  const loadDash = useCallback(() => {
    window.clearTimeout(dashTimer.current);
    dashTimer.current = window.setTimeout(() => api<Dashboard>("/dashboard").then(setDashboard).catch(() => {}), 300);
  }, []);
  const reload = useCallback(async () => {
    const [d, s] = await Promise.all([api<Device[]>("/devices"), api<Dashboard>("/dashboard")]);
    setDevices(d); setDashboard(s); setLoaded(true);
  }, []);

  useEffect(() => { reload().catch(() => setLoaded(true)); }, [reload]);

  useEffect(() => {
    let ws: WebSocket | null = null, ping: number | undefined, retry: number | undefined, stopped = false, attempt = 0;
    const connect = () => {
      const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws/panel`;
      ws = new WebSocket(url);
      ws.onopen = () => ws!.send(JSON.stringify({ type: "auth", token: getAccessToken() }));
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "ready") { setLive(true); attempt = 0; reload().catch(() => {}); }
        if (m.type === "device_update") {
          setDevices((prev) => {
            const i = prev.findIndex((d) => d.id === m.device.id);
            if (i === -1) return [m.device, ...prev];
            const next = prev.slice(); next[i] = m.device; return next;
          });
          loadDash();
        }
      };
      ws.onclose = async (e) => {
        setLive(false); window.clearInterval(ping);
        if (stopped) return;
        if (e.code === 4401) await refreshSession();
        retry = window.setTimeout(connect, Math.min(15000, 1000 * 2 ** attempt++));
      };
      window.clearInterval(ping);
      // Her ping'de güncel access token gönderilir; sunucu oturumu yeniden doğrular
      ping = window.setInterval(() => ws?.readyState === 1 && ws.send(JSON.stringify({ type: "ping", token: getAccessToken() })), 30000);
    };
    connect();
    return () => { stopped = true; window.clearInterval(ping); window.clearTimeout(retry); ws?.close(); };
  }, [reload, loadDash]);

  return <DevicesCtx.Provider value={{ devices, dashboard, loaded, live, reload }}>{children}</DevicesCtx.Provider>;
}
