import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useDevices } from "../lib/devices";
import { Icon } from "./ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: "dash" },
  { to: "/devices", label: "Cihazlar", icon: "phone" },
  { to: "/security", label: "Güvenlik", icon: "shield" },
  { to: "/audit", label: "Denetim Kaydı", icon: "log" },
];

export default function Layout() {
  const { user, logout } = useAuth();
  const { live, dashboard } = useDevices();
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-full">
      {open && <div className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setOpen(false)} />}
      <aside className={`fixed z-40 flex h-full w-64 flex-col border-r border-line bg-panel transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex items-center gap-2 px-5 py-5 text-lg font-semibold">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-brand to-violet-500 text-white shadow-lg shadow-brand/30">M</span><span>MDM Panel<span className="block text-[11px] font-normal text-muted">Cihaz yönetimi</span></span>
        </div>
        <nav className="flex-1 space-y-1 px-3">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} onClick={() => setOpen(false)}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg border-l-2 px-3 py-2 text-sm transition ${isActive ? "border-brand bg-brand/15 text-brand2" : "border-transparent text-slate-300 hover:bg-panel2"}`}>
              <Icon name={n.icon} className="h-[18px] w-[18px]" />{n.label}
              {n.to === "/devices" && !!dashboard?.pending && <span className="ml-auto rounded-full bg-warn px-2 text-xs font-semibold text-black">{dashboard.pending}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-line p-4 text-xs">
          <div className="mb-2 flex items-center gap-2 text-muted">
            <span className={`h-2 w-2 rounded-full ${live ? "bg-ok dot-live" : "bg-bad"}`} />{live ? "Canlı bağlantı" : "Yeniden bağlanıyor…"}
          </div>
          <div className="flex items-center gap-2.5"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-brand/20 text-sm font-semibold uppercase text-brand2">{user?.email?.[0]}</span><div className="min-w-0"><div className="truncate text-slate-200">{user?.email}</div><div className={user?.totp_enabled ? "text-ok" : "text-warn"}>{user?.totp_enabled ? "2FA açık" : "2FA kapalı"}</div></div></div>
          <button className="btn-ghost mt-3 w-full" onClick={logout}><Icon name="logout" className="h-4 w-4" />Çıkış yap</button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line px-4 py-3 md:hidden">
          <button className="btn-ghost px-2.5" onClick={() => setOpen(true)} aria-label="Menü">☰</button>
          <span className="font-semibold">MDM Panel</span>
        </header>
        <main className="flex-1 overflow-y-auto p-4 md:p-8"><div className="page-enter mx-auto max-w-6xl"><Outlet /></div></main>
      </div>
    </div>
  );
}
