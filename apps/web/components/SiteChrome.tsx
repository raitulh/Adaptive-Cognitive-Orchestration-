"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Check, Copy } from "lucide-react";

export function SiteNav() {
  return (
    <header className="container site-nav">
      <Link href="/" className="brand">
        <span className="brand-mark">A</span>
        <span>ACO</span>
        <span className="muted" style={{ fontFamily: "var(--font-google-sans)", fontWeight: 600, fontSize: 10, letterSpacing: ".14em", marginLeft: 2 }}>
          FRAMEWORK
        </span>
      </Link>
      <nav className="nav-links" aria-label="Main navigation">
        <Link href="/product">Product</Link>
        <Link href="/framework">Framework</Link>
        <Link href="/architecture">Architecture</Link>
        <Link href="/docs">Documentation</Link>
        <Link href="/framework#playground">Playground</Link>
        <Link href="/pricing">Pricing</Link>
        <a href="https://github.com/aco-framework/aco" target="_blank" rel="noreferrer">
          GitHub
        </a>
      </nav>
      <div style={{ display: "flex", gap: 9, alignItems: "center" }}>
        <Link className="btn btn-secondary btn-sm" href="/sign-in">
          Sign in
        </Link>
        <Link className="btn btn-primary btn-sm" href="/sign-up">
          Get started <ArrowRight size={13} />
        </Link>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="footer">
      <div className="container" style={{ display: "flex", justifyContent: "space-between", gap: 28, flexWrap: "wrap", alignItems: "flex-start" }}>
        <div style={{ maxWidth: 300 }}>
          <Link href="/" className="brand">
            <span className="brand-mark">A</span>
            <span>ACO</span>
          </Link>
          <p style={{ marginTop: 10, lineHeight: 1.65 }}>
            Adaptive Cognitive Orchestration — One Intelligence. Multiple Orchestrators. Adaptive Execution.
          </p>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(120px, 1fr))", gap: 22 }}>
          <div style={{ display: "grid", gap: 8 }}>
            <strong style={{ color: "var(--ink)", fontSize: 12 }}>Platform</strong>
            <Link href="/product">Product</Link>
            <Link href="/framework">Framework</Link>
            <Link href="/architecture">Architecture</Link>
            <Link href="/pricing">Pricing</Link>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            <strong style={{ color: "var(--ink)", fontSize: 12 }}>Developers</strong>
            <Link href="/docs">Documentation</Link>
            <Link href="/docs/api/overview">API Reference</Link>
            <Link href="/docs/sdk/python-sdk">Python SDK</Link>
            <a href="https://github.com/aco-framework/aco" target="_blank" rel="noreferrer">GitHub</a>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            <strong style={{ color: "var(--ink)", fontSize: 12 }}>Governance</strong>
            <Link href="/privacy">Privacy</Link>
            <Link href="/terms">Terms</Link>
            <Link href="/docs/security/overview">Security</Link>
            <Link href="/sign-in">Control Plane</Link>
          </div>
        </div>
      </div>
      <div className="container" style={{ marginTop: 28, paddingTop: 18, borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10, fontSize: 11 }}>
        <span>Apache-2.0 Open Source License · ACO Contributors</span>
        <span>Built with independent Python runtime, PostgreSQL, Redis, and Next.js</span>
      </div>
    </footer>
  );
}

export function CodeBlock({ title, code }: { title: string; code: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div className="code-window">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <i style={{ width: 8, height: 8, borderRadius: 10, background: "#e7a18d" }} />
          <i style={{ width: 8, height: 8, borderRadius: 10, background: "#d6bd8a" }} />
          <i style={{ width: 8, height: 8, borderRadius: 10, background: "#9eaa8d" }} />
          <span style={{ marginLeft: 8, fontSize: 11, color: "#a99a8b" }}>{title}</span>
        </div>
        <button
          type="button"
          onClick={copy}
          aria-label="Copy code snippet"
          style={{
            background: "#ffffff16",
            color: "#f9eee1",
            border: "1px solid #ffffff22",
            borderRadius: 99,
            padding: "4px 10px",
            fontSize: 11,
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
          }}
        >
          {copied ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
        </button>
      </div>
      <pre><code>{code}</code></pre>
    </div>
  );
}
