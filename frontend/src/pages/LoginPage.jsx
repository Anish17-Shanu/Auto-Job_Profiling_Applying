import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Button, ErrorBanner, Field, Input } from "../components/ui";

const INDUSTRIES = ["Technology", "Finance", "Healthcare", "Education", "Retail", "Manufacturing", "Public sector", "Other"];

export default function LoginPage() {
  const { token, booting, login, register } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState("signin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    email: "",
    password: "",
    organization_name: "",
    full_name: "",
    industry: "Technology"
  });

  if (booting) {
    return (
      <div className="boot-screen">
        <span className="spinner" aria-hidden="true" />
        <p>Restoring your session…</p>
      </div>
    );
  }

  if (token) {
    return <Navigate to="/" replace />;
  }

  function update(field) {
    return (event) => setForm((current) => ({ ...current, [field]: event.target.value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "signin") {
        await login(form.email.trim(), form.password);
      } else {
        await register({
          organization_name: form.organization_name.trim(),
          full_name: form.full_name.trim(),
          email: form.email.trim(),
          password: form.password,
          industry: form.industry
        });
      }
      navigate("/", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <section className="auth-pitch">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">A</span>
          <div>
            <strong>AutoJob</strong>
            <span>Job search workspace</span>
          </div>
        </div>
        <h1>From job posting to submitted application, in one workspace.</h1>
        <p>
          Import jobs from official boards, aggregators, RSS, or any posting URL. Score fit against a candidate profile,
          tailor an ATS-friendly resume, and run the application workflow — fully deterministic, no AI model required.
        </p>
        <ul className="auth-points">
          <li>13 job sources, plus any posting URL or manual paste</li>
          <li>Weighted fit scoring with transparent breakdowns</li>
          <li>PDF and DOCX resumes, cover letters, and apply packets</li>
          <li>Direct submission only where an official API exists</li>
          <li>Self-hosted: your data stays in your database</li>
        </ul>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="segmented" role="tablist" aria-label="Authentication mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "signin"}
              className={mode === "signin" ? "active" : ""}
              onClick={() => {
                setMode("signin");
                setError("");
              }}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              className={mode === "register" ? "active" : ""}
              onClick={() => {
                setMode("register");
                setError("");
              }}
            >
              Create workspace
            </button>
          </div>

          <ErrorBanner message={error} onDismiss={() => setError("")} />

          <form className="form-stack" onSubmit={handleSubmit}>
            {mode === "register" ? (
              <>
                <Field label="Organization name">
                  <Input
                    value={form.organization_name}
                    onChange={update("organization_name")}
                    placeholder="Acme Careers"
                    autoComplete="organization"
                    minLength={2}
                    maxLength={200}
                    required
                  />
                </Field>
                <Field label="Your full name">
                  <Input
                    value={form.full_name}
                    onChange={update("full_name")}
                    placeholder="Alex Morgan"
                    autoComplete="name"
                    minLength={2}
                    maxLength={120}
                    required
                  />
                </Field>
                <Field label="Industry">
                  <select className="input select" value={form.industry} onChange={update("industry")}>
                    {INDUSTRIES.map((industry) => (
                      <option key={industry} value={industry}>
                        {industry}
                      </option>
                    ))}
                  </select>
                </Field>
              </>
            ) : null}

            <Field label="Work email">
              <Input
                type="email"
                value={form.email}
                onChange={update("email")}
                placeholder="you@company.com"
                autoComplete="email"
                required
              />
            </Field>

            <Field
              label="Password"
              hint={mode === "register" ? "At least 10 characters, with letters and numbers." : undefined}
            >
              <Input
                type="password"
                value={form.password}
                onChange={update("password")}
                placeholder="••••••••••"
                autoComplete={mode === "register" ? "new-password" : "current-password"}
                minLength={mode === "register" ? 10 : 1}
                maxLength={128}
                required
              />
            </Field>

            <Button type="submit" loading={busy} className="full">
              {mode === "signin" ? "Sign in" : "Create workspace"}
            </Button>
          </form>

          <p className="auth-switch">
            {mode === "signin" ? (
              <>
                New here?{" "}
                <button type="button" className="link-button" onClick={() => setMode("register")}>
                  Create a workspace
                </button>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <button type="button" className="link-button" onClick={() => setMode("signin")}>
                  Sign in
                </button>
              </>
            )}
          </p>
        </div>
        <p className="auth-footnote">No AI models. No third-party tracking. Self-hosted by design.</p>
      </section>
    </div>
  );
}
