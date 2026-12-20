import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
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
  Select,
  Spinner,
  Textarea,
  useToast
} from "../components/ui";
import { Icon } from "../components/icons";
import { applications as applicationsApi, candidates as candidatesApi, download } from "../lib/api";
import { formatDateTime, jobSubtitle, titleCase } from "../lib/format";
import { usePolling } from "../lib/hooks";

const PAGE_SIZE = 10;

const STATUS_OPTIONS = [
  ["", "All statuses"],
  ["ready", "Ready"],
  ["queued", "Queued"],
  ["submitting", "Submitting"],
  ["submitted", "Submitted"],
  ["needs_manual_action", "Needs manual action"],
  ["failed", "Failed"],
  ["withdrawn", "Withdrawn"]
];

const QUEUEABLE = new Set(["ready", "failed", "needs_manual_action"]);
const AUTO_APPLY_MODES = new Set(["direct_api", "email_smtp"]);

export default function ApplicationsPage() {
  const { success, error: toastError } = useToast();
  const [items, setItems] = useState([]);
  const [meta, setMeta] = useState({ total: 0, pages: 1, page: 1 });
  const [candidates, setCandidates] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [expanded, setExpanded] = useState(null);
  const [selected, setSelected] = useState([]);
  const [submitTarget, setSubmitTarget] = useState(null);
  const [submitForm, setSubmitForm] = useState({ confirmation_code: "", note: "" });
  const [withdrawTarget, setWithdrawTarget] = useState(null);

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
        const data = await applicationsApi.list({
          status: statusFilter || undefined,
          candidate_id: candidateId || undefined,
          page,
          page_size: PAGE_SIZE
        });
        setItems(data.items);
        setMeta({ total: data.total, pages: data.pages, page: data.page });
        setSelected((current) => current.filter((id) => data.items.some((item) => item.id === id)));
        setError("");
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [statusFilter, candidateId, page]
  );

  useEffect(() => {
    load();
  }, [load]);
  usePolling(() => load(true), 20000);

  function toggleSelected(id) {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  async function refreshAfter(message) {
    success(message);
    await load(true);
  }

  async function handleQueue(ids) {
    if (!ids.length) return;
    setBusy("queue");
    try {
      await applicationsApi.queue(ids);
      setSelected([]);
      await refreshAfter("Queued for automatic submission. The worker will pick it up shortly.");
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handleRetry(target) {
    setBusy(`retry-${target.id}`);
    try {
      await applicationsApi.retry(target.id);
      await refreshAfter("Application re-queued for submission.");
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function handlePacket(target) {
    setBusy(`packet-${target.id}`);
    try {
      await download(`/applications/${target.id}/packet`, `application-${target.id}.zip`);
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  function openSubmit(target) {
    setSubmitTarget(target);
    setSubmitForm({ confirmation_code: target.confirmation_code || "", note: "" });
  }

  async function saveSubmit(event) {
    event.preventDefault();
    if (!submitTarget) return;
    setBusy("submit");
    try {
      await applicationsApi.markSubmitted(submitTarget.id, {
        confirmation_code: submitForm.confirmation_code.trim() || null,
        note: submitForm.note.trim() || null
      });
      setSubmitTarget(null);
      await refreshAfter("Application marked as submitted.");
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function confirmWithdraw() {
    if (!withdrawTarget) return;
    setBusy(`withdraw-${withdrawTarget.id}`);
    try {
      await applicationsApi.withdraw(withdrawTarget.id);
      setWithdrawTarget(null);
      await refreshAfter("Application withdrawn.");
    } catch (err) {
      toastError(err.message);
    } finally {
      setBusy("");
    }
  }

  const selectableIds = useMemo(
    () =>
      items
        .filter((target) => AUTO_APPLY_MODES.has(target.apply_mode) && QUEUEABLE.has(target.status))
        .map((target) => target.id),
    [items]
  );

  const allSelected = selectableIds.length > 0 && selectableIds.every((id) => selected.includes(id));

  function toggleAll() {
    setSelected((current) => {
      if (allSelected) {
        return current.filter((id) => !selectableIds.includes(id));
      }
      return [...new Set([...current, ...selectableIds])];
    });
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Application pipeline</p>
          <h2>Applications</h2>
          <p className="page-subtitle">
            Direct-API and email applications are submitted by the background worker. Assisted applications give you a
            ready-to-send packet, then you confirm submission here.
          </p>
        </div>
        <div className="page-actions">
          <Link to="/matches">
            <Button variant="secondary">
              <Icon name="matches" size={18} /> Prepare from matches
            </Button>
          </Link>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      <Card padded={false}>
        <div className="toolbar">
          <Select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
              setSelected([]);
            }}
            aria-label="Filter by status"
          >
            {STATUS_OPTIONS.map(([value, label]) => (
              <option key={value || "all"} value={value}>
                {label}
              </option>
            ))}
          </Select>
          <Select
            value={candidateId}
            onChange={(event) => {
              setCandidateId(event.target.value);
              setPage(1);
              setSelected([]);
            }}
            aria-label="Filter by candidate"
          >
            <option value="">All candidates</option>
            {candidates.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                {candidate.full_name}
              </option>
            ))}
          </Select>
          <span className="toolbar-spacer" />
          <span className="muted">{meta.total} total</span>
        </div>

        <div className="bulk-bar">
          <label className="check">
            <input type="checkbox" checked={allSelected} onChange={toggleAll} disabled={!selectableIds.length} />
            <span>Select auto-apply targets</span>
          </label>
          <span className="muted">{selected.length} selected</span>
          <div className="bulk-actions">
            <Button size="sm" onClick={() => handleQueue(selected)} disabled={!selected.length} loading={busy === "queue"}>
              <Icon name="check" size={16} /> Submit automatically
            </Button>
          </div>
        </div>

        {loading && !items.length ? (
          <Spinner label="Loading applications" />
        ) : items.length ? (
          <>
            <ul className="application-list">
              {items.map((target) => {
                const job = target.external_job;
                const isOpen = expanded === target.id;
                const canSelect = AUTO_APPLY_MODES.has(target.apply_mode) && QUEUEABLE.has(target.status);
                const canWithdraw = !["submitted", "withdrawn", "submitting"].includes(target.status);
                return (
                  <li key={target.id} className={`application-card ${selected.includes(target.id) ? "selected" : ""}`}>
                    <div className="application-head">
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={selected.includes(target.id)}
                          onChange={() => toggleSelected(target.id)}
                          disabled={!canSelect}
                        />
                        <span className="sr-only">Select {job?.title}</span>
                      </label>
                      <div className="application-title">
                        <h3>{job?.title}</h3>
                        <p>{jobSubtitle(job) || job?.company}</p>
                      </div>
                      <div className="application-badges">
                        <Badge status={target.status} />
                        <Badge
                          tone={
                            target.apply_mode === "direct_api"
                              ? "info"
                              : target.apply_mode === "email_smtp"
                                ? "success"
                                : "neutral"
                          }
                        >
                          {target.apply_mode === "direct_api" ? "Direct API" : target.apply_mode === "email_smtp" ? "Email" : "Assisted"}
                        </Badge>
                      </div>
                    </div>

                    <div className="application-meta">
                      <span>{target.candidate?.full_name}</span>
                      <span>Adapter: {titleCase(target.adapter)}</span>
                      {target.apply_email ? <span className="mono">To: {target.apply_email}</span> : null}
                      <span>Attempts: {target.attempts}</span>
                      {target.submitted_at ? <span>Submitted {formatDateTime(target.submitted_at)}</span> : null}
                    </div>

                    {target.confirmation_code ? (
                      <p className="confirmation">
                        <Icon name="check" size={16} /> Confirmation <span className="mono">{target.confirmation_code}</span>
                      </p>
                    ) : null}

                    {target.error_message ? <p className="inline-error">{target.error_message}</p> : null}

                    {isOpen ? (
                      <div className="application-detail">
                        <h4>Timeline</h4>
                        <ol className="timeline">
                          {target.events.map((event) => (
                            <li key={event.id}>
                              <span className="timeline-dot" aria-hidden="true" />
                              <div>
                                <strong>{titleCase(event.status)}</strong>
                                <p>{event.message}</p>
                                <span className="muted small">{formatDateTime(event.created_at)}</span>
                              </div>
                            </li>
                          ))}
                        </ol>
                        {job?.apply_url ? (
                          <a className="text-link" href={job.apply_url} target="_blank" rel="noreferrer noopener">
                            Open original posting <Icon name="external" size={14} />
                          </a>
                        ) : null}
                      </div>
                    ) : null}

                    <div className="application-actions">
                      <button type="button" className="text-link" onClick={() => setExpanded(isOpen ? null : target.id)}>
                        {isOpen ? "Hide timeline" : "Timeline"}
                      </button>
                      {AUTO_APPLY_MODES.has(target.apply_mode) && QUEUEABLE.has(target.status) ? (
                        <>
                          <Button size="sm" loading={busy === "queue"} disabled={Boolean(busy) && busy !== "queue"} onClick={() => handleQueue([target.id])}>
                            <Icon name="check" size={16} /> {target.apply_mode === "email_smtp" ? "Send application email" : "Submit automatically"}
                          </Button>
                          {target.status !== "ready" ? (
                            <Button size="sm" variant="ghost" loading={busy === `retry-${target.id}`} onClick={() => handleRetry(target)}>
                              <Icon name="refresh" size={15} /> Retry
                            </Button>
                          ) : null}
                        </>
                      ) : null}
                      {target.apply_mode === "assisted" && !["submitted", "withdrawn"].includes(target.status) ? (
                        <>
                          <Button size="sm" loading={busy === `packet-${target.id}`} onClick={() => handlePacket(target)}>
                            <Icon name="download" size={16} /> Download packet
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => openSubmit(target)}>
                            Mark submitted
                          </Button>
                        </>
                      ) : null}
                      {target.status === "submitted" ? (
                        <Button size="sm" variant="ghost" loading={busy === `packet-${target.id}`} onClick={() => handlePacket(target)}>
                          <Icon name="download" size={16} /> Packet
                        </Button>
                      ) : null}
                      {canWithdraw ? (
                        <button type="button" className="text-link danger" onClick={() => setWithdrawTarget(target)}>
                          Withdraw
                        </button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
            <Pagination page={meta.page} pages={meta.pages} total={meta.total} onChange={setPage} />
          </>
        ) : (
          <Empty
            title={statusFilter || candidateId ? "No applications match" : "No applications yet"}
            description={
              statusFilter || candidateId
                ? "Try another status or candidate."
                : "Approve a tailored resume on the Matches page, then prepare an application."
            }
            action={
              <Link to="/matches">
                <Button size="sm">Review matches</Button>
              </Link>
            }
          />
        )}
      </Card>

      <Modal
        open={Boolean(submitTarget)}
        title="Mark application submitted"
        onClose={() => setSubmitTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setSubmitTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" form="submit-form" loading={busy === "submit"}>
              Confirm submission
            </Button>
          </>
        }
      >
        <p className="muted">
          Download the packet, submit it on {submitTarget?.external_job?.company || "the employer site"}, then record the
          confirmation here.
        </p>
        <form id="submit-form" className="form-grid" onSubmit={saveSubmit}>
          <Field label="Confirmation code (optional)" className="span-2" hint="Application ID or email confirmation reference.">
            <Input
              value={submitForm.confirmation_code}
              onChange={(event) => setSubmitForm({ ...submitForm, confirmation_code: event.target.value })}
              maxLength={255}
            />
          </Field>
          <Field label="Note (optional)" className="span-2">
            <Textarea
              rows={3}
              value={submitForm.note}
              onChange={(event) => setSubmitForm({ ...submitForm, note: event.target.value })}
              maxLength={1000}
              placeholder="Anything worth remembering about this application"
            />
          </Field>
        </form>
      </Modal>

      <Modal
        open={Boolean(withdrawTarget)}
        title="Withdraw application"
        onClose={() => setWithdrawTarget(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setWithdrawTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" loading={busy === `withdraw-${withdrawTarget?.id}`} onClick={confirmWithdraw}>
              Withdraw
            </Button>
          </>
        }
      >
        <p>
          Withdraw <strong>{withdrawTarget?.external_job?.title}</strong>? Queued submissions will be cancelled. This does not
          notify the employer.
        </p>
      </Modal>
    </div>
  );
}
