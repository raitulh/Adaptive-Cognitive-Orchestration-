import Link from "next/link";
import { ArrowRight, Check } from "lucide-react";
import { SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function PricingPage() {
  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container">
          <div className="eyebrow">Deployment & Licensing</div>
          <h1 className="serif" style={{ fontSize: "clamp(36px, 5vw, 54px)", fontWeight: 400, margin: "12px 0 14px" }}>
            Open source at the core.<br />Deploy on your own terms.
          </h1>
          <p className="muted" style={{ maxWidth: 640, fontSize: 14.5, lineHeight: 1.75 }}>
            ACO Framework is Apache-2.0 licensed. Self-host the full Python runtime, FastAPI control plane, PostgreSQL,
            and Next.js console with zero artificial lock-in.
          </p>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 20, marginTop: 34 }}>
            <div className="card" style={{ padding: 28 }}>
              <div className="pill">Apache-2.0 Open Source</div>
              <h2 className="serif" style={{ fontSize: 30, fontWeight: 400, margin: "14px 0 8px" }}>Self-Hosted Community</h2>
              <p className="muted" style={{ fontSize: 13 }}>Run the full framework & control plane in your own VPC or laptop.</p>
              <div style={{ display: "grid", gap: 10, margin: "20px 0 26px", fontSize: 13 }}>
                {[
                  "Full aco-framework Python SDK & CLI",
                  "PostgreSQL + pgvector + Redis + MinIO compose stack",
                  "Visual workflow editor & live SSE execution inspector",
                  "OpenAI, Anthropic, Gemini, Ollama, MCP & A2A adapters",
                  "Kubernetes manifests & OpenTelemetry exporter",
                ].map((item) => (
                  <div key={item} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <Check size={15} color="var(--success)" /> <span>{item}</span>
                  </div>
                ))}
              </div>
              <Link href="/docs/getting-started/quickstart" className="btn btn-secondary" style={{ width: "100%" }}>
                Self-Host Quickstart
              </Link>
            </div>

            <div className="card" style={{ padding: 28, background: "linear-gradient(145deg, #FFFDF9, #F5E6DC)" }}>
              <div className="pill">Multi-Tenant Control Plane</div>
              <h2 className="serif" style={{ fontSize: 30, fontWeight: 400, margin: "14px 0 8px" }}>Enterprise Self-Managed</h2>
              <p className="muted" style={{ fontSize: 13 }}>Designed for regulated teams operating multi-org deployments.</p>
              <div style={{ display: "grid", gap: 10, margin: "20px 0 26px", fontSize: 13 }}>
                {[
                  "PostgreSQL Row-Level Security (RLS) tenant isolation",
                  "Envelope-encrypted provider credentials & KMS integration",
                  "Role-based access control (Owner, Admin, Developer, Viewer)",
                  "TOTP MFA, session revocation & signed webhook deliveries",
                  "Approval-gated adaptive strategy rollouts & audit logs",
                ].map((item) => (
                  <div key={item} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <Check size={15} color="var(--accent)" /> <span>{item}</span>
                  </div>
                ))}
              </div>
              <Link href="/sign-up" className="btn btn-primary" style={{ width: "100%" }}>
                Launch Workspace <ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
