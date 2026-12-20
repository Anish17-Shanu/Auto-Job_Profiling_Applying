import { useCallback, useEffect, useMemo, useState } from "react";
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
import { sources as sourcesApi } from "../lib/api";
import { formatDateTime, relativeTime, statusTone } from "../lib/format";
import { usePolling } from "../lib/hooks";

const EMPTY_FORM = {
  provider: "greenhouse",
  label: "",
  config: {},
  credentials: {},
  sync_interval_minutes: "360"
};

const INTERVALS = [
  ["60", "Every hour"],
  ["180", "Every 3 hours"],
  ["360", "Every 6 hours"],
  ["720", "Every 12 hours"],
  ["1440", "Every day"]
];

function descriptorDefaults(descriptor) {
  const config = {};
  (descriptor?.config_fields || []).forEach((field) => {
    if (field.default !== null && field.default !== undefined) {
      config[field.name] = String(field.default);
    }
  });
  const credentials = {};
  (descriptor?.credential_fields || []).forEach((field) => {
    credentials[field.name] = "";
  });
  return { config, credentials };
}

function syncTone(status) {
  if (!status) return "neutral";
  if (status === "success" || status === "queued" || status === "running") return statusTone(status);
  if (status === "failed") return "danger";
  return "neutral";
}

export default function SourcesPage() {
  const { success, error: toastError } = useToast();
  const [descriptors, setDescriptors] = useState([]);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState("");
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [previewState, setPreviewState] = useState(null);

  const loadSources = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      setItems(await sourcesApi.list());
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    sourcesApi.providers().then(setDescriptors).catch((err) => setError(err.message));
  }, []);
  useEffect(() => {
    loadSources();
  }, [loadSources]);
  usePolling(() => loadSources(true), 15000);

  const descriptorMap = useMemo(() => Object.fromEntries(descriptors.map((item) => [item.provider, item])), [descriptors]);
  const activeDescriptor = descriptorMap[form.provider];

  function openCreate() {
    const first = descriptors[0];
    if (!first) return;
    const defaults = descriptorDefaults(first);
    setEditing(null);
    setForm({ ...EMPTY_FORM, provider: first.provider, label: first.label, ...defaults });
    setFormOpen(true);
  }

  function openEdit(source) {
    const descriptor = descriptorMap[source.provider];
    const credentials = {};
    (descriptor?.credential_fields || []).forEach((field) => {
      credentials[field.name] = "";
    });
    setEditing(source);
    setForm({
      provider: source.provider,
      label: source.label,
      config: Object.fromEntries(Object.entries(source.config || {}).map(([key, value]) => [key, String(value)])),
      credentials,
      sync_interval_minutes: String(source.sync_interval_minutes || 360)
    });
    setFormOpen(true);
  }

  function chooseProvider(provider) {
    const descriptor = descriptorMap[provider];
    const defaults = descriptorDefaults(descriptor);
    setForm((current) => ({ ...current, provider, label: descriptor?.label || provider, ...defaults }));
  }

  function setConfig(name) {
    return (event) => setForm((current) => ({ ...current, config: { ...current.config, [name]: event.target.value } }));
  }

  function setCredential(name) {
    return (event) => setForm((current) => ({ ...current, credentials: { ...current.credentials, [name]: event.target.value } }));
  }

  function renderField(field, value, onChange, secretHint = false) {
    if (field.type === "select" && field.options?.length) {
      return (
        <Select value={value ?? ""} onChange={onChange} required={field.required}>
          <option value="">Select {field.label.toLowerCase()}</option>
          {field.options.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </Select>
      );
    }
    return (
      <Input
        type={field.type === "password" ? "password" : field.type === "number" ? "number" : "text"}
        value={value ?? ""}
        onChange={onChange}
        placeholder={secretHint && editing ? "Leave blank to keep stored value" : field.placeholder || ""}
        required={field.required && !(secretHint && editing)}
        autoComplete={field.secret ? "new-password" : "off"}
      />
    );
  }

  async function save(event) {
    event.preventDefault();
    if (!activeDescriptor) return;
    setSaving(true);
    try {
      const config = {};
      (activeDescriptor.config_fields || []).forEach((field) => {
        const value = form.config[field.name];
        if (value !== undefined && value !== "") config[field.name] = value;
      });
      const credentials = {};
      (activeDescriptor.credential_fields || []).forEach((field) => {
        const value = form.credentials[field.name];
        if (value) credentials[field.name] = value;
      });
      if (editing) {
        await sourcesApi.update(editing.id, {
          label: form.label.trim(),
          config,
          credentials,
          sync_interval_minutes: Number(form.sync_interval_minutes)
        });
        success("Source updated.");
      } else {
        await sourcesApi.create({
          provider: form.provider,
          label: form.label.trim(),
          config,
          credentials,
          sync_interval_minutes: Number(form.sync_interval_minutes)
        });
        success("Source connected.");
      }
      setFormOpen(false);
      await loadSources(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleSync(source) {
    setBusy(`sync-${source.id}`);
    try {
      const result = await sourcesApi.sync(source.id);
      success(result.queued ? "Sync queued. Jobs will appear shortly." : "Sync requested.");
      await loadSources(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handlePreview(source) {
    setBusy(`preview-${source.id}`);
    setPreviewState({ source, loading: true });
    try {
      const result = await sourcesApi.preview(source.id);
      setPreviewState({ source, loading: false, result });
    } catch (err) {
      setPreviewState({ source, loading: false, error: err.message });
    } finally {
      setBusy("");
    }
  }

  async function toggleActive(source) {
    setBusy(`active-${source.id}`);
    try {
      await sourcesApi.update(source.id, { is_active: !source.is_active });
      success(source.is_active ? "Source paused." : "Source activated.");
      await loadSources(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setBusy(`delete-${deleteTarget.id}`);
    try {
      await sourcesApi.remove(deleteTarget.id);
      setDeleteTarget(null);
      success("Source removed. Imported jobs were kept.");
      await loadSources(true);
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
          <p className="eyebrow">Job intake</p>
          <h2>Job sources</h2>
          <p className="page-subtitle">
            Connect official job board APIs, aggregators, or RSS feeds. A background scheduler keeps every active source in
            sync — no scraping and no AI models.
          </p>
        </div>
        <div className="page-actions">
          <Button onClick={openCreate} disabled={!descriptors.length}>
            <Icon name="plus" size={18} /> Add source
          </Button>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      {loading && !items.length ? (
        <Spinner label="Loading sources" />
      ) : items.length ? (
        <div className="source-grid">
          {items.map((source) => {
            const descriptor = descriptorMap[source.provider];
            return (
              <Card key={source.id} className={`source-card ${source.is_active ? "" : "paused"}`}>
                <div className="source-head">
                  <div>
                    <h3>{source.label}</h3>
                    <p className="muted">{descriptor?.label || source.provider}</p>
                  </div>
                  <div className="badge-stack">
                    <Badge tone={source.is_active ? "success" : "neutral"}>{source.is_active ? "Active" : "Paused"}</Badge>
                    {source.supports_direct_apply ? <Badge tone="info">Direct apply</Badge> : null}
                    <Badge tone={source.has_credentials ? "success" : "neutral"}>{source.has_credentials ? "Credential stored" : "No credential"}</Badge>
                  </div>
                </div>

                <dl className="source-facts">
                  <div>
                    <dt>Last sync</dt>
                    <dd title={formatDateTime(source.last_synced_at)}>{source.last_synced_at ? relativeTime(source.last_synced_at) : "Never"}</dd>
                  </div>
                  <div>
                    <dt>Next sync</dt>
                    <dd title={formatDateTime(source.next_sync_at)}>{source.is_active ? relativeTime(source.next_sync_at) : "Paused"}</dd>
                  </div>
                  <div>
                    <dt>Interval</dt>
                    <dd>{Math.round(source.sync_interval_minutes / 60)}h</dd>
                  </div>
                  <div>
                    <dt>Status</dt>
                    <dd>
                      <Badge tone={syncTone(source.last_sync_status)}>{source.last_sync_status || "never"}</Badge>
                    </dd>
                  </div>
                </dl>

                {source.last_error ? <p className="inline-error">{source.last_error}</p> : null}

                <div className="source-actions">
                  <Button size="sm" loading={busy === `sync-${source.id}`} onClick={() => handleSync(source)}>
                    <Icon name="refresh" size={16} /> Sync now
                  </Button>
                  <Button size="sm" variant="secondary" loading={busy === `preview-${source.id}`} onClick={() => handlePreview(source)}>
                    Test connection
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => openEdit(source)}>
                    Edit
                  </Button>
                  <button type="button" className="text-link small" onClick={() => toggleActive(source)} disabled={busy === `active-${source.id}`}>
                    {source.is_active ? "Pause" : "Activate"}
                  </button>
                  <button type="button" className="text-link small danger" onClick={() => setDeleteTarget(source)}>
                    Remove
                  </button>
                </div>
              </Card>
            );
          })}
        </div>
      ) : (
        <Card>
          <Empty
            title="No sources connected"
            description="Connect a job board API, an aggregator, or an RSS feed to start importing jobs."
            action={
              <Button size="sm" onClick={openCreate} disabled={!descriptors.length}>
                Add source
              </Button>
            }
          />
        </Card>
      )}

      <Card title="Supported providers" description="Available adapters and what each one can do." padded={false}>
        <ul className="provider-list">
          {descriptors.map((item) => (
            <li key={item.provider}>
              <div>
                <strong>{item.label}</strong>
                <p className="muted small">{item.description}</p>
              </div>
              <div className="badge-stack">
                {item.supports_ingestion ? <Badge tone="success">Import</Badge> : null}
                {item.supports_direct_apply ? <Badge tone="info">Direct apply</Badge> : <Badge tone="neutral">Assisted apply</Badge>}
                {item.docs_url ? (
                  <a className="text-link small" href={item.docs_url} target="_blank" rel="noreferrer noopener">
                    Docs <Icon name="external" size={13} />
                  </a>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Modal
        open={formOpen}
        title={editing ? `Edit ${editing.label}` : "Connect a job source"}
        onClose={() => setFormOpen(false)}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="source-form" loading={saving}>
              {editing ? "Save changes" : "Connect source"}
            </Button>
          </>
        }
      >
        <form id="source-form" className="form-grid" onSubmit={save}>
          {!editing ? (
            <Field label="Provider" className="span-2">
              <Select value={form.provider} onChange={(event) => chooseProvider(event.target.value)}>
                {descriptors.map((item) => (
                  <option key={item.provider} value={item.provider}>
                    {item.label}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          <Field label="Source label" className="span-2">
            <Input value={form.label} onChange={(event) => setForm({ ...form, label: event.target.value })} minLength={2} maxLength={180} required />
          </Field>

          {(activeDescriptor?.config_fields || []).map((field) => (
            <Field key={field.name} label={field.label} hint={field.help || undefined} className="span-2">
              {renderField(field, form.config[field.name], setConfig(field.name))}
            </Field>
          ))}

          {(activeDescriptor?.credential_fields || []).map((field) => (
            <Field
              key={field.name}
              label={field.label}
              hint={editing ? "Stored credentials are never shown. Leave blank to keep them." : field.help || undefined}
              className="span-2"
            >
              {renderField(field, form.credentials[field.name], setCredential(field.name), true)}
            </Field>
          ))}

          <Field label="Sync interval" hint="The scheduler checks this source on this cadence." className="span-2">
            <Select
              value={form.sync_interval_minutes}
              onChange={(event) => setForm({ ...form, sync_interval_minutes: event.target.value })}
            >
              {INTERVALS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>

          {activeDescriptor?.notes ? <p className="muted small span-2">{activeDescriptor.notes}</p> : null}
        </form>
      </Modal>

      <Modal open={Boolean(previewState)} title="Connection test" onClose={() => setPreviewState(null)}>
        {previewState?.loading ? (
          <Spinner label="Fetching a sample of jobs" />
        ) : previewState?.error ? (
          <p className="inline-error">{previewState.error}</p>
        ) : (
          <div>
            <p className="muted">
              Fetched {previewState?.result?.count ?? 0} sample job{previewState?.result?.count === 1 ? "" : "s"} from{" "}
              {previewState?.source?.label}.
            </p>
            <ul className="row-list">
              {(previewState?.result?.sample || []).map((job, index) => (
                <li key={`${job.title}-${index}`} className="row-item">
                  <div className="row-main">
                    <strong>{job.title}</strong>
                    <span>
                      {job.company} · {job.location}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(deleteTarget)}
        title="Remove source"
        onClose={() => setDeleteTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" loading={busy === `delete-${deleteTarget?.id}`} onClick={confirmDelete}>
              Remove source
            </Button>
          </>
        }
      >
        <p>
          Remove <strong>{deleteTarget?.label}</strong>? Jobs already imported from this source are kept, but it will stop
          syncing.
        </p>
      </Modal>
    </div>
  );
}
