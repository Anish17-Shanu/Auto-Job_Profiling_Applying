import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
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
  Textarea,
  useToast
} from "../components/ui";
import { Icon } from "../components/icons";
import { candidates as candidatesApi, download } from "../lib/api";
import { formatDate, splitCsv } from "../lib/format";
import { readStored, writeStored } from "../lib/hooks";

const EMPTY_FORM = {
  full_name: "",
  email: "",
  phone: "",
  location: "",
  headline: "",
  years_experience: 0,
  target_role: "",
  remote_preference: "any",
  preferred_locations: "",
  skills: "",
  summary: "",
  resume_text: "",
  work_authorization: "",
  salary_expectation: "",
  linkedin: "",
  github: ""
};

function toForm(candidate) {
  return {
    full_name: candidate.full_name || "",
    email: candidate.email || "",
    phone: candidate.phone || "",
    location: candidate.location || "",
    headline: candidate.headline || "",
    years_experience: candidate.years_experience ?? 0,
    target_role: candidate.target_role || "",
    remote_preference: candidate.remote_preference || "any",
    preferred_locations: (candidate.preferred_locations || []).join(", "),
    skills: (candidate.skills || []).join(", "),
    summary: candidate.summary || "",
    resume_text: candidate.resume_text || "",
    work_authorization: candidate.work_authorization || "",
    salary_expectation: candidate.salary_expectation || "",
    linkedin: candidate.links?.linkedin || "",
    github: candidate.links?.github || ""
  };
}

