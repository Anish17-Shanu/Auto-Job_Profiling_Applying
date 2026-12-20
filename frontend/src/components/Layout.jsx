import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useToast } from "./ui";
import { Icon } from "./icons";

const PRIMARY_NAV = [
  { to: "/", label: "Dashboard", icon: "home", end: true },
  { to: "/jobs", label: "Jobs", icon: "jobs" },
  { to: "/matches", label: "Matches", icon: "matches" },
  { to: "/applications", label: "Applications", icon: "applications" },
  { to: "/candidates", label: "Candidates", icon: "candidates" }
];

const SECONDARY_NAV = [
  { to: "/sources", label: "Sources", icon: "sources" },
  { to: "/team", label: "Team", icon: "users", adminOnly: true },
  { to: "/audit", label: "Activity", icon: "audit" },
  { to: "/settings", label: "Settings", icon: "settings" }
];

const MOBILE_NAV = [
  { to: "/", label: "Home", icon: "home", end: true },
  { to: "/jobs", label: "Jobs", icon: "jobs" },
  { to: "/matches", label: "Matches", icon: "matches" },
  { to: "/applications", label: "Apply", icon: "applications" },
  { to: "/more", label: "More", icon: "more" }
];

const TITLES = {
  "/": "Dashboard",
  "/jobs": "Jobs",
  "/matches": "Matches",
  "/applications": "Applications",
  "/candidates": "Candidates",
  "/sources": "Job sources",
  "/team": "Team",
  "/audit": "Activity",
  "/settings": "Settings",
  "/more": "More"
};

function initials(name) {
  return String(name || "?")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("");
}

function NavItems({ items }) {
  return items.map((item) => (
    <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
      <Icon name={item.icon} size={19} />
      <span>{item.label}</span>
    </NavLink>
  ));
}

export function Layout() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const { success } = useToast();
  const title = TITLES[location.pathname] || "AutoJob";
  const secondary = SECONDARY_NAV.filter((item) => !item.adminOnly || user?.role === "admin");

  async function handleLogout() {
    await logout();
    success("Signed out.");
    navigate("/login", { replace: true });
  }

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>

      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">A</span>
          <div>
            <strong>AutoJob</strong>
            <span>Job search workspace</span>
          </div>
        </div>

        <nav className="nav" aria-label="Primary">
          <span className="nav-label">Workspace</span>
          <NavItems items={PRIMARY_NAV} />
          <span className="nav-label">Manage</span>
          <NavItems items={secondary} />
        </nav>

        <div className="sidebar-foot">
          <div className="user-chip">
            <span className="avatar">{initials(user?.full_name)}</span>
            <div>
              <strong>{user?.full_name}</strong>
              <span>{user?.organization?.name}</span>
            </div>
          </div>
          <button type="button" className="logout-button" onClick={handleLogout}>
            <Icon name="logout" size={18} />
            Sign out
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-brand">
            <span className="brand-mark small" aria-hidden="true">A</span>
            <strong>AutoJob</strong>
          </div>
          <h1 className="topbar-title">{title}</h1>
          <div className="topbar-user">
            <span className="topbar-org">{user?.organization?.name}</span>
            <span className="avatar">{initials(user?.full_name)}</span>
          </div>
        </header>

        <main id="main" className="content">
          <Outlet />
        </main>
      </div>

      <nav className="mobile-nav" aria-label="Mobile">
        {MOBILE_NAV.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "mobile-link active" : "mobile-link")}>
            <Icon name={item.icon} size={21} />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
