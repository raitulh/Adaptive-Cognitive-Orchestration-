"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  BookOpen,
  Boxes,
  Bell,
  Database,
  Folder,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  LineChart,
  LogOut,
  Menu,
  Plug,
  Search,
  Settings,
  Terminal,
  Users,
  Workflow,
  X,
} from "lucide-react";
import { api, NotificationItem } from "@/lib/api";
import { WorkspaceProvider, useWorkspace } from "@/components/WorkspaceContext";

const mainNav = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
  { href: "/dashboard/projects", label: "Projects", icon: Folder },
  { href: "/dashboard/orchestrators", label: "Orchestrators", icon: GitBranch },
  { href: "/dashboard/agents", label: "Agents", icon: Terminal },
  { href: "/dashboard/workflows", label: "Workflows", icon: Workflow },
  { href: "/dashboard/executions", label: "Executions", icon: Activity },
];

const platformNav = [
  { href: "/dashboard/memory", label: "Memory", icon: Database },
  { href: "/dashboard/tools", label: "Tools", icon: Plug },
  { href: "/dashboard/models", label: "Models", icon: Boxes },
  { href: "/dashboard/evaluations", label: "Evaluations", icon: BarChart3 },
  { href: "/dashboard/analytics", label: "Analytics", icon: LineChart },
  { href: "/dashboard/api-keys", label: "API Keys", icon: KeyRound },
  { href: "/dashboard/team", label: "Team", icon: Users },
  { href: "/docs", label: "Documentation", icon: BookOpen },
  { href: "/dashboard/settings", label: "Settings", icon: Settings },
];

type SearchResults = {
  projects: { id: string; name: string }[];
  agents: { id: string; name: string; role: string }[];
  orchestrators: { id: string; name: string; strategy: string }[];
  workflows: { id: string; name: string }[];
  executions: { id: string; input: string; status: string }[];
};

