import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { cx, statusTone, titleCase } from "../lib/format";

/* ---------------------------------------------------------------- Buttons */

export function Button({ variant = "primary", size = "md", className = "", type = "button", loading = false, children, ...props }) {
  return (
    <button
      type={type}
      className={cx("btn", `btn-${variant}`, size !== "md" && `btn-${size}`, className)}
      disabled={loading || props.disabled}
      {...props}
    >
      {loading ? <span className="btn-spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

/* ------------------------------------------------------------------ Cards */

export function Card({ title, description, actions, children, className = "", padded = true }) {
  return (
    <section className={cx("card", className)}>
      {title || actions ? (
        <header className="card-head">
          <div>
            {title ? <h2 className="card-title">{title}</h2> : null}
            {description ? <p className="card-description">{description}</p> : null}
          </div>
          {actions ? <div className="card-actions">{actions}</div> : null}
        </header>
      ) : null}
      <div className={padded ? "card-body" : undefined}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, tone = "neutral" }) {
  return (
    <div className={cx("stat", `tone-${tone}`)}>
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {hint ? <span className="stat-hint">{hint}</span> : null}
    </div>
  );
}

/* ----------------------------------------------------------------- Badges */

export function Badge({ children, tone, status }) {
  const resolved = tone || (status ? statusTone(status) : "neutral");
  return <span className={cx("badge", `badge-${resolved}`)}>{children ?? titleCase(status)}</span>;
}

export function ScoreBadge({ score }) {
  const tone = score === null || score === undefined ? "neutral" : score >= 75 ? "success" : score >= 50 ? "warning" : "danger";
  return <span className={cx("score", `score-${tone}`)}>{score === null || score === undefined ? "—" : `${Math.round(score)}%`}</span>;
}

/* ------------------------------------------------------------------ Forms */

export function Field({ label, hint, error, htmlFor, children, className = "" }) {
  return (
    <label className={cx("field", className)} htmlFor={htmlFor}>
      {label ? <span className="field-label">{label}</span> : null}
      {children}
      {error ? <span className="field-error">{error}</span> : hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function Input({ className = "", ...props }) {
  return <input className={cx("input", className)} {...props} />;
}

export function Textarea({ className = "", ...props }) {
  return <textarea className={cx("input textarea", className)} {...props} />;
}

export function Select({ className = "", children, ...props }) {
  return (
    <select className={cx("input select", className)} {...props}>
      {children}
    </select>
  );
}

/* ------------------------------------------------------------------ State */

export function Spinner({ label = "Loading" }) {
  return (
    <div className="spinner-wrap" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function Empty({ title, description, action }) {
  return (
    <div className="empty">
      <div className="empty-mark" aria-hidden="true">◌</div>
      <h3>{title}</h3>
      {description ? <p>{description}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({ message, onDismiss }) {
  if (!message) return null;
  return (
    <div className="banner banner-error" role="alert">
      <span>{message}</span>
      {onDismiss ? (
        <button type="button" className="banner-close" onClick={onDismiss} aria-label="Dismiss">
          ×
        </button>
      ) : null}
    </div>
  );
}

export function Pagination({ page, pages, total, onChange }) {
  if (!pages || pages <= 1) return null;
  return (
    <div className="pagination">
      <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        Previous
      </Button>
      <span>
        Page {page} of {pages} · {total} total
      </span>
      <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => onChange(page + 1)}>
        Next
      </Button>
    </div>
  );
}

/* ------------------------------------------------------------------ Modal */

export function Modal({ open, title, onClose, children, footer, size = "md" }) {
  const panelRef = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKey);
    document.body.classList.add("modal-open");
    panelRef.current?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("modal-open");
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose?.()}>
      <div className={cx("modal", `modal-${size}`)} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={panelRef}>
        <header className="modal-head">
          <h2>{title}</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close dialog">
            ×
          </button>
        </header>
        <div className="modal-body">{children}</div>
        {footer ? <footer className="modal-foot">{footer}</footer> : null}
      </div>
    </div>
  );
}

/* ----------------------------------------------------------------- Toasts */

const ToastContext = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const timers = useRef(new Map());

  const dismiss = useCallback((id) => {
    setToasts((items) => items.filter((item) => item.id !== id));
    const timer = timers.current.get(id);
    if (timer) {
      clearTimeout(timer);
      timers.current.delete(id);
    }
  }, []);

  const push = useCallback(
    (message, tone = "success") => {
      const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      setToasts((items) => [...items.slice(-3), { id, message, tone }]);
      timers.current.set(id, setTimeout(() => dismiss(id), 4500));
    },
    [dismiss]
  );

  useEffect(() => {
    const map = timers.current;
    return () => {
      map.forEach((timer) => clearTimeout(timer));
      map.clear();
    };
  }, []);

  const value = useMemo(
    () => ({
      toast: push,
      success: (message) => push(message, "success"),
      error: (message) => push(message, "danger")
    }),
    [push]
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {toasts.map((item) => (
          <div key={item.id} className={cx("toast", `toast-${item.tone}`)}>
            <span>{item.message}</span>
            <button type="button" onClick={() => dismiss(item.id)} aria-label="Dismiss notification">
              ×
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside ToastProvider");
  return context;
}

/* --------------------------------------------------------------- Utilities */

export function ProgressBar({ value, tone }) {
  const width = Math.max(0, Math.min(100, Number(value) || 0));
  const resolved = tone || (width >= 75 ? "success" : width >= 50 ? "warning" : "danger");
  return (
    <div className={cx("progress", `progress-${resolved}`)} role="progressbar" aria-valuenow={width} aria-valuemin={0} aria-valuemax={100}>
      <span style={{ width: `${width}%` }} />
    </div>
  );
}

export function KeyValue({ label, children }) {
  return (
    <div className="kv">
      <span>{label}</span>
      <div>{children}</div>
    </div>
  );
}
