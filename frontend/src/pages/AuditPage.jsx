import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, Empty, ErrorBanner, Select, Spinner } from "../components/ui";
import { Icon } from "../components/icons";
import { audit as auditApi } from "../lib/api";
import { formatDateTime, titleCase } from "../lib/format";

const PAGE_SIZE = 25;

const ACTIONS = [
  ["", "All activity"],
  ["auth.login", "Sign-ins"],
  ["auth.register", "Registrations"],
  ["auth.password_changed", "Password changes"],
  ["matches.generated", "Matches generated"],
  ["matches.tailored", "Resumes tailored"],
  ["resume.approved", "Resumes approved"],
  ["applications.prepared", "Applications prepared"],
  ["applications.queued", "Applications queued"],
  ["application.submitted", "Applications submitted"],
  ["application.marked_submitted", "Manually submitted"],
  ["application.needs_manual_action", "Manual action needed"],
  ["application.withdrawn", "Applications withdrawn"],
  ["job.imported_url", "Jobs imported by URL"],
  ["job.manual_created", "Jobs added manually"],
  ["job.manual_updated", "Jobs updated manually"],
  ["source.created", "Sources connected"],
  ["source.synced", "Sources synced"],
  ["candidate.created", "Candidates created"],
  ["user.created", "Team members added"]
];

function actionTone(action) {
  if (!action) return "neutral";
  if (action.includes("failed") || action.includes("needs_manual")) return "danger";
  if (action.includes("submitted") || action.includes("approved") || action.includes("created")) return "success";
  if (action.includes("synced") || action.includes("generated") || action.includes("queued")) return "warning";
  return "neutral";
}

export default function AuditPage() {
  const [items, setItems] = useState([]);
  const [meta, setMeta] = useState({ total: 0, pages: 1, page: 1 });
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await auditApi.list({ action: action || undefined, page, page_size: PAGE_SIZE });
      setItems(data.items);
      setMeta({ total: data.total, pages: data.pages, page: data.page });
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [action, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Accountability</p>
          <h2>Activity</h2>
          <p className="page-subtitle">
            A full audit trail of sign-ins, imports, scoring, approvals, and submissions for this workspace.
          </p>
        </div>
        <div className="page-actions">
          <Button variant="secondary" onClick={load} loading={loading}>
            <Icon name="refresh" size={17} /> Refresh
          </Button>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      <Card padded={false}>
        <div className="toolbar">
          <Select
            value={action}
            onChange={(event) => {
              setAction(event.target.value);
              setPage(1);
            }}
            aria-label="Filter activity"
          >
            {ACTIONS.map(([value, label]) => (
              <option key={value || "all"} value={value}>
                {label}
              </option>
            ))}
          </Select>
          <span className="toolbar-spacer" />
          <span className="muted">{meta.total} events</span>
        </div>

        {loading && !items.length ? (
          <Spinner label="Loading activity" />
        ) : items.length ? (
          <>
            <ul className="audit-list">
              {items.map((event) => {
                const metadata = event.metadata || event.metadata_json || {};
                const isOpen = expanded === event.id;
                const hasMetadata = Object.keys(metadata).length > 0;
                return (
                  <li key={event.id} className="audit-row">
                    <div className="audit-main">
                      <Badge tone={actionTone(event.action)}>{titleCase(event.action.split(".").pop())}</Badge>
                      <div className="audit-text">
                        <strong>{event.action}</strong>
                        <span className="muted small">
                          {event.entity_type ? `${event.entity_type}${event.entity_id ? ` #${event.entity_id}` : ""}` : "workspace"}
                          {event.user_id ? ` · user #${event.user_id}` : ""}
                        </span>
                      </div>
                      <span className="audit-time" title={formatDateTime(event.created_at)}>
                        {formatDateTime(event.created_at)}
                      </span>
                      {hasMetadata ? (
                        <button type="button" className="text-link small" onClick={() => setExpanded(isOpen ? null : event.id)}>
                          {isOpen ? "Hide" : "Details"}
                        </button>
                      ) : null}
                    </div>
                    {isOpen && hasMetadata ? <pre className="audit-meta">{JSON.stringify(metadata, null, 2)}</pre> : null}
                  </li>
                );
              })}
            </ul>
            {meta.pages > 1 ? (
              <div className="pagination">
                <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  Previous
                </Button>
                <span>
                  Page {meta.page} of {meta.pages}
                </span>
                <Button variant="ghost" size="sm" disabled={page >= meta.pages} onClick={() => setPage(page + 1)}>
                  Next
                </Button>
              </div>
            ) : null}
          </>
        ) : (
          <Empty title="No activity yet" description="Actions you take in the workspace will appear here." />
        )}
      </Card>
    </div>
  );
}
