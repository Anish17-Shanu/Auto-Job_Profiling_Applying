import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorBanner, ScoreBadge, Spinner, Stat } from "../components/ui";
import { Icon } from "../components/icons";
import { dashboard } from "../lib/api";
import { formatDateTime, relativeTime, scoreTone, statusTone } from "../lib/format";
import { usePolling } from "../lib/hooks";

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      setData(await dashboard.summary());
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
  usePolling(() => load(true), 20000);

  if (loading && !data) {
    return <Spinner label="Loading dashboard" />;
  }

  const workers = data?.worker_heartbeats || [];
  const workerOnline = workers.some((beat) => !beat.stale && beat.kind === "worker");
  const schedulerOnline = workers.some((beat) => !beat.stale && beat.kind === "scheduler");
  const queue = data?.queue || {};
  const activeWork = (queue.pending || 0) + (queue.running || 0);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Overview</p>
          <h2>Good to see you again</h2>
          <p className="page-subtitle">
            Import jobs, review fit, approve resumes, and move applications through the pipeline.
          </p>
        </div>
        <div className="page-actions">
          <Link to="/sources">
            <Button variant="secondary">
              <Icon name="sources" size={18} /> Add a source
            </Button>
          </Link>
          <Link to="/jobs">
            <Button>
              <Icon name="jobs" size={18} /> Browse jobs
            </Button>
          </Link>
        </div>
      </header>

      <ErrorBanner message={error} onDismiss={() => setError("")} />

      <div className="stat-grid">
        <Stat label="Active jobs" value={data?.active_jobs ?? 0} hint={`${data?.imported_jobs ?? 0} imported total`} />
        <Stat label="Candidates" value={data?.candidates ?? 0} hint="Active profiles" />
        <Stat label="Approved resumes" value={data?.approved_resumes ?? 0} hint={`${data?.tailored_resumes ?? 0} tailored`} tone="success" />
        <Stat label="Awaiting review" value={data?.pending_review ?? 0} hint="Resumes not approved yet" tone="warning" />
        <Stat label="Submitted" value={data?.submitted_applications ?? 0} hint={`${data?.application_targets ?? 0} prepared targets`} tone="success" />
        <Stat label="Needs attention" value={data?.failed_applications ?? 0} hint="Failed or manual follow-up" tone="danger" />
      </div>

      <div className="split-grid">
        <Card title="Pipeline health" description="Queue, sources, and background workers.">
          <div className="health-list">
            <div className="health-row">
              <span className={`dot ${workerOnline ? "on" : "off"}`} aria-hidden="true" />
              <div>
                <strong>Submission worker</strong>
                <span>{workerOnline ? "Online and polling the queue" : "No recent worker heartbeat"}</span>
              </div>
              <Badge tone={workerOnline ? "success" : "danger"}>{workerOnline ? "Online" : "Offline"}</Badge>
            </div>
            <div className="health-row">
              <span className={`dot ${schedulerOnline ? "on" : "off"}`} aria-hidden="true" />
              <div>
                <strong>Scheduler</strong>
                <span>{schedulerOnline ? "Enqueuing due source syncs" : "No recent scheduler heartbeat"}</span>
              </div>
              <Badge tone={schedulerOnline ? "success" : "warning"}>{schedulerOnline ? "Online" : "Idle"}</Badge>
            </div>
            <div className="health-row">
              <span className={`dot ${activeWork ? "busy" : "on"}`} aria-hidden="true" />
              <div>
                <strong>Queue</strong>
                <span>
                  {queue.pending || 0} pending · {queue.running || 0} running · {queue.dead || 0} dead
                </span>
              </div>
              <Badge tone={queue.dead ? "danger" : activeWork ? "warning" : "success"}>
                {queue.dead ? "Check jobs" : activeWork ? "Working" : "Clear"}
              </Badge>
            </div>
            <div className="health-row">
              <span className={`dot ${data?.sources_due ? "busy" : "on"}`} aria-hidden="true" />
              <div>
                <strong>Sources</strong>
                <span>
                  {data?.sources ?? 0} connected · {data?.sources_due ?? 0} due now
                </span>
              </div>
              <Link className="text-link" to="/sources">
                Manage
              </Link>
            </div>
          </div>
          {workers.length ? (
            <div className="heartbeat-list">
              {workers.slice(0, 4).map((beat) => (
                <div key={beat.worker_name} className="heartbeat">
                  <span className="mono">{beat.worker_name}</span>
                  <span>{beat.kind}</span>
                  <span title={formatDateTime(beat.last_seen_at)}>{beat.stale ? "stale" : relativeTime(beat.last_seen_at)}</span>
                </div>
              ))}
            </div>
          ) : null}
        </Card>

        <Card title="Average fit score" description="Across all scored matches in this workspace.">
          <div className="score-spotlight">
            <div className={`score-halo ${scoreTone(data?.avg_score)}`}>
              <strong>{Math.round(data?.avg_score || 0)}</strong>
              <span>/ 100</span>
            </div>
            <div className="score-notes">
              <p>Fit combines required skills, preferred skills, title alignment, experience, and location.</p>
              <Link to="/matches" className="text-link">
                Review matches <Icon name="chevron" size={15} />
              </Link>
            </div>
          </div>
          <div className="mini-metrics">
            <div>
              <span>Tailored</span>
              <strong>{data?.tailored_resumes ?? 0}</strong>
            </div>
            <div>
              <span>Approved</span>
              <strong>{data?.approved_resumes ?? 0}</strong>
            </div>
            <div>
              <span>Prepared</span>
              <strong>{data?.application_targets ?? 0}</strong>
            </div>
          </div>
        </Card>
      </div>

      <div className="split-grid">
        <Card
          title="Recent matches"
          description="Newest scored roles."
          actions={
            <Link to="/matches">
              <Button variant="ghost" size="sm">View all</Button>
            </Link>
          }
        >
          {data?.recent_matches?.length ? (
            <ul className="row-list">
              {data.recent_matches.map((match) => (
                <li key={match.id} className="row-item">
                  <div className="row-main">
                    <strong>{match.external_job?.title}</strong>
                    <span>{match.external_job?.company} · {match.candidate?.full_name}</span>
                  </div>
                  <div className="row-meta">
                    <Badge status={match.approval_status} />
                    <ScoreBadge score={match.score} />
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty
              title="No matches yet"
              description="Import jobs, then score them against a candidate profile."
              action={
                <Link to="/jobs">
                  <Button size="sm">Browse jobs</Button>
                </Link>
              }
            />
          )}
        </Card>

        <Card
          title="Recent applications"
          description="Latest prepared targets."
          actions={
            <Link to="/applications">
              <Button variant="ghost" size="sm">View all</Button>
            </Link>
          }
        >
          {data?.recent_applications?.length ? (
            <ul className="row-list">
              {data.recent_applications.map((target) => (
                <li key={target.id} className="row-item">
                  <div className="row-main">
                    <strong>{target.external_job?.title}</strong>
                    <span>
                      {target.external_job?.company} · {target.adapter} ·{" "}
                      {target.apply_mode === "direct_api" ? "direct" : target.apply_mode === "email_smtp" ? "email" : "assisted"}
                    </span>
                  </div>
                  <Badge status={target.status} />
                </li>
              ))}
            </ul>
          ) : (
            <Empty
              title="No applications yet"
              description="Approve a tailored resume, then prepare an application target."
              action={
                <Link to="/matches">
                  <Button size="sm">Review matches</Button>
                </Link>
              }
            />
          )}
        </Card>
      </div>
    </div>
  );
}
