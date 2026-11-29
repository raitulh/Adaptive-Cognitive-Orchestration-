import Link from "next/link";
import { ArrowRight, CheckCircle2, Layers3, Shield, Workflow } from "lucide-react";
import { SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function ProductPage() {
  return (
    <main>
      <SiteNav />
      <section className="section" style={{ background: "var(--dream-gradient)", padding: "76px 0" }}>
        <div className="container">
          <div className="eyebrow">ACO Product Suite</div>
          <h1 className="serif" style={{ fontSize: "clamp(38px, 5vw, 60px)", fontWeight: 400, margin: "12px 0 16px" }}>
            Two connected systems.<br />One transparent boundary.
          </h1>
          <p style={{ maxWidth: 660, fontSize: 15, lineHeight: 1.75, color: "#4e3c31" }}>
            ACO separates the open-source Python orchestration runtime from the authenticated developer Control Plane, so
            teams can develop locally without an account and scale into PostgreSQL-backed durable execution.
          </p>
        </div>
      </section>

      <section className="section">
        <div className="container" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 20 }}>
          <div className="card" style={{ padding: 28 }}>
            <div className="feature-icon"><Workflow size={18} /></div>
            <h2 className="serif" style={{ fontSize: 28, fontWeight: 400, margin: "0 0 10px" }}>A. ACO Framework</h2>
            <p className="muted" style={{ fontSize: 13.5, lineHeight: 1.75 }}>
              Installable Python library (`aco-framework`) owning agent execution, orchestrator hierarchies, cognitive
              planning, DAG validation, priority scheduling, memory, checkpoints, and strategy adaptation.
            </p>
            <ul style={{ paddingLeft: 18, marginTop: 16, fontSize: 13, lineHeight: 1.9, color: "var(--muted)" }}>
              <li>Zero dependency on external agent orchestration wrappers</li>
              <li>Async-first Engine, Agent, Orchestrator, Workflow, Tool primitives</li>
              <li>OpenAI, Anthropic, Google Gemini, Ollama & OpenAI-compatible adapters</li>
              <li>SSRF-safe HTTP client, path-restricted file reader, MCP & A2A bridges</li>
            </ul>
          </div>

          <div className="card" style={{ padding: 28 }}>
            <div className="feature-icon"><Layers3 size={18} /></div>
            <h2 className="serif" style={{ fontSize: 28, fontWeight: 400, margin: "0 0 10px" }}>B. ACO Control Plane</h2>
            <p className="muted" style={{ fontSize: 13.5, lineHeight: 1.75 }}>
              Authenticated FastAPI + Next.js platform backed by PostgreSQL Row-Level Security, Redis Streams, and a
              transactional outbox for fleet execution monitoring and team governance.
            </p>
            <ul style={{ paddingLeft: 18, marginTop: 16, fontSize: 13, lineHeight: 1.9, color: "var(--muted)" }}>
              <li>Argon2id auth, TOTP MFA, session & refresh token rotation, RBAC</li>
              <li>Visual DAG workflow studio, SSE live execution logs & checkpoints</li>
              <li>Envelope-encrypted model credentials and scoped project API keys</li>
              <li>Tenant-isolated memory explorer, evaluations, analytics & audit logs</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="section" style={{ background: "var(--beige)" }}>
        <div className="container" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 20, flexWrap: "wrap" }}>
          <div style={{ display: "flex", gap: 14, alignItems: "center" }}>
            <Shield size={24} color="var(--accent)" />
            <div>
              <strong style={{ fontSize: 15 }}>Production-oriented security & durability</strong>
              <div className="muted" style={{ fontSize: 13 }}>Every mutation is RBAC-checked, audited, and backed by PostgreSQL.</div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 10 }}>
            <Link href="/framework" className="btn btn-secondary">Explore Framework</Link>
            <Link href="/sign-up" className="btn btn-primary">Create Workspace <ArrowRight size={14} /></Link>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
