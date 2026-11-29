import { SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function TermsPage() {
  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container" style={{ maxWidth: 820 }}>
          <div className="eyebrow">Governance</div>
          <h1 className="serif" style={{ fontSize: 44, fontWeight: 400, margin: "10px 0 18px" }}>Terms of Use</h1>
          <div className="card" style={{ padding: 28, display: "grid", gap: 14, fontSize: 14, lineHeight: 1.8 }}>
            <p>ACO Framework source code is distributed under the Apache-2.0 license. Refer to the repository LICENSE and SECURITY.md files for licensing and vulnerability disclosure rules.</p>
            <p>Operators deploying ACO are responsible for configuring production TLS, secret management keys, SMTP credentials, and appropriate tool permission scopes for agents.</p>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