export default function CandidatesPage() {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const [items, setItems] = useState([]);
  const [query, setQuery] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeId, setActiveId] = useState(readStored("autojob_candidate", ""));
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [uploadingId, setUploadingId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await candidatesApi.list({ query: query.trim() || undefined, include_archived: includeArchived || undefined, page_size: 100 });
      setItems(data.items);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [query, includeArchived]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  }

  function openEdit(candidate) {
    setEditing(candidate);
    setForm(toForm(candidate));
    setFormOpen(true);
  }

  function update(field) {
    return (event) => setForm((current) => ({ ...current, [field]: event.target.value }));
  }

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const payload = {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || null,
        location: form.location.trim() || null,
        headline: form.headline.trim() || null,
        years_experience: Number(form.years_experience) || 0,
        target_role: form.target_role.trim(),
        remote_preference: form.remote_preference,
        preferred_locations: splitCsv(form.preferred_locations),
        skills: splitCsv(form.skills),
        summary: form.summary.trim(),
        resume_text: form.resume_text,
        work_authorization: form.work_authorization.trim() || null,
        salary_expectation: form.salary_expectation.trim() || null,
        links: {
          ...(form.linkedin.trim() ? { linkedin: form.linkedin.trim() } : {}),
          ...(form.github.trim() ? { github: form.github.trim() } : {})
        }
      };
      if (editing) {
        await candidatesApi.update(editing.id, payload);
        success("Candidate profile updated.");
      } else {
        const created = await candidatesApi.create(payload);
        success("Candidate profile created.");
        setActiveId(String(created.id));
        writeStored("autojob_candidate", String(created.id));
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      toastError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function uploadResume(candidate, file) {
    if (!file) return;
    setUploadingId(candidate.id);
    try {
      const data = await candidatesApi.uploadResume(candidate.id, file);
      const parsed = data.parsed || {};
      const bits = [];
      if (parsed.skills?.length) bits.push(`${parsed.skills.length} skills detected`);
      if (parsed.years_experience) bits.push(`${parsed.years_experience} years inferred`);
      success(`Resume uploaded${bits.length ? ` — ${bits.join(", ")}` : ""}.`);
      await load();
    } catch (err) {
      toastError(err.message);
    } finally {
      setUploadingId(null);
    }
  }

  async function removeResume(candidate) {
    try {
      await candidatesApi.removeResume(candidate.id);
      success("Original resume file removed.");
      await load();
    } catch (err) {
      toastError(err.message);
    }
  }

  async function toggleArchive(candidate) {
    try {
      await candidatesApi.update(candidate.id, { is_archived: !candidate.is_archived });
      success(candidate.is_archived ? "Candidate restored." : "Candidate archived.");
      await load();
    } catch (err) {
      toastError(err.message);
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    try {
      await candidatesApi.remove(deleteTarget.id);
      if (String(deleteTarget.id) === activeId) {
        setActiveId("");
        writeStored("autojob_candidate", "");
      }
      setDeleteTarget(null);
      success("Candidate deleted.");
      await load();
    } catch (err) {
      toastError(err.message);
    }
  }

  function useForScoring(candidate) {
    setActiveId(String(candidate.id));
    writeStored("autojob_candidate", String(candidate.id));
    success(`${candidate.full_name} is now the default scoring candidate.`);
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Profile library</p>
          <h2>Candidates</h2>
          <p className="page-subtitle">
            Each profile holds the skills, experience, and base resume used for deterministic fit scoring and tailoring.
          </p>
        </div>
        <div className="page-actions">
          <Button onClick={openCreate}>
            <Icon name="plus" size={18} /> New candidate
          </Button>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      <Card padded={false}>
        <div className="toolbar">
          <div className="search-field">
            <Icon name="search" size={18} />
            <input
              className="search-input"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by name, role, or email"
              aria-label="Search candidates"
            />
          </div>
          <label className="switch">
            <input type="checkbox" checked={includeArchived} onChange={(event) => setIncludeArchived(event.target.checked)} />
            <span>Show archived</span>
          </label>
        </div>

        {loading && !items.length ? (
          <Spinner label="Loading candidates" />
        ) : items.length ? (
          <ul className="candidate-grid">
            {items.map((candidate) => (
              <li key={candidate.id} className={`candidate-card ${String(candidate.id) === activeId ? "active" : ""}`}>
                <div className="candidate-head">
                  <div>
                    <h3>{candidate.full_name}</h3>
                    <p>{candidate.headline || candidate.target_role}</p>
                  </div>
                  {String(candidate.id) === activeId ? <Badge tone="info">Scoring default</Badge> : null}
                  {candidate.is_archived ? <Badge tone="neutral">Archived</Badge> : null}
                </div>
                <dl className="candidate-facts">
                  <div>
                    <dt>Target</dt>
                    <dd>{candidate.target_role}</dd>
                  </div>
                  <div>
                    <dt>Experience</dt>
                    <dd>{candidate.years_experience} yrs</dd>
                  </div>
                  <div>
                    <dt>Location</dt>
                    <dd>{candidate.location || "—"}</dd>
                  </div>
                  <div>
                    <dt>Updated</dt>
                    <dd>{formatDate(candidate.updated_at)}</dd>
                  </div>
                </dl>
                {candidate.skills?.length ? (
                  <div className="skill-row">
                    {candidate.skills.slice(0, 8).map((skill) => (
                      <span key={skill} className="chip">{skill}</span>
                    ))}
                    {candidate.skills.length > 8 ? <span className="chip muted">+{candidate.skills.length - 8}</span> : null}
                  </div>
                ) : null}
                <div className="candidate-actions">
                  <Button size="sm" variant="secondary" onClick={() => openEdit(candidate)}>
                    Edit
                  </Button>
                  {String(candidate.id) !== activeId ? (
                    <Button size="sm" variant="ghost" onClick={() => useForScoring(candidate)}>
                      Use for scoring
                    </Button>
                  ) : null}
                  <label className="btn btn-ghost btn-sm file-button">
                    {uploadingId === candidate.id ? "Uploading…" : candidate.has_resume_file ? "Replace resume" : "Upload resume"}
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt,.md"
                      hidden
                      disabled={uploadingId === candidate.id}
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        event.target.value = "";
                        uploadResume(candidate, file);
                      }}
                    />
                  </label>
                  {candidate.has_resume_file ? (
                    <>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => download(`/candidates/${candidate.id}/resume/file`, `${candidate.full_name}-resume`)}
                      >
                        <Icon name="download" size={15} /> Original
                      </Button>
                      <button type="button" className="text-link small" onClick={() => removeResume(candidate)}>
                        Remove file
                      </button>
                    </>
                  ) : null}
                </div>
                <div className="candidate-foot">
                  <button type="button" className="text-link small" onClick={() => toggleArchive(candidate)}>
                    {candidate.is_archived ? "Restore" : "Archive"}
                  </button>
                  <button type="button" className="text-link small danger" onClick={() => setDeleteTarget(candidate)}>
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <Empty
            title={query ? "No candidates match that search" : "No candidates yet"}
            description="Create a candidate profile, then import jobs and score them."
            action={
              <Button size="sm" onClick={openCreate}>
                New candidate
              </Button>
            }
          />
        )}
      </Card>

      <Modal
        open={formOpen}
        title={editing ? `Edit ${editing.full_name}` : "New candidate profile"}
        onClose={() => setFormOpen(false)}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="candidate-form" loading={saving}>
              {editing ? "Save changes" : "Create candidate"}
            </Button>
          </>
        }
      >
        <form id="candidate-form" className="form-grid" onSubmit={save}>
          <Field label="Full name">
            <Input value={form.full_name} onChange={update("full_name")} minLength={2} maxLength={120} required />
          </Field>
          <Field label="Email">
            <Input type="email" value={form.email} onChange={update("email")} required />
          </Field>
          <Field label="Target role">
            <Input value={form.target_role} onChange={update("target_role")} placeholder="Backend Engineer" minLength={2} required />
          </Field>
          <Field label="Years of experience">
            <Input type="number" min="0" max="60" value={form.years_experience} onChange={update("years_experience")} />
          </Field>
          <Field label="Phone">
            <Input value={form.phone} onChange={update("phone")} autoComplete="tel" />
          </Field>
          <Field label="Location">
            <Input value={form.location} onChange={update("location")} placeholder="City, Country" />
          </Field>
          <Field label="Headline">
            <Input value={form.headline} onChange={update("headline")} placeholder="Backend engineer focused on APIs" />
          </Field>
          <Field label="Remote preference">
            <Select value={form.remote_preference} onChange={update("remote_preference")}>
              <option value="any">Any</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">On-site</option>
            </Select>
          </Field>
          <Field label="Preferred locations" hint="Comma separated">
            <Input value={form.preferred_locations} onChange={update("preferred_locations")} placeholder="Bengaluru, Remote" />
          </Field>
          <Field label="Skills" hint="Comma separated; matched against the skill taxonomy">
            <Input value={form.skills} onChange={update("skills")} placeholder="Python, FastAPI, SQL, Docker" />
          </Field>
          <Field label="Work authorization">
            <Input value={form.work_authorization} onChange={update("work_authorization")} placeholder="Authorized to work in…" />
          </Field>
          <Field label="Salary expectation">
            <Input value={form.salary_expectation} onChange={update("salary_expectation")} />
          </Field>
          <Field label="LinkedIn" className="span-2">
            <Input type="url" value={form.linkedin} onChange={update("linkedin")} placeholder="https://linkedin.com/in/…" />
          </Field>
          <Field label="GitHub" className="span-2">
            <Input type="url" value={form.github} onChange={update("github")} placeholder="https://github.com/…" />
          </Field>
          <Field label="Professional summary" className="span-2">
            <Textarea rows={4} value={form.summary} onChange={update("summary")} minLength={10} maxLength={5000} required />
          </Field>
          <Field
            label="Base resume text"
            hint="Paste the plain text of your resume. Tailoring reorders and re-emphasises these lines; it never invents experience."
            className="span-2"
          >
            <Textarea rows={10} value={form.resume_text} onChange={update("resume_text")} />
          </Field>
        </form>
      </Modal>

      <Modal
        open={Boolean(deleteTarget)}
        title="Delete candidate"
        onClose={() => setDeleteTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={confirmDelete}>
              Delete candidate
            </Button>
          </>
        }
      >
        <p>
          Permanently delete <strong>{deleteTarget?.full_name}</strong>, their matches, resumes, and application targets?
        </p>
      </Modal>
    </div>
  );
}
