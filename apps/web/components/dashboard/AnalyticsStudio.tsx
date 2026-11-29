"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type ExecAnalytics = {
  by_status: { status: string; count: number }[];
  by_day: { date: string; total: number; completed: number; failed: number; avg_duration_ms: number }[];
};

type AgentAnalytics = { actor: string; calls: number; tokens: number; avg_latency_ms: number };
type ModelAnalytics = { provider: string; model: string; requests: number; input_tokens: number; output_tokens: number; cost_usd: number };
type StrategyAnalytics = { strategy: string; runs: number; success_rate: number; avg_reward: number; avg_latency_ms: number; avg_tokens: number };
type LearningReport = {
  feedback_count: number;
  learning_metrics: { regret?: number; selection_accuracy?: number; historical_learning_benefit?: number; policy_stability?: number };
  policy_versions: { id: string; version: number; status: string; created_at: string }[];
};

export function AnalyticsStudio() {
  const { projectId } = useWorkspace();
  const [days, setDays] = useState(30);
  const qs = `days=${days}${projectId ? `&project_id=${projectId}` : ""}`;

  const { data: execData } = useQuery({
    queryKey: ["analytics-exec", projectId, days],
    queryFn: () => api<ExecAnalytics>(`/api/v1/analytics/executions?${qs}`),
  });

  const { data: agentData = [] } = useQuery({
    queryKey: ["analytics-agents", projectId],
    queryFn: () => api<AgentAnalytics[]>(`/api/v1/analytics/agents${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const { data: modelData = [] } = useQuery({
    queryKey: ["analytics-models", projectId],
    queryFn: () => api<ModelAnalytics[]>(`/api/v1/analytics/models${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const { data: stratData = [] } = useQuery({
    queryKey: ["analytics-strategies"],
    queryFn: () => api<StrategyAnalytics[]>("/api/v1/analytics/strategies"),
  });

  const { data: learningReport } = useQuery({
    queryKey: ["learning-report"],
    queryFn: () => api<LearningReport>("/api/v1/learning/report"),
  });

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Observability & Metrics</div>
          <h1 className="dash-title">Analytics</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Execution trends, failure distribution, agent utilization, model consumption, and strategy effectiveness.
          </p>
        </div>
        <select aria-label="Time window" className="input" style={{ width: 150 }} value={days} onChange={(e) => setDays(Number(e.target.value))}>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 22 }}>
        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Execution Trends & Latency</strong>
          {execData?.by_day && execData.by_day.length > 0 ? (
            <div style={{ height: 240, marginTop: 14 }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={execData.by_day}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E7DCCF" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="completed" stroke="#737A67" strokeWidth={2} name="Completed" />
                  <Line type="monotone" dataKey="failed" stroke="#A44A45" strokeWidth={2} name="Failed" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="muted" style={{ padding: "48px 0", textAlign: "center", fontSize: 12.5 }}>No execution trend data yet.</p>
          )}
        </section>

        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Agent Utilization (Calls)</strong>
          {agentData.length > 0 ? (
            <div style={{ height: 240, marginTop: 14 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={agentData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E7DCCF" />
                  <XAxis dataKey="actor" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="calls" fill="#F2A078" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="muted" style={{ padding: "48px 0", textAlign: "center", fontSize: 12.5 }}>No agent execution steps recorded yet.</p>
          )}
        </section>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 16 }}>
        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Strategy Effectiveness</strong>
          {stratData.length === 0 ? (
            <p className="muted" style={{ fontSize: 12.5, marginTop: 14 }}>No strategy feedback recorded yet.</p>
          ) : (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="data-table">
                <thead>
                  <tr><th>STRATEGY</th><th>RUNS</th><th>SUCCESS</th><th>AVG REWARD</th><th>AVG LATENCY</th></tr>
                </thead>
                <tbody>
                  {stratData.map((s) => (
                    <tr key={s.strategy}>
                      <td><strong>{s.strategy}</strong></td>
                      <td>{s.runs}</td>
                      <td>{(s.success_rate * 100).toFixed(0)}%</td>
                      <td>{s.avg_reward}</td>
                      <td className="muted">{s.avg_latency_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Model & Token Usage</strong>
          {modelData.length === 0 ? (
            <p className="muted" style={{ fontSize: 12.5, marginTop: 14 }}>No token usage records yet.</p>
          ) : (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="data-table">
                <thead>
                  <tr><th>MODEL</th><th>REQUESTS</th><th>TOKENS</th><th>EST. COST</th></tr>
                </thead>
                <tbody>
                  {modelData.map((m) => (
                    <tr key={`${m.provider}-${m.model}`}>
                      <td><strong>{m.model}</strong> <span className="muted">({m.provider})</span></td>
                      <td>{m.requests}</td>
                      <td>{(m.input_tokens + m.output_tokens).toLocaleString()}</td>
                      <td className="muted">${m.cost_usd.toFixed(5)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {learningReport && (
        <section className="card" style={{ padding: 20, marginTop: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
            <strong style={{ fontSize: 14 }}>Adaptive Learning Policy Telemetry</strong>
            <span className="pill">{learningReport.feedback_count} recorded observations</span>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 12, marginTop: 12 }}>
            <div style={{ background: "var(--beige)", borderRadius: 10, padding: 12 }}>
              <div className="eyebrow">Regret</div>
              <strong style={{ fontSize: 18 }}>{learningReport.learning_metrics?.regret ?? "—"}</strong>
            </div>
            <div style={{ background: "var(--beige)", borderRadius: 10, padding: 12 }}>
              <div className="eyebrow">Selection Accuracy</div>
              <strong style={{ fontSize: 18 }}>{learningReport.learning_metrics?.selection_accuracy ?? "—"}</strong>
            </div>
            <div style={{ background: "var(--beige)", borderRadius: 10, padding: 12 }}>
              <div className="eyebrow">Policy Stability</div>
              <strong style={{ fontSize: 18 }}>{learningReport.learning_metrics?.policy_stability ?? "—"}</strong>
            </div>
            <div style={{ background: "var(--beige)", borderRadius: 10, padding: 12 }}>
              <div className="eyebrow">Policy Versions</div>
              <strong style={{ fontSize: 18 }}>{learningReport.policy_versions.length}</strong>
            </div>
          </div>
        </section>
      )}
    </>
  );
}
