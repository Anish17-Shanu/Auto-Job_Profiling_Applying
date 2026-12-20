import { BrowserRouter, Link, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./lib/auth";
import { Button, ToastProvider } from "./components/ui";
import { Layout } from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import JobsPage from "./pages/JobsPage";
import MatchesPage from "./pages/MatchesPage";
import ApplicationsPage from "./pages/ApplicationsPage";
import CandidatesPage from "./pages/CandidatesPage";
import SourcesPage from "./pages/SourcesPage";
import TeamPage from "./pages/TeamPage";
import AuditPage from "./pages/AuditPage";
import SettingsPage from "./pages/SettingsPage";
import MorePage from "./pages/MorePage";

function BootScreen() {
  return (
    <div className="boot-screen">
      <span className="spinner" aria-hidden="true" />
      <p>Loading workspace…</p>
    </div>
  );
}

function RequireAuth() {
  const { token, booting } = useAuth();
  if (booting) return <BootScreen />;
  if (!token) return <Navigate to="/login" replace />;
  return <Outlet />;
}

function RequireAdmin() {
  const { user } = useAuth();
  if (user && user.role !== "admin") return <Navigate to="/" replace />;
  return <Outlet />;
}

function NotFoundPage() {
  return (
    <div className="page">
      <div className="not-found">
        <p className="eyebrow">404</p>
        <h2>This page does not exist</h2>
        <p className="page-subtitle">The link may be stale, or the page may have moved.</p>
        <Link to="/">
          <Button>Back to dashboard</Button>
        </Link>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route element={<RequireAuth />}>
              <Route element={<Layout />}>
                <Route index element={<DashboardPage />} />
                <Route path="jobs" element={<JobsPage />} />
                <Route path="matches" element={<MatchesPage />} />
                <Route path="applications" element={<ApplicationsPage />} />
                <Route path="candidates" element={<CandidatesPage />} />
                <Route path="sources" element={<SourcesPage />} />
                <Route element={<RequireAdmin />}>
                  <Route path="team" element={<TeamPage />} />
                </Route>
                <Route path="audit" element={<AuditPage />} />
                <Route path="settings" element={<SettingsPage />} />
                <Route path="more" element={<MorePage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Route>
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}