function ShellInner({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { me, projects, projectId, setProjectId, environment, setEnvironment, switchOrganization, loading } =
    useWorkspace();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResults | null>(null);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!me) return;
    api<NotificationItem[]>("/api/v1/notifications").then(setNotifications).catch(() => {});
  }, [me]);

  useEffect(() => {
    if (!searchOpen || !searchQuery.trim()) {
      setSearchResults(null);
      return;
    }
    const timer = setTimeout(() => {
      api<SearchResults>(`/api/v1/search?q=${encodeURIComponent(searchQuery)}`)
        .then(setSearchResults)
        .catch(() => {});
    }, 180);
    return () => clearTimeout(timer);
  }, [searchOpen, searchQuery]);

  async function signOut() {
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } finally {
      router.replace("/sign-in");
    }
  }

  async function markRead(id: string) {
    await api(`/api/v1/notifications/${id}/read`, { method: "POST" });
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
  }

  if (loading) {
    return (
      <div className="auth-form-side" style={{ minHeight: "100vh" }}>
        <div className="card" style={{ padding: 28 }}>Opening your ACO control plane…</div>
      </div>
    );
  }
  if (!me) return null;

  const unreadCount = notifications.filter((n) => !n.read).length;

  const renderLinks = (items: typeof mainNav) => (
    <>
      {items.map((item) => {
        const Icon = item.icon;
        const active =
          pathname === item.href || (item.href !== "/dashboard" && item.href !== "/docs" && pathname.startsWith(item.href));
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`side-link ${active ? "active" : ""}`}
            onClick={() => setMobileOpen(false)}
          >
            <Icon size={16} />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </>
  );

  return (
    <div className="dashboard-shell">
      <aside className="sidebar" aria-label="Dashboard sidebar">
        <Link href="/" className="brand">
          <span className="brand-mark">A</span>
          <span className="brand-word">ACO</span>
        </Link>
        <div className="nav-section">Workspace</div>
        {renderLinks(mainNav)}
        <div className="nav-section" style={{ marginTop: 14 }}>
          Platform
        </div>
        {renderLinks(platformNav)}
        <div style={{ marginTop: "auto", borderTop: "1px solid #ffffff1c", padding: "14px 8px 0" }}>
          <div className="sidebar-footer-text" style={{ fontSize: 12, color: "#fff0e0", fontWeight: 700 }}>
            {me.user.full_name}
          </div>
          <div className="sidebar-footer-text" style={{ fontSize: 10, color: "#b9a99a", marginTop: 3 }}>
            {me.organization.name} · {me.role}
          </div>
          <button
            type="button"
            className="side-link"
            onClick={signOut}
            style={{ border: 0, background: "transparent", width: "100%", marginTop: 10 }}
          >
            <LogOut size={15} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      {mobileOpen && (
        <div className="modal-backdrop" onClick={() => setMobileOpen(false)} style={{ justifyItems: "start", padding: 0 }}>
          <div
            style={{ width: 250, minHeight: "100vh", background: "#211d19", color: "#f7eee3", padding: 20 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 18 }}>
              <span className="brand">
                <span className="brand-mark">A</span>ACO
              </span>
              <button type="button" onClick={() => setMobileOpen(false)} style={{ background: "transparent", border: 0, color: "#fff" }}>
                <X size={18} />
              </button>
            </div>
            {renderLinks(mainNav)}
            <div className="nav-section" style={{ marginTop: 14 }}>Platform</div>
            {renderLinks(platformNav)}
          </div>
        </div>
      )}

      <main className="dash-main">
        <header className="dash-topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm mobile-menu-btn"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
            >
              <Menu size={16} />
            </button>

            <select
              aria-label="Switch organization"
              className="input"
              style={{ width: 170, padding: "6px 10px", fontSize: 12 }}
              value={me.organization.id}
              onChange={(e) => switchOrganization(e.target.value)}
            >
              {me.organizations.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Switch project"
              className="input"
              style={{ width: 165, padding: "6px 10px", fontSize: 12 }}
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
            >
              <option value="">All projects</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Environment"
              className="input"
              style={{ width: 130, padding: "6px 10px", fontSize: 12 }}
              value={environment}
              onChange={(e) => setEnvironment(e.target.value)}
            >
              <option value="development">development</option>
              <option value="staging">staging</option>
              <option value="production">production</option>
            </select>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10, position: "relative" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setSearchOpen(true)}
              aria-label="Global command search"
            >
              <Search size={13} /> Search <span className="muted" style={{ fontSize: 10 }}>Ctrl+K</span>
            </button>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setNotifOpen((prev) => !prev)}
              aria-label="Notifications"
            >
              <Bell size={14} />
              {unreadCount > 0 && (
                <span style={{ background: "var(--peach)", color: "#281b16", borderRadius: 99, padding: "1px 6px", fontSize: 10, fontWeight: 700 }}>
                  {unreadCount}
                </span>
              )}
            </button>

            <Link
              href="/dashboard/settings"
              title={`${me.user.full_name} (${me.user.email})`}
              style={{
                width: 32,
                height: 32,
                borderRadius: 99,
                background: "linear-gradient(135deg, #f4c6c3, #f2a078)",
                display: "grid",
                placeItems: "center",
                fontSize: 12,
                fontWeight: 800,
              }}
            >
              {me.user.full_name.slice(0, 1).toUpperCase()}
            </Link>

            {notifOpen && (
              <div
                className="card"
                style={{
                  position: "absolute",
                  right: 0,
                  top: 46,
                  width: 320,
                  padding: 16,
                  zIndex: 30,
                  maxHeight: 360,
                  overflowY: "auto",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 10 }}>
                  <strong style={{ fontSize: 13 }}>Notifications</strong>
                  <button type="button" onClick={() => setNotifOpen(false)} style={{ border: 0, background: "transparent" }}>
                    <X size={14} />
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <p className="muted" style={{ fontSize: 12 }}>No notifications yet.</p>
                ) : (
                  <div style={{ display: "grid", gap: 8 }}>
                    {notifications.map((n) => (
                      <div
                        key={n.id}
                        style={{
                          padding: 10,
                          borderRadius: 10,
                          border: "1px solid var(--line)",
                          background: n.read ? "var(--surface)" : "#fdf1e8",
                        }}
                      >
                        <div style={{ fontSize: 12, fontWeight: 700 }}>{n.title}</div>
                        <div className="muted" style={{ fontSize: 11, marginTop: 3 }}>{n.body}</div>
                        {!n.read && (
                          <button
                            type="button"
                            onClick={() => markRead(n.id)}
                            style={{ marginTop: 6, fontSize: 11, color: "var(--accent)", background: "transparent", border: 0, padding: 0 }}
                          >
                            Mark read
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </header>

        <div className="dash-content">{children}</div>
      </main>

      {searchOpen && (
        <div className="modal-backdrop" onClick={() => setSearchOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <Search size={16} color="var(--muted)" />
              <input
                autoFocus
                className="input"
                placeholder="Search projects, agents, orchestrators, workflows, executions…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSearchOpen(false)}>
                Esc
              </button>
            </div>
            {searchResults && (
              <div style={{ display: "grid", gap: 12, marginTop: 16, fontSize: 12.5 }}>
                {searchResults.projects.length > 0 && (
                  <div>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>Projects</div>
                    {searchResults.projects.map((p) => (
                      <Link key={p.id} href="/dashboard/projects" onClick={() => setSearchOpen(false)} style={{ display: "block", padding: "5px 0" }}>
                        {p.name}
                      </Link>
                    ))}
                  </div>
                )}
                {searchResults.agents.length > 0 && (
                  <div>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>Agents</div>
                    {searchResults.agents.map((a) => (
                      <Link key={a.id} href="/dashboard/agents" onClick={() => setSearchOpen(false)} style={{ display: "block", padding: "5px 0" }}>
                        {a.name} — <span className="muted">{a.role}</span>
                      </Link>
                    ))}
                  </div>
                )}
                {searchResults.orchestrators.length > 0 && (
                  <div>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>Orchestrators</div>
                    {searchResults.orchestrators.map((o) => (
                      <Link key={o.id} href="/dashboard/orchestrators" onClick={() => setSearchOpen(false)} style={{ display: "block", padding: "5px 0" }}>
                        {o.name} ({o.strategy})
                      </Link>
                    ))}
                  </div>
                )}
                {searchResults.workflows.length > 0 && (
                  <div>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>Workflows</div>
                    {searchResults.workflows.map((w) => (
                      <Link key={w.id} href="/dashboard/workflows" onClick={() => setSearchOpen(false)} style={{ display: "block", padding: "5px 0" }}>
                        {w.name}
                      </Link>
                    ))}
                  </div>
                )}
                {searchResults.executions.length > 0 && (
                  <div>
                    <div className="eyebrow" style={{ marginBottom: 6 }}>Executions</div>
                    {searchResults.executions.map((ex) => (
                      <Link key={ex.id} href={`/dashboard/executions?id=${ex.id}`} onClick={() => setSearchOpen(false)} style={{ display: "block", padding: "5px 0" }}>
                        <code>{ex.id.slice(0, 8)}</code> · {ex.status} · {ex.input}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function DashboardShell({ children }: { children: ReactNode }) {
  return (
    <WorkspaceProvider>
      <ShellInner>{children}</ShellInner>
    </WorkspaceProvider>
  );
}
