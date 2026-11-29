"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { api } from "@/lib/api";

type Mode = "sign-in" | "sign-up";

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [acceptTerms, setAcceptTerms] = useState(true);
  const [rememberMe, setRememberMe] = useState(true);
  const [mfaCode, setMfaCode] = useState("");
  const [needsMfa, setNeedsMfa] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [devToken, setDevToken] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");

    if (mode === "sign-up") {
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
      if (!acceptTerms) {
        setError("Please accept the Terms of Service and Privacy Policy.");
        return;
      }
    }

    setBusy(true);
    try {
      if (mode === "sign-up") {
        const result = await api<{ message: string; verification_token?: string }>("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify({
            full_name: name,
            email,
            password,
            confirm_password: confirmPassword,
            accept_terms: acceptTerms,
          }),
        });
        if (result.verification_token) {
          setDevToken(result.verification_token);
          setMessage("Account created. Verify your email using the development verification link below.");
        } else {
          setMessage(result.message || "Check your email to verify your account.");
        }
      } else {
        await api("/api/v1/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email,
            password,
            remember_me: rememberMe,
            mfa_code: needsMfa ? mfaCode : undefined,
          }),
        });
        router.push("/dashboard");
        router.refresh();
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Something went wrong";
      if (msg.toLowerCase().includes("mfa code required")) {
        setNeedsMfa(true);
        setError("Enter your 6-digit authenticator code to complete sign-in.");
      } else {
        setError(msg);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <aside className="auth-visual">
        <Link href="/" className="brand">
          <span className="brand-mark">A</span>
          <span>ACO</span>
        </Link>
        <div>
          <div className="eyebrow" style={{ color: "#82513d" }}>
            Adaptive cognitive orchestration
          </div>
          <h2 className="serif" style={{ fontSize: "clamp(38px, 4.8vw, 58px)", fontWeight: 400, lineHeight: 1.03, maxWidth: 480, margin: "16px 0" }}>
            Make complex agent systems feel <i>composable.</i>
          </h2>
          <p style={{ fontSize: 13.5, lineHeight: 1.8, color: "#6c5144", maxWidth: 380 }}>
            Build agent teams, validate task DAGs, monitor live executions, and evaluate adaptive strategies from one
            control plane.
          </p>
        </div>
        <div style={{ fontSize: 10.5, color: "#7d5b4b", letterSpacing: ".12em", textTransform: "uppercase" }}>
          One intelligence · Multiple orchestrators · Adaptive execution
        </div>
      </aside>

      <section className="auth-form-side">
        <div className="auth-form">
          <div className="eyebrow">ACO developer control plane</div>
          <h1>{mode === "sign-up" ? "Create your workspace" : "Welcome back"}</h1>
          <p>
            {mode === "sign-up"
              ? "Register to create an organization, manage projects, and run orchestrations."
              : "Sign in with your verified developer account."}
          </p>

          <form className="form-stack" onSubmit={submit}>
            {mode === "sign-up" && (
              <div>
                <label className="label" htmlFor="name">Full name</label>
                <input
                  id="name"
                  className="input"
                  autoComplete="name"
                  required
                  minLength={2}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Ada Lovelace"
                />
              </div>
            )}

            <div>
              <label className="label" htmlFor="email">Email address</label>
              <input
                id="email"
                className="input"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>

            <div>
              <label className="label" htmlFor="password">Password</label>
              <div style={{ position: "relative" }}>
                <input
                  id="password"
                  className="input"
                  type={showPassword ? "text" : "password"}
                  autoComplete={mode === "sign-up" ? "new-password" : "current-password"}
                  required
                  minLength={mode === "sign-up" ? 12 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === "sign-up" ? "At least 12 characters" : "Your password"}
                  style={{ paddingRight: 40 }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  style={{
                    position: "absolute",
                    right: 10,
                    top: "50%",
                    transform: "translateY(-50%)",
                    background: "transparent",
                    border: 0,
                    color: "var(--muted)",
                  }}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {mode === "sign-up" && (
              <>
                <div>
                  <label className="label" htmlFor="confirm-password">Confirm password</label>
                  <input
                    id="confirm-password"
                    className="input"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    required
                    minLength={12}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Repeat password"
                  />
                </div>
                <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 12, color: "var(--muted)" }}>
                  <input
                    type="checkbox"
                    checked={acceptTerms}
                    onChange={(e) => setAcceptTerms(e.target.checked)}
                    style={{ marginTop: 3 }}
                  />
                  <span>
                    I accept the <Link href="/terms" style={{ color: "var(--accent)", textDecoration: "underline" }}>Terms of Service</Link> and{" "}
                    <Link href="/privacy" style={{ color: "var(--accent)", textDecoration: "underline" }}>Privacy Policy</Link>.
                  </span>
                </label>
              </>
            )}

            {mode === "sign-in" && (
              <>
                {needsMfa && (
                  <div>
                    <label className="label" htmlFor="mfa-code">Authenticator code</label>
                    <input
                      id="mfa-code"
                      className="input"
                      inputMode="numeric"
                      maxLength={6}
                      value={mfaCode}
                      onChange={(e) => setMfaCode(e.target.value)}
                      placeholder="123456"
                    />
                  </div>
                )}
                <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--muted)" }}>
                  <input type="checkbox" checked={rememberMe} onChange={(e) => setRememberMe(e.target.checked)} />
                  <span>Remember this session</span>
                </label>
              </>
            )}

            {error && <div className="error" role="alert">{error}</div>}
            {message && (
              <div className="success" role="status">
                <div>{message}</div>
                {devToken && (
                  <div style={{ marginTop: 8 }}>
                    <Link
                      href={`/verify-email?token=${encodeURIComponent(devToken)}`}
                      className="btn btn-secondary btn-sm"
                    >
                      Verify Email Now →
                    </Link>
                  </div>
                )}
              </div>
            )}

            <button className="btn btn-primary" type="submit" disabled={busy} style={{ width: "100%", padding: 13 }}>
              {busy ? "Please wait…" : mode === "sign-up" ? "Create account" : "Sign in"}
            </button>
          </form>

          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginTop: 22, color: "var(--muted)" }}>
            {mode === "sign-up" ? (
              <span>
                Already registered? <Link style={{ color: "var(--accent)", fontWeight: 700 }} href="/sign-in">Sign in</Link>
              </span>
            ) : (
              <>
                <Link href="/forgot-password">Forgot password?</Link>
                <span>
                  New to ACO? <Link style={{ color: "var(--accent)", fontWeight: 700 }} href="/sign-up">Create account</Link>
                </span>
              </>
            )}
          </div>
          <div style={{ marginTop: 24 }}>
            <Link href="/" style={{ fontSize: 12, color: "var(--muted)" }}>← Back to ACO home</Link>
          </div>
        </div>
      </section>
    </div>
  );
}
