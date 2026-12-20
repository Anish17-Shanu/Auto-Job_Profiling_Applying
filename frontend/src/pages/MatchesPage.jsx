import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorBanner,
  Modal,
  Pagination,
  ProgressBar,
  ScoreBadge,
  Select,
  Spinner,
  useToast
} from "../components/ui";
import { Icon } from "../components/icons";
import { applications as applicationsApi, candidates as candidatesApi, download, matches as matchesApi } from "../lib/api";
import { formatDate, jobSubtitle, statusTone, titleCase } from "../lib/format";
import { readStored, writeStored } from "../lib/hooks";

const PAGE_SIZE = 10;

export default function MatchesPage() {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const [items, setItems] = useState([]);
  const [meta, setMeta] = useState({ total: 0, pages: 1, page: 1 });
  const [candidates, setCandidates] = useState([]);
  const [candidateId, setCandidateId] = useState(readStored("autojob_candidate", ""));
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [approval, setApproval] = useState("");
  const [minScore, setMinScore] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [expanded, setExpanded] = useState(null);
  const [preview, setPreview] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [selected, setSelected] = useState([]);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    candidatesApi
      .list({ page_size: 100 })
      .then((data) => setCandidates(data.items))
      .catch(() => {});
  }, []);

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true);
      try {
        const data = await matchesApi.list({
          query: debouncedQuery || undefined,
          approval_status: approval || undefined,
          min_score: minScore || undefined,
          candidate_id: candidateId || undefined,
          page,
          page_size: PAGE_SIZE
        });
        setItems(data.items);
        setMeta({ total: data.total, pages: data.pages, page: data.page });
        setError("");
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [debouncedQuery, approval, minScore, candidateId, page]
  );

  useEffect(() => {
    load();
  }, [load]);

  function chooseCandidate(value) {
    setCandidateId(value);
    writeStored("autojob_candidate", value);
    setPage(1);
    setSelected([]);
  }

  function toggleSelected(id) {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  async function handleApprove(match, approved) {
    setBusy(`approve-${match.id}`);
    try {
      await matchesApi.approve(match.id, approved);
      if (!approved) {
        setSelected((current) => current.filter((id) => id !== match.id));
      }
      success(approved ? "Resume approved." : "Approval revoked.");
      await load(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handleTailor(match) {
    setBusy(`tailor-${match.id}`);
    try {
      await matchesApi.tailor(match.id);
      success("Resume tailored for this role.");
      await load(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handleDownload(key, task) {
    setBusy(key);
    try {
      await task();
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handlePrepare(ids) {
    if (!ids.length) return;
    setBusy("prepare");
    try {
      const targets = await applicationsApi.prepare(ids);
      setSelected([]);
      success(`Prepared ${targets.length} application${targets.length === 1 ? "" : "s"}.`);
      navigate("/applications");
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
      await matchesApi.remove(deleteTarget.id);
      setDeleteTarget(null);
      setSelected((current) => current.filter((id) => id !== deleteTarget.id));
      success("Match deleted.");
      await load(true);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  const pageAllApprovedSelected = useMemo(() => {
    const approvedItems = items.filter((match) => match.approval_status === "approved");
    return approvedItems.length > 0 && approvedItems.every((match) => selected.includes(match.id));
  }, [items, selected]);

  function toggleAllApproved() {
    const approvedIds = items.filter((match) => match.approval_status === "approved").map((match) => match.id);
    setSelected((current) => {
      if (pageAllApprovedSelected) {
        return current.filter((id) => !approvedIds.includes(id));
      }
      return [...new Set([...current, ...approvedIds])];
    });
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Fit review</p>
          <h2>Matches</h2>
          <p className="page-subtitle">
            Every score is deterministic — required skills, preferred skills, title, experience, and location. Approve a
            tailored resume before preparing an application.
          </p>
        </div>
        <div className="page-actions">
          <Link to="/jobs">
            <Button>
              <Icon name="jobs" size={18} /> Score more jobs
            </Button>
          </Link>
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
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(1);
              }}
              placeholder="Search job title or company"
              aria-label="Search matches"
            />
          </div>
          <Select
            value={approval}
            onChange={(event) => {
              setApproval(event.target.value);
              setPage(1);
            }}
            aria-label="Filter by approval status"
          >
            <option value="">All resumes</option>
            <option value="pending">Awaiting review</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </Select>
          <Select
            value={minScore}
            onChange={(event) => {
              setMinScore(event.target.value);
              setPage(1);
            }}
            aria-label="Minimum score"
          >
            <option value="">Any score</option>
            <option value="50">50% and up</option>
            <option value="65">65% and up</option>
            <option value="75">75% and up</option>
            <option value="85">85% and up</option>
          </Select>
          <Select value={candidateId} onChange={(event) => chooseCandidate(event.target.value)} aria-label="Filter by candidate">
            <option value="">All candidates</option>
            {candidates.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                {candidate.full_name}
              </option>
            ))}
          </Select>
        </div>

        <div className="bulk-bar">
          <label className="check">
            <input type="checkbox" checked={pageAllApprovedSelected} onChange={toggleAllApproved} disabled={!items.length} />
            <span>Select approved on page</span>
          </label>
          <span className="muted">{selected.length} ready to prepare</span>
          <div className="bulk-actions">
            <Button size="sm" onClick={() => handlePrepare(selected)} disabled={!selected.length} loading={busy === "prepare"}>
              <Icon name="applications" size={17} /> Prepare applications
            </Button>
          </div>
        </div>

        {loading && !items.length ? (
          <Spinner label="Loading matches" />
        ) : items.length ? (
          <>
            <ul className="match-list">
              {items.map((match) => {
                const job = match.external_job;
                const resume = match.resume_version;
                const isOpen = expanded === match.id;
                const breakdown = match.score_breakdown?.components || [];
                const approved = match.approval_status === "approved";
                return (
                  <li key={match.id} className={`match-card ${selected.includes(match.id) ? "selected" : ""}`}>
                    <div className="match-head">
                      {approved ? (
                        <label className="check">
                          <input type="checkbox" checked={selected.includes(match.id)} onChange={() => toggleSelected(match.id)} />
                          <span className="sr-only">Select {job?.title}</span>
                        </label>
                      ) : (
                        <span className="spacer" />
                      )}
                      <div className="match-title">
                        <h3>{job?.title}</h3>
                        <p>{jobSubtitle(job) || job?.company}</p>
                      </div>
                      <div className="match-score">
                        <ScoreBadge score={match.score} />
                        <Badge status={match.approval_status} />
                      </div>
                    </div>

                    <div className="match-meta">
                      <span>{match.candidate?.full_name || "Unknown candidate"}</span>
                      <span>Scored {formatDate(match.created_at)}</span>
                      {match.status !== "completed" ? <Badge status={match.status}>{titleCase(match.status)}</Badge> : null}
                    </div>

                    {match.error_message ? <p className="inline-error">{match.error_message}</p> : null}

                    {resume ? (
                      <>
                        <p className="match-fit">{resume.fit_summary}</p>
                        <div className="skill-groups">
                          {resume.matched_skills?.length ? (
                            <div className="skill-row">
                              <span className="skill-label">Matched</span>
                              {resume.matched_skills.slice(0, 10).map((skill) => (
                                <span key={skill} className="chip chip-match">{skill}</span>
                              ))}
                            </div>
                          ) : null}
                          {resume.missing_skills?.length ? (
                            <div className="skill-row">
                              <span className="skill-label">Missing</span>
                              {resume.missing_skills.slice(0, 10).map((skill) => (
                                <span key={skill} className="chip chip-gap">{skill}</span>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      </>
                    ) : null}

                    {breakdown.length ? (
                      <div className="breakdown-grid">
                        {breakdown.map((component) => (
                          <div key={component.name} className="breakdown-item">
                            <div className="breakdown-label">
                              <span>{titleCase(component.name)}</span>
                              <span className="mono">{Math.round(component.ratio_pct)}%</span>
                            </div>
                            <ProgressBar value={component.ratio_pct} />
                            <span className="breakdown-detail">{component.detail}</span>
                          </div>
                        ))}
                      </div>
                    ) : null}

                    {isOpen && resume ? (
                      <div className="match-detail">
                        <h4>What changed</h4>
                        <p className="muted">{resume.change_summary}</p>
                        <div className="detail-actions">
                          <button type="button" className="text-link" onClick={() => setPreview({ match, resume })}>
                            Read tailored resume
                          </button>
                          {job?.apply_url ? (
                            <a className="text-link" href={job.apply_url} target="_blank" rel="noreferrer noopener">
                              Original posting <Icon name="external" size={14} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ) : null}

                    <div className="match-actions">
                      <button type="button" className="text-link" onClick={() => setExpanded(isOpen ? null : match.id)}>
                        {isOpen ? "Less" : "Details"}
                      </button>
                      {resume ? (
                        <>
                          <Button
                            size="sm"
                            variant="ghost"
                            loading={busy === `pdf-${match.id}`}
                            onClick={() => handleDownload(`pdf-${match.id}`, () => download(`/matches/${match.id}/resume/pdf`, `${match.candidate?.full_name || "resume"}-resume.pdf`))}
                          >
                            <Icon name="download" size={15} /> Resume PDF
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            loading={busy === `docx-${match.id}`}
                            onClick={() => handleDownload(`docx-${match.id}`, () => download(`/matches/${match.id}/resume/docx`, `${match.candidate?.full_name || "resume"}-resume.docx`))}
                          >
                            DOCX
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            loading={busy === `cover-${match.id}`}
                            onClick={() => handleDownload(`cover-${match.id}`, () => download(`/matches/${match.id}/cover-letter/pdf`, `cover-letter.pdf`))}
                          >
                            Cover letter
                          </Button>
                          <Button size="sm" variant="ghost" loading={busy === `tailor-${match.id}`} onClick={() => handleTailor(match)}>
                            <Icon name="refresh" size={15} /> Retailor
                          </Button>
                          {approved ? (
                            <Button size="sm" variant="secondary" loading={busy === `approve-${match.id}`} onClick={() => handleApprove(match, false)}>
                              Revoke approval
                            </Button>
                          ) : (
                            <Button size="sm" loading={busy === `approve-${match.id}`} onClick={() => handleApprove(match, true)}>
                              <Icon name="check" size={16} /> Approve
                            </Button>
                          )}
                          {approved ? (
                            <Button size="sm" variant="secondary" disabled={busy === "prepare"} onClick={() => handlePrepare([match.id])}>
                              Prepare application
                            </Button>
                          ) : null}
                        </>
                      ) : (
                        <Button size="sm" loading={busy === `tailor-${match.id}`} onClick={() => handleTailor(match)}>
                          Tailor resume
                        </Button>
                      )}
                      <button type="button" className="text-link danger" onClick={() => setDeleteTarget(match)}>
                        Delete
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
            <Pagination page={meta.page} pages={meta.pages} total={meta.total} onChange={setPage} />
          </>
        ) : (
          <Empty
            title="No matches yet"
            description={
              debouncedQuery || approval || minScore || candidateId
                ? "No matches fit those filters. Try widening them."
                : "Select jobs on the Jobs page and score them against a candidate."
            }
            action={
              <Link to="/jobs">
                <Button size="sm">Score jobs</Button>
              </Link>
            }
          />
        )}
      </Card>

      <Modal open={Boolean(preview)} title="Tailored resume" onClose={() => setPreview(null)} size="lg">
        {preview ? (
          <div className="resume-preview">
            <div className="resume-preview-head">
              <div>
                <h3>{preview.match.external_job?.title}</h3>
                <p className="muted">{preview.match.external_job?.company}</p>
              </div>
              <Badge tone={statusTone(preview.match.approval_status)}>{titleCase(preview.match.approval_status)}</Badge>
            </div>
            <p className="muted small">{preview.resume.change_summary}</p>
            <pre className="resume-text">{preview.resume.tailored_resume}</pre>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(deleteTarget)}
        title="Delete match"
        onClose={() => setDeleteTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={confirmDelete} loading={busy === `delete-${deleteTarget?.id}`}>
              Delete match
            </Button>
          </>
        }
      >
        <p>
          Delete the match for <strong>{deleteTarget?.external_job?.title}</strong> and its tailored resume? Any prepared
          application will be removed too.
        </p>
      </Modal>
    </div>
  );
}
