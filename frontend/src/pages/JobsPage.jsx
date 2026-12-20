import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorBanner,
  Field,
  Input,
  Modal,
  Pagination,
  ScoreBadge,
  Select,
  Spinner,
  useToast
} from "../components/ui";
import { Icon } from "../components/icons";
import { candidates as candidatesApi, jobs as jobsApi, matches as matchesApi } from "../lib/api";
import { formatDate, scoreTone, statusTone } from "../lib/format";
import { readStored, writeStored } from "../lib/hooks";

const PAGE_SIZE = 12;

export default function JobsPage() {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const [candidates, setCandidates] = useState([]);
  const [candidateId, setCandidateId] = useState(readStored("autojob_candidate", ""));
  const [providerOptions, setProviderOptions] = useState([]);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [provider, setProvider] = useState("");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [sort, setSort] = useState("recent");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState({ items: [], total: 0, pages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState([]);
  const [busy, setBusy] = useState("");
  const [importUrl, setImportUrl] = useState("");
  const [importLabel, setImportLabel] = useState("");
  const [importing, setImporting] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [manualBusy, setManualBusy] = useState(false);
  const [manualForm, setManualForm] = useState({
    title: "",
    company: "",
    location: "",
    employment_type: "Full-time",
    apply_url: "",
    description: "",
    is_remote: false
  });
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [expanded, setExpanded] = useState(null);
  const firstLoad = useRef(true);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 350);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    candidatesApi
      .list({ page_size: 100 })
      .then((data) => {
        setCandidates(data.items);
        if (!candidateId && data.items.length) {
          setCandidateId(String(data.items[0].id));
          writeStored("autojob_candidate", String(data.items[0].id));
        }
      })
      .catch(() => {});
    jobsApi.providers().then(setProviderOptions).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadJobs = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true);
      try {
        const data = await jobsApi.search({
          query: debouncedQuery || undefined,
          provider: provider || undefined,
          remote_only: remoteOnly || undefined,
          sort,
          candidate_id: candidateId || undefined,
          page,
          page_size: PAGE_SIZE
        });
        setResult(data);
        setError("");
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
        firstLoad.current = false;
      }
    },
    [debouncedQuery, provider, remoteOnly, sort, candidateId, page]
  );

  useEffect(() => {
    loadJobs();
  }, [loadJobs]);

  function chooseCandidate(value) {
    setCandidateId(value);
    writeStored("autojob_candidate", value);
    setPage(1);
  }

  function toggleJob(id) {
    setSelected((items) => (items.includes(id) ? items.filter((item) => item !== id) : [...items, id]));
  }

  async function handleImport(event) {
    event.preventDefault();
    setImporting(true);
    try {
      const data = await jobsApi.importUrl({ url: importUrl.trim(), label: importLabel.trim() || undefined });
      success(data.deduplicated ? "That job was already imported — refreshed instead." : "Job imported.");
      setImportUrl("");
      setImportLabel("");
      await loadJobs(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setImporting(false);
    }
  }

  async function handleManual(event) {
    event.preventDefault();
    setManualBusy(true);
    try {
      const data = await jobsApi.createManual({
        title: manualForm.title.trim(),
        company: manualForm.company.trim(),
        location: manualForm.location.trim() || null,
        employment_type: manualForm.employment_type.trim() || null,
        apply_url: manualForm.apply_url.trim() || null,
        description: manualForm.description,
        is_remote: manualForm.is_remote
      });
      success(data.deduplicated ? "That job already existed — refreshed instead." : "Job added. You can score it now.");
      setManualOpen(false);
      setManualForm({
        title: "",
        company: "",
        location: "",
        employment_type: "Full-time",
        apply_url: "",
        description: "",
        is_remote: false
      });
      await loadJobs(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setManualBusy(false);
    }
  }

  async function handleGenerate() {
    if (!candidateId || !selected.length) return;
    setBusy("generate");
    try {
      const resultMatches = await matchesApi.generate({
        candidate_profile_id: Number(candidateId),
        external_job_ids: selected,
        tailor_limit: Math.min(selected.length, 6)
      });
      success(`Scored ${resultMatches.length} job${resultMatches.length === 1 ? "" : "s"} and tailored the top matches.`);
      setSelected([]);
      navigate("/matches");
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function toggleStatus(job) {
    setBusy(`status-${job.id}`);
    try {
      await jobsApi.setStatus(job.id, job.status === "active" ? "closed" : "active");
      success(job.status === "active" ? "Job marked closed." : "Job reopened.");
      await loadJobs(true);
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
      await jobsApi.remove(deleteTarget.id);
      setDeleteTarget(null);
      setSelected((items) => items.filter((id) => id !== deleteTarget.id));
      success("Job removed.");
      await loadJobs(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  const allOnPageSelected = useMemo(
    () => result.items.length > 0 && result.items.every((job) => selected.includes(job.id)),
    [result.items, selected]
  );

  function toggleAll() {
    setSelected((current) => {
      if (allOnPageSelected) {
        return current.filter((id) => !result.items.some((job) => job.id === id));
      }
      const merged = new Set(current);
      result.items.forEach((job) => merged.add(job.id));
      return [...merged];
    });
  }

  function syncSources() {
    const sourcesApi = jobsApi;
    return sourcesApi;
  }
  void syncSources;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Job intake</p>
          <h2>Imported roles</h2>
          <p className="page-subtitle">
            Search what you have imported, score selected roles against a candidate, or import any public job URL.
          </p>
        </div>
        <div className="page-actions">
          <Link to="/sources">
            <Button variant="secondary">
              <Icon name="sources" size={18} /> Sync sources
            </Button>
          </Link>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      <Card
        title="Import any job posting"
        description="Paste a public posting URL, or add one manually when a portal blocks automated fetching. No LLM involved."
        actions={
          <Button variant="secondary" size="sm" onClick={() => setManualOpen(true)}>
            <Icon name="clipboard" size={16} /> Paste a job
          </Button>
        }
      >
        <form className="inline-form" onSubmit={handleImport}>
          <Field label="Posting URL" className="grow">
            <Input
              type="url"
              value={importUrl}
              onChange={(event) => setImportUrl(event.target.value)}
              placeholder="https://boards.greenhouse.io/company/jobs/123456"
              required
            />
          </Field>
          <Field label="Label (optional)">
            <Input value={importLabel} onChange={(event) => setImportLabel(event.target.value)} placeholder="Referral" maxLength={180} />
          </Field>
          <Button type="submit" loading={importing}>
            <Icon name="upload" size={18} /> Import
          </Button>
        </form>
      </Card>

      <Card padded={false}>
        <div className="toolbar">
          <div className="search-field">
            <Icon name="search" size={18} />
            <input
              className="search-input"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(1);
              }}
              placeholder="Search title, company, or description"
              aria-label="Search jobs"
            />
          </div>
          <Select
            value={provider}
            onChange={(event) => {
              setProvider(event.target.value);
              setPage(1);
            }}
            aria-label="Filter by provider"
          >
            <option value="">All providers</option>
            {providerOptions.map((item) => (
              <option key={item.provider} value={item.provider}>
                {item.provider} ({item.count})
              </option>
            ))}
          </Select>
          <Select value={sort} onChange={(event) => setSort(event.target.value)} aria-label="Sort jobs">
            <option value="recent">Newest first</option>
            <option value="score">Best fit</option>
            <option value="title">Title A–Z</option>
            <option value="company">Company A–Z</option>
          </Select>
          <Select value={candidateId} onChange={(event) => chooseCandidate(event.target.value)} aria-label="Scoring candidate">
            <option value="">No candidate score</option>
            {candidates.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                Score for {candidate.full_name}
              </option>
            ))}
          </Select>
          <label className="switch">
            <input
              type="checkbox"
              checked={remoteOnly}
              onChange={(event) => {
                setRemoteOnly(event.target.checked);
                setPage(1);
              }}
            />
            <span>Remote only</span>
          </label>
        </div>

        <div className="bulk-bar">
          <label className="check">
            <input type="checkbox" checked={allOnPageSelected} onChange={toggleAll} />
            <span>Select page</span>
          </label>
          <span className="muted">{selected.length} selected</span>
          <div className="bulk-actions">
            <Button size="sm" onClick={handleGenerate} disabled={!selected.length || !candidateId} loading={busy === "generate"}>
              <Icon name="matches" size={17} /> Score & tailor
            </Button>
          </div>
        </div>

        {loading && !result.items.length ? (
          <Spinner label="Loading jobs" />
        ) : result.items.length ? (
          <>
            <ul className="job-grid">
              {result.items.map((job) => {
                const applyUrl = job.apply_url || "";
                const isOpen = expanded === job.id;
                return (
                  <li key={job.id} className={`job-card ${selected.includes(job.id) ? "selected" : ""}`}>
                    <div className="job-select-row">
                      <label className="check">
                        <input type="checkbox" checked={selected.includes(job.id)} onChange={() => toggleJob(job.id)} />
                        <span className="sr-only">Select {job.title}</span>
                      </label>
                      <div className="job-badges">
                        <Badge status={job.status} />
                        {job.is_remote ? <Badge tone="info">Remote</Badge> : null}
                        {job.score !== null && job.score !== undefined ? <ScoreBadge score={job.score} /> : null}
                      </div>
                    </div>
                    <h3 className="job-title">{job.title}</h3>
                    <p className="job-company">{job.company}</p>
                    <p className="job-meta">
                      {job.location} · {job.employment_type}
                    </p>
                    <p className="job-snippet">{job.description_snippet}</p>
                    {isOpen ? (
                      <div className="job-detail">
                        <p className="muted small">
                          Source: {job.source_label} · Posted: {formatDate(job.posted_at)} · Provider: {job.provider}
                        </p>
                        {job.required_skills?.length ? (
                          <div className="skill-row">
                            {job.required_skills.slice(0, 10).map((skill) => (
                              <span key={skill} className="chip">{skill}</span>
                            ))}
                          </div>
                        ) : null}
                        {job.score_breakdown?.components?.length ? (
                          <ul className="breakdown">
                            {job.score_breakdown.components.map((component) => (
                              <li key={component.name}>
                                <span>{component.name.replace(/_/g, " ")}</span>
                                <span className="mono">{Math.round(component.ratio_pct)}%</span>
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    ) : null}
                    <div className="job-actions">
                      <button type="button" className="text-link" onClick={() => setExpanded(isOpen ? null : job.id)}>
                        {isOpen ? "Less" : "Details"}
                      </button>
                      {applyUrl ? (
                        <a className="text-link" href={applyUrl} target="_blank" rel="noreferrer noopener">
                          Original <Icon name="external" size={14} />
                        </a>
                      ) : null}
                      <button type="button" className="text-link" onClick={() => toggleStatus(job)} disabled={busy === `status-${job.id}`}>
                        {job.status === "active" ? "Close" : "Reopen"}
                      </button>
                      <button type="button" className="text-link danger" onClick={() => setDeleteTarget(job)}>
                        Delete
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
            <Pagination page={page} pages={result.pages} total={result.total} onChange={setPage} />
          </>
        ) : (
          <Empty
            title={query || provider || remoteOnly ? "No jobs match those filters" : "No jobs imported yet"}
            description={
              query || provider || remoteOnly
                ? "Clear the filters or try a broader search."
                : "Connect a job source, paste a posting URL, or add one manually to get started."
            }
            action={
              <Link to="/sources">
                <Button size="sm">Open sources</Button>
              </Link>
            }
          />
        )}
      </Card>

      <Modal
        open={manualOpen}
        title="Paste a job posting"
        onClose={() => setManualOpen(false)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setManualOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="manual-job-form" loading={manualBusy}>
              Add job
            </Button>
          </>
        }
      >
        <form id="manual-job-form" className="form-stack" onSubmit={handleManual}>
          <Field label="Job title">
            <Input
              value={manualForm.title}
              onChange={(event) => setManualForm({ ...manualForm, title: event.target.value })}
              placeholder="Backend Engineer"
              minLength={2}
              maxLength={200}
              required
            />
          </Field>
          <Field label="Company">
            <Input
              value={manualForm.company}
              onChange={(event) => setManualForm({ ...manualForm, company: event.target.value })}
              placeholder="Acme"
              maxLength={200}
              required
            />
          </Field>
          <div className="form-grid">
            <Field label="Location">
              <Input
                value={manualForm.location}
                onChange={(event) => setManualForm({ ...manualForm, location: event.target.value })}
                placeholder="Bengaluru, India"
                maxLength={200}
              />
            </Field>
            <Field label="Employment type">
              <Input
                value={manualForm.employment_type}
                onChange={(event) => setManualForm({ ...manualForm, employment_type: event.target.value })}
                placeholder="Full-time"
                maxLength={80}
              />
            </Field>
          </div>
          <Field label="Posting URL">
            <Input
              type="url"
              value={manualForm.apply_url}
              onChange={(event) => setManualForm({ ...manualForm, apply_url: event.target.value })}
              placeholder="https://www.naukri.com/job-listings-..."
              maxLength={2000}
            />
          </Field>
          <Field label="Description" hint="Paste the posting text, including any application email.">
            <textarea
              className="input textarea"
              value={manualForm.description}
              onChange={(event) => setManualForm({ ...manualForm, description: event.target.value })}
              rows={8}
              maxLength={50000}
              required
            />
          </Field>
          <label className="check">
            <input
              type="checkbox"
              checked={manualForm.is_remote}
              onChange={(event) => setManualForm({ ...manualForm, is_remote: event.target.checked })}
            />
            <span>Remote role</span>
          </label>
        </form>
      </Modal>

      <Modal
        open={Boolean(deleteTarget)}
        title="Delete job"
        onClose={() => setDeleteTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={confirmDelete} loading={busy === `delete-${deleteTarget?.id}`}>
              Delete job
            </Button>
          </>
        }
      >
        <p>
          Delete <strong>{deleteTarget?.title}</strong> at {deleteTarget?.company}? Related matches and applications will be
          removed too.
        </p>
      </Modal>
    </div>
  );
}
