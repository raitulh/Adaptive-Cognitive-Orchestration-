"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { CodeBlock, SiteFooter, SiteNav } from "@/components/SiteChrome";
import { DOC_PAGES, DocPageEntry } from "@/lib/docs-catalog";

export function DocsIndexClient() {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return DOC_PAGES;
    return DOC_PAGES.filter(
      (p) =>
        p.title.toLowerCase().includes(q) ||
        p.lead.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        p.sections.some((s) => s.title.toLowerCase().includes(q) || s.body.toLowerCase().includes(q))
    );
  }, [query]);

  const categories = Array.from(new Set(filtered.map((p) => p.category)));

  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container" style={{ maxWidth: 1080 }}>
          <div className="eyebrow">Developer Documentation</div>
          <h1 className="serif" style={{ fontSize: "clamp(36px, 5vw, 56px)", fontWeight: 400, margin: "10px 0 12px" }}>
            Build with the ACO runtime.
          </h1>
          <p className="muted" style={{ maxWidth: 680, fontSize: 14.5, lineHeight: 1.75 }}>
            Complete documentation for the independent Python orchestration core, cognitive DAG engine, memory system,
            adaptive learning policies, REST/SDK APIs, CLI, and production deployment.
          </p>

          <div style={{ position: "relative", maxWidth: 460, marginTop: 22 }}>
            <Search size={16} style={{ position: "absolute", left: 13, top: "50%", transform: "translateY(-50%)", color: "var(--muted)" }} />
            <input
              aria-label="Search documentation"
              className="input"
              style={{ paddingLeft: 38 }}
              placeholder="Search 26 documentation topics…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          <div style={{ display: "grid", gap: 32, marginTop: 34 }}>
            {categories.map((cat) => (
              <div key={cat}>
                <h2 className="serif" style={{ fontSize: 24, fontWeight: 400, margin: "0 0 14px" }}>{cat}</h2>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(250px, 1fr))", gap: 12 }}>
                  {filtered
                    .filter((p) => p.category === cat)
                    .map((page) => (
                      <Link key={page.slug} href={`/docs/${page.slug}`} className="card" style={{ padding: 18 }}>
                        <strong style={{ fontSize: 14 }}>{page.title}</strong>
                        <p className="muted" style={{ fontSize: 12, lineHeight: 1.6, margin: "6px 0 0" }}>
                          {page.lead}
                        </p>
                      </Link>
                    ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}

export function DocArticleView({ page }: { page: DocPageEntry }) {
  return (
    <main>
      <SiteNav />
      <section className="section" style={{ paddingTop: 48 }}>
        <div className="container" style={{ display: "grid", gridTemplateColumns: "240px minmax(0, 1fr)", gap: 34, alignItems: "start" }}>
          <aside className="card" style={{ padding: 16, position: "sticky", top: 20, maxHeight: "82vh", overflowY: "auto" }}>
            <div className="eyebrow" style={{ marginBottom: 10 }}>Documentation</div>
            <div style={{ display: "grid", gap: 4 }}>
              {DOC_PAGES.map((item) => {
                const active = item.slug === page.slug;
                return (
                  <Link
                    key={item.slug}
                    href={`/docs/${item.slug}`}
                    style={{
                      fontSize: 12,
                      padding: "6px 9px",
                      borderRadius: 8,
                      fontWeight: active ? 700 : 500,
                      background: active ? "var(--beige)" : "transparent",
                      color: active ? "var(--ink)" : "var(--muted)",
                    }}
                  >
                    {item.title}
                  </Link>
                );
              })}
            </div>
          </aside>

          <article>
            <div className="eyebrow">{page.category}</div>
            <h1 className="serif" style={{ fontSize: "clamp(34px, 5vw, 52px)", fontWeight: 400, margin: "10px 0 14px" }}>
              {page.title}
            </h1>
            <p className="muted" style={{ fontSize: 15, lineHeight: 1.8, maxWidth: 720 }}>
              {page.lead}
            </p>

            <div style={{ display: "grid", gap: 26, marginTop: 32 }}>
              {page.sections.map((section) => (
                <section key={section.title} style={{ borderTop: "1px solid var(--line)", paddingTop: 22 }}>
                  <h2 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: "0 0 10px" }}>
                    {section.title}
                  </h2>
                  <p className="muted" style={{ fontSize: 13.5, lineHeight: 1.85, whiteSpace: "pre-line", margin: "0 0 14px" }}>
                    {section.body}
                  </p>
                  {section.code && <CodeBlock title={section.codeTitle || "example.py"} code={section.code} />}
                </section>
              ))}
            </div>

            <div style={{ marginTop: 36 }}>
              <Link href="/docs" className="btn btn-secondary">
                ← All documentation topics
              </Link>
            </div>
          </article>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
