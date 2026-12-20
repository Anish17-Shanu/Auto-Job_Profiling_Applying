import { Link, useNavigate } from "react-router-dom";
import { Badge, Button, Card } from "../components/ui";
import { Icon } from "../components/icons";
import { useAuth } from "../lib/auth";
import { titleCase } from "../lib/format";

const LINKS = [
  { to: "/sources", label: "Job sources", description: "Connect boards, aggregators, and RSS feeds.", icon: "sources" },
  { to: "/team", label: "Team", description: "Manage teammates and access.", icon: "users", adminOnly: true },
  { to: "/audit", label: "Activity", description: "Review the workspace audit trail.", icon: "audit" },
  { to: "/settings", label: "Settings", description: "Profile, workspace, and password.", icon: "settings" }
];

export default function MorePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const links = LINKS.filter((item) => !item.adminOnly || user?.role === "admin");

  async function handleSignOut() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Workspace</p>
          <h2>More</h2>
          <p className="page-subtitle">Manage sources, your team, activity, and account settings.</p>
        </div>
      </header>

      <Card>
        <div className="profile-summary">
          <span className="avatar large">{user?.full_name?.slice(0, 1).toUpperCase()}</span>
          <div>
            <strong>{user?.full_name}</strong>
            <span className="muted">{user?.email}</span>
            <div className="badge-stack">
              <Badge tone="info">{titleCase(user?.role)}</Badge>
              <Badge tone="neutral">{user?.organization?.name}</Badge>
            </div>
          </div>
        </div>
      </Card>

      <Card padded={false}>
        <ul className="more-list">
          {links.map((item) => (
            <li key={item.to}>
              <Link to={item.to} className="more-link">
                <span className="more-icon">
                  <Icon name={item.icon} size={20} />
                </span>
                <span>
                  <strong>{item.label}</strong>
                  <span className="muted small">{item.description}</span>
                </span>
                <Icon name="chevron" size={18} />
              </Link>
            </li>
          ))}
        </ul>
      </Card>

      <Button variant="secondary" onClick={handleSignOut}>
        <Icon name="logout" size={17} /> Sign out
      </Button>
    </div>
  );
}
