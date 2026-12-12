import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./lib/auth";
import { DevicesProvider } from "./lib/devices";
import Layout from "./components/Layout";
import { Login, Register, ForgotPassword, ResetPassword } from "./pages/AuthPages";
import Dashboard from "./pages/Dashboard";
import Devices from "./pages/Devices";
import DeviceDetail from "./pages/DeviceDetail";
import Security from "./pages/Security";
import Audit from "./pages/Audit";

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <div className="grid h-full place-items-center text-muted">Yükleniyor…</div>;
  if (!user)
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  return (
    <DevicesProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="devices" element={<Devices />} />
          <Route path="devices/:id" element={<DeviceDetail />} />
          <Route path="security" element={<Security />} />
          <Route path="audit" element={<Audit />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </DevicesProvider>
  );
}
