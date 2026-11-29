"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight, Boxes, Clock, Folder, Plus, Terminal } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ExecutionItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type Overview = {
  projects: number;
  agents: number;
  orchestrators: number;
  executions: number;
  completed: number;
  failed: number;
  queued: number;
  running: number;
  waiting_approval: number;
  avg_duration_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
  recent_executions: ExecutionItem[];
  trend: { date: string; total: number; completed: number; failed: number }[];
};

export default function DashboardHome() {
  const { projectId } = useWorkspace();
  const [days, setDays] = useState(30);

  const { data, isLoading, error } = useQuery({
    queryKey: ["overview", projectId, days],
    queryFn: () =>
      api<Overview>(`/api/v1/dashboard/overview?days=${days}${projectId ? `&project_id=${projectId}` : ""}`),
  });

  const stats = [
    { label: "Projects", value: data?.projects ?? 0, icon: Folder },
    { label: "Active Agents", value: data?.agents ?? 0, icon: Terminal },
    { label: "Orchestrators", value: data?.orchestrators ?? 0, icon: Boxes },
    { label: "Total Executions", value: data?.executions ?? 0, icon: Activity },
  ];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Workspace Overview</div>
          <h1 className="dash-title" style={{ marginTop: 6 }}>
            Good work starts with a clear view.
          </h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Real-time metrics aggregated directly from persisted PostgreSQL execution records.
          </p>
        </div>
        <div style={{ display: "flex", gap: 9, alignItems: "center" }}>
          <select
            aria-label="Date range"
            className="input"
            style={{ width: 135 }}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <Link className="btn btn-primary" href="/dashboard/projects">
            <Plus size={14} /> New project
          </Link>
        </div>
      </div>

      {error && <div className="error" style={{ marginTop: 16 }}>{error instanceof Error ? error.message : "Failed to load overview"}</div>}

      <div className="stats-grid" style={{ marginTop: 24 }}>
        {stats.map(({ label, value, icon: Icon }) => (
          <div className="card stat-card" key={label}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>{label}</span>
              <Icon size={16} color="var(--accent)" />
            </div>
            <strong>{isLoading ? "—" : value}</strong>
          </div>
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 14, marginTop: 14 }}>
        <div className="card" style={{ padding: 16 }}>
          <span className="muted" style={{ fontSize: 11 }}>Average Duration</span>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 6 }}>
            <Clock size={16} color="var(--accent)" />
            <strong style={{ fontSize: 20 }}>
              {isLoading ? "—" : `${Math.round(data?.avg_duration_ms ?? 0)} ms`}
            </strong>
          </div>
        </div>
        <div className="card" style={{ padding: 16 }}>
          <span className="muted" style={{ fontSize: 11 }}>Succeeded / Failed</span>
          <div style={{ marginTop: 6, fontSize: 20, fontWeight: 600 }}>
            <span style={{ color: "var(--success)" }}>{data?.completed ?? 0}</span> /{" "}
            <span style={{ color: "var(--danger)" }}>{data?.failed ?? 0}</span>
          </div>
        </div>
        <div className="card" style={{ padding: 16 }}>
          <span className="muted" style={{ fontSize: 11 }}>Tokens Tracked</span>
          <div style={{ marginTop: 6, fontSize: 20, fontWeight: 600 }}>
            {(data?.total_tokens ?? 0).toLocaleString()}
          </div>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1.25fr 0.75fr", gap: 16, marginTop: 18 }}>
        <section className="card" style={{ padding: 22 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <div>
              <strong style={{ fontSize: 14 }}>Execution Activity Trend</strong>
              <p className="muted" style={{ fontSize: 11, margin: "4px 0 0" }}>
                Daily execution throughput over the selected window.
              </p>
            </div>
            <Link href="/dashboard/analytics" style={{ fontSize: 12, color: "var(--accent)" }}>
              Full analytics <ArrowUpRight size={12} style={{ display: "inline" }} />
            </Link>
          </div>
          {data?.trend && data.trend.length > 0 ? (
            <div style={{ height: 220 }}>
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.trend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E7DCCF" />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#74675D" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#74675D" }} />
                  <Tooltip />
                  <Area type="monotone" dataKey="completed" stroke="#737A67" fill="#e9efe4" strokeWidth={2} />
                  <Area type="monotone" dataKey="failed" stroke="#A44A45" fill="#f9e9e7" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div style={{ padding: "48px 12px", textAlign: "center" }}>
              <p className="muted" style={{ fontSize: 12.5 }}>No executions recorded in this window yet.</p>
            </div>
          )}
        </section>

        <aside className="card" style={{ padding: 22 }}>
          <strong style={{ fontSize: 14 }}>Execution Health</strong>
          <p className="muted" style={{ fontSize: 11, margin: "4px 0 18px" }}>
            Status breakdown across persisted records.
          </p>
          <div style={{ display: "grid", gap: 15 }}>
            {[
              { name: "Completed", n: data?.completed ?? 0, color: "#737A67" },
              { name: "Running", n: data?.running ?? 0, color: "#D18C61" },
              { name: "Queued", n: data?.queued ?? 0, color: "#B7A99A" },
              { name: "Waiting Approval", n: data?.waiting_approval ?? 0, color: "#D4A048" },
              { name: "Failed", n: data?.failed ?? 0, color: "#A44A45" },
            ].map((item) => (
              <div key={item.name}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 6 }}>
                  <span className="muted">{item.name}</span>
                  <b>{item.n}</b>
                </div>
                <div style={{ height: 6, background: "#eee7dd", borderRadius: 20, overflow: "hidden" }}>
                  <div
                    style={{
                      height: "100%",
                      width: `${data?.executions ? Math.round((item.n / data.executions) * 100) : 0}%`,
                      background: item.color,
                      borderRadius: 20,
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        </aside>
      </div>

      <section className="card" style={{ padding: 22, marginTop: 18 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
          <strong style={{ fontSize: 14 }}>Recent Executions</strong>
          <Link href="/dashboard/executions" style={{ fontSize: 12, color: "var(--accent)" }}>
            Inspect all <ArrowUpRight size={12} style={{ display: "inline" }} />
          </Link>
        </div>
        {data?.recent_executions?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>EXECUTION</th>
                  <th>STRATEGY</th>
                  <th>STATUS</th>
                  <th>DURATION</th>
                  <th>CREATED</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_executions.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <Link href={`/dashboard/executions?id=${row.id}`} style={{ fontWeight: 700 }}>
                        {row.id.slice(0, 8)}…
                      </Link>
                      <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>{row.input.slice(0, 64)}</div>
                    </td>
                    <td>{row.strategy || "—"}</td>
                    <td><span className={`status ${row.status}`}>{row.status.replace("_", " ")}</span></td>
                    <td className="muted">{row.duration_ms ? `${Math.round(row.duration_ms)} ms` : "—"}</td>
                    <td className="muted">{new Date(row.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ padding: "32px 10px", textAlign: "center" }}>
            <Activity size={24} color="var(--accent)" style={{ margin: "0 auto 8px" }} />
            <p style={{ fontSize: 13, fontWeight: 700, margin: 0 }}>No executions yet</p>
            <p className="muted" style={{ fontSize: 12, marginTop: 4 }}>
              Create a project, configure agents and an orchestrator, then run your first task.
            </p>
            <Link href="/dashboard/agents" className="btn btn-secondary btn-sm" style={{ marginTop: 10 }}>
              Configure Agents
            </Link>
          </div>
        )}
      </section>
    </>
  );
}
