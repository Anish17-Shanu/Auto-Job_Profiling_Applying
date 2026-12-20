import { useCallback, useEffect, useState } from "react";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorBanner,
  Field,
  Input,
  Modal,
  Select,
  Spinner,
  useToast
} from "../components/ui";
import { Icon } from "../components/icons";
import { users as usersApi } from "../lib/api";
import { formatDate, titleCase } from "../lib/format";
import { useAuth } from "../lib/auth";

const ROLES = ["admin", "recruiter", "hiring_manager"];

const EMPTY_FORM = { full_name: "", email: "", password: "", role: "recruiter" };

export default function TeamPage() {
  const { user: me } = useAuth();
  const { success, error: toastError } = useToast();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      setItems(await usersApi.list());
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await usersApi.create({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role
      });
      setForm(EMPTY_FORM);
      setFormOpen(false);
      success("Team member added.");
      await load(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function updateUser(target, payload) {
    setBusy(`${target.id}`);
    try {
      await usersApi.update(target.id, payload);
      success("Team member updated.");
      await load(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Workspace</p>
          <h2>Team</h2>
          <p className="page-subtitle">
            Everyone in this workspace shares jobs, candidates, matches, and applications. Administrators manage access.
          </p>
        </div>
        <div className="page-actions">
          <Button onClick={() => setFormOpen(true)}>
            <Icon name="plus" size={18} /> Add member
          </Button>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      {loading && !items.length ? (
        <Spinner label="Loading team" />
      ) : items.length ? (
        <Card padded={false}>
          <ul className="team-list">
            {items.map((member) => {
              const isSelf = member.id === me?.id;
              return (
                <li key={member.id} className={`team-row ${member.is_active ? "" : "inactive"}`}>
                  <div className="team-identity">
                    <span className="avatar">{member.full_name.slice(0, 1).toUpperCase()}</span>
                    <div>
                      <strong>
                        {member.full_name}
                        {isSelf ? <span className="muted small"> · you</span> : null}
                      </strong>
                      <span className="muted">{member.email}</span>
                    </div>
                  </div>
                  <div className="team-controls">
                    <Select
                      value={member.role}
                      onChange={(event) => updateUser(member, { role: event.target.value })}
                      disabled={busy === `${member.id}` || (isSelf && member.role === "admin")}
                      aria-label={`Role for ${member.full_name}`}
                    >
                      {ROLES.map((role) => (
                        <option key={role} value={role}>
                          {titleCase(role)}
                        </option>
                      ))}
                    </Select>
                    <Badge tone={member.is_active ? "success" : "neutral"}>{member.is_active ? "Active" : "Disabled"}</Badge>
                    <span className="muted small">Joined {formatDate(member.created_at)}</span>
                    <Button
                      size="sm"
                      variant={member.is_active ? "ghost" : "secondary"}
                      disabled={isSelf || busy === `${member.id}`}
                      onClick={() => updateUser(member, { is_active: !member.is_active })}
                    >
                      {member.is_active ? "Disable" : "Enable"}
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      ) : (
        <Card>
          <Empty title="No team members found" description="Invite a recruiter or hiring manager to collaborate." />
        </Card>
      )}

      <Modal
        open={formOpen}
        title="Add team member"
        onClose={() => setFormOpen(false)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="team-form" loading={saving}>
              Add member
            </Button>
          </>
        }
      >
        <form id="team-form" className="form-grid" onSubmit={save}>
          <Field label="Full name" className="span-2">
            <Input
              value={form.full_name}
              onChange={(event) => setForm({ ...form, full_name: event.target.value })}
              minLength={2}
              maxLength={120}
              autoComplete="name"
              required
            />
          </Field>
          <Field label="Email" className="span-2">
            <Input
              type="email"
              value={form.email}
              onChange={(event) => setForm({ ...form, email: event.target.value })}
              autoComplete="email"
              required
            />
          </Field>
          <Field label="Temporary password" hint="At least 10 characters with upper, lower, and a number." className="span-2">
            <Input
              type="password"
              value={form.password}
              onChange={(event) => setForm({ ...form, password: event.target.value })}
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              required
            />
          </Field>
          <Field label="Role" className="span-2">
            <Select value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value })}>
              {ROLES.map((role) => (
                <option key={role} value={role}>
                  {titleCase(role)}
                </option>
              ))}
            </Select>
          </Field>
        </form>
      </Modal>
    </div>
  );
}
