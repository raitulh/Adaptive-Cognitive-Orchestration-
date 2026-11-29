import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function ArchitecturePage() {
  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container">
          <div className="eyebrow">System Architecture</div>
          <h1 className="serif" style={{ fontSize: "clamp(36px, 5vw, 54px)", fontWeight: 400, margin: "12px 0 14px" }}>
            Authoritative PostgreSQL state.<br />Independent async runtime.
          </h1>
          <p className="muted" style={{ maxWidth: 700, fontSize: 14.5, lineHeight: 1.8 }}>
            ACO never uses Redis as its sole source of truth. Execution state, task graphs, checkpoints, and transactional
            outbox records commit atomically in PostgreSQL with Row-Level Security, while Redis Streams accelerates
            worker notification and live SSE delivery.
          </p>

          <div className="card" style={{ padding: 30, marginTop: 32, background: "var(--beige)" }}>
            <div style={{ display: "grid", gap: 16 }}>
              <div className="card" style={{ padding: 18, textAlign: "center", background: "linear-gradient(110deg, #f7e7dd, #fff7ef)" }}>
                <strong>1. Control Plane & SDK Ingress (FastAPI + Next.js)</strong>
                <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                  Argon2id + HttpOnly Sessions + CSRF + Scoped API Keys + RBAC + Rate Limiting
                </div>
              </div>
              <div style={{ textAlign: "center", color: "var(--accent)", fontWeight: 700 }}>↓ Transactional Commit (Execution + JobQueue + TransactionalOutbox)</div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 14 }}>
                <div className="card" style={{ padding: 18 }}>
                  <strong>PostgreSQL 16 + pgvector</strong>
                  <div className="muted" style={{ fontSize: 12, marginTop: 5 }}>
                    54 tables, Row-Level Security, FOR UPDATE SKIP LOCKED leases, full-text GIN + embeddings.
                  </div>
                </div>
                <div className="card" style={{ padding: 18 }}>
                  <strong>Redis Streams & Cache</strong>
                  <div className="muted" style={{ fontSize: 12, marginTop: 5 }}>
                    Distributed rate limiting, low-latency event streams (`aco:events:*`), and worker wakeup.
                  </div>
                </div>
                <div className="card" style={{ padding: 18 }}>
                  <strong>S3-Compatible Artifacts</strong>
                  <div className="muted" style={{ fontSize: 12, marginTop: 5 }}>
                    Offloads execution result payloads and checkpoint snapshots with local filesystem fallback.
                  </div>
                </div>
              </div>
              <div style={{ textAlign: "center", color: "var(--accent)", fontWeight: 700 }}>↓ Claimed with Leases & Fencing Tokens</div>
              <div className="card" style={{ padding: 18, textAlign: "center" }}>
                <strong>ACO Worker & Scheduler + Independent Core Runtime</strong>
                <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                  Cognitive Core → Meta-Orchestrator → Priority DAG Scheduler → Agent Runtime → Recovery & Verification
                </div>
              </div>
            </div>
          </div>

          <div style={{ marginTop: 28, display: "flex", gap: 12 }}>
            <Link href="/docs/architecture/overview" className="btn btn-primary">Read Architecture Docs <ArrowRight size={14} /></Link>
            <Link href="/docs/deployment/production" className="btn btn-secondary">Deployment Guide</Link>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
