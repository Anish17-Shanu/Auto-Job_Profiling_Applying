import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Button, Card, ErrorBanner, Field, Input, KeyValue, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { auth } from "../lib/api";
import { formatDate, titleCase } from "../lib/format";
import { useAuth } from "../lib/auth";

export default function SettingsPage() {
  const { user, logout, refreshUser } = useAuth();
  const navigate = useNavigate();
  const { success } = useToast();
  const [profile, setProfile] = useState({ full_name: "", organization_name: "", industry: "" });
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [passwords, setPasswords] = useState({ current_password: "", new_password: "", confirm: "" });
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordError, setPasswordError] = useState("");

  useEffect(() => {
    if (!user) return;
    setProfile({
      full_name: user.full_name || "",
      organization_name: user.organization?.name || "",
      industry: user.organization?.industry || ""
    });
  }, [user]);

  async function saveProfile(event) {
    event.preventDefault();
    setProfileSaving(true);
    setProfileError("");
    try {
      await auth.updateProfile(profile);
      await refreshUser();
      success("Workspace profile updated.");
    } catch (err) {
      setProfileError(err.message);
    } finally {
      setProfileSaving(false);
    }
  }

  async function savePassword(event) {
    event.preventDefault();
    setPasswordError("");
    if (passwords.new_password !== passwords.confirm) {
      setPasswordError("The new passwords do not match.");
      return;
    }
    setPasswordSaving(true);
    try {
      await auth.changePassword({
        current_password: passwords.current_password,
        new_password: passwords.new_password
      });
      await logout();
      success("Password updated. Sign in again.");
      navigate("/login", { replace: true });
    } catch (err) {
      setPasswordError(err.message);
    } finally {
      setPasswordSaving(false);
    }
  }

  async function handleSignOut() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Account</p>
          <h2>Settings</h2>
          <p className="page-subtitle">Manage your profile, workspace details, and password.</p>
        </div>
      </header>

      <div className="split-grid">
        <Card title="Workspace profile" description="Shown to everyone in your organization.">
          <form className="form-grid" onSubmit={saveProfile}>
            <ErrorBanner message={profileError} onDismiss={() => setProfileError("")} />
            <Field label="Your name" className="span-2">
              <Input
                value={profile.full_name}
                onChange={(event) => setProfile({ ...profile, full_name: event.target.value })}
                minLength={2}
                maxLength={120}
                required
              />
            </Field>
            <Field label="Organization name" className="span-2">
              <Input
                value={profile.organization_name}
                onChange={(event) => setProfile({ ...profile, organization_name: event.target.value })}
                minLength={2}
                maxLength={200}
                required
              />
            </Field>
            <Field label="Industry" className="span-2">
              <Input
                value={profile.industry}
                onChange={(event) => setProfile({ ...profile, industry: event.target.value })}
                minLength={2}
                maxLength={120}
                required
              />
            </Field>
            <div className="span-2">
              <Button type="submit" loading={profileSaving}>
                Save profile
              </Button>
            </div>
          </form>
        </Card>

        <Card title="Account" description="Your sign-in identity and role.">
          <div className="kv-list">
            <KeyValue label="Email">
              <span className="mono">{user?.email}</span>
            </KeyValue>
            <KeyValue label="Role">
              <Badge tone="info">{titleCase(user?.role)}</Badge>
            </KeyValue>
            <KeyValue label="Organization">
              {user?.organization?.name} <span className="muted small">({user?.organization?.slug})</span>
            </KeyValue>
            <KeyValue label="Member since">{formatDate(user?.created_at)}</KeyValue>
          </div>
          <div className="account-actions">
            <Button variant="secondary" onClick={handleSignOut}>
              <Icon name="logout" size={17} /> Sign out
            </Button>
          </div>
        </Card>
      </div>

      <Card title="Change password" description="You will be signed out and asked to sign in again.">
        <form className="form-grid" onSubmit={savePassword}>
          <ErrorBanner message={passwordError} onDismiss={() => setPasswordError("")} />
          <Field label="Current password" className="span-2">
            <Input
              type="password"
              value={passwords.current_password}
              onChange={(event) => setPasswords({ ...passwords, current_password: event.target.value })}
              autoComplete="current-password"
              required
            />
          </Field>
          <Field label="New password" hint="At least 10 characters with upper, lower, and a number." className="span-2">
            <Input
              type="password"
              value={passwords.new_password}
              onChange={(event) => setPasswords({ ...passwords, new_password: event.target.value })}
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              required
            />
          </Field>
          <Field label="Confirm new password" className="span-2">
            <Input
              type="password"
              value={passwords.confirm}
              onChange={(event) => setPasswords({ ...passwords, confirm: event.target.value })}
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              required
            />
          </Field>
          <div className="span-2">
            <Button type="submit" loading={passwordSaving}>
              Update password
            </Button>
          </div>
        </form>
      </Card>

      <Card title="About this build" description="AutoJob runs entirely on your infrastructure.">
        <ul className="plain-list">
          <li>Deterministic matching and tailoring — no LLM or external AI service is called.</li>
          <li>Credentials are encrypted at rest; application packets and resumes stay in your storage.</li>
          <li>Automatic submissions use documented provider APIs or the posting's published application email; other sites use assisted apply with a downloadable packet.</li>
        </ul>
      </Card>
    </div>
  );
}
