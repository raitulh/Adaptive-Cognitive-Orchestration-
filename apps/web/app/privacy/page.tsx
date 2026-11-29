import { SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function PrivacyPage() {
  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container" style={{ maxWidth: 820 }}>
          <div className="eyebrow">Governance</div>
          <h1 className="serif" style={{ fontSize: 44, fontWeight: 400, margin: "10px 0 18px" }}>Privacy & Data Isolation</h1>
          <div className="card" style={{ padding: 28, display: "grid", gap: 14, fontSize: 14, lineHeight: 1.8 }}>
            <p>ACO enforces strict organization-scoped isolation across projects, agents, executions, memory items, and encrypted model credentials.</p>
            <p>Passwords are hashed with Argon2id. API keys are HMAC-SHA256 hashed at rest and displayed once upon creation. Stored model credentials are envelope-encrypted and never returned to browser clients.</p>
            <p>Structured logs and telemetry spans apply secret redaction filters to avoid recording raw credentials or bearer tokens.</p>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
