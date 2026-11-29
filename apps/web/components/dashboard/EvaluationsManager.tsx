"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, Play, Plus, RotateCcw, X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type Experiment = {
  id: string;
  name: string;
  baseline_strategy: string;
  candidate_strategy: string;
  results: { strategy_name: string; success_rate: number; avg_latency_ms: number; avg_tokens: number; quality_score: number; sample_size: number }[];
  created_at: string;
};

type PolicyItem = { id: string; name: string; version: number; status: string; approved_by?: string | null; created_at: string };
type BenchmarkReportItem = {
  id: string;
  name: string;
  seed: number;
  summary: { strategies?: { strategy: string; success_rate: number; mean_quality: number; mean_latency_ms: number }[] };
  research_questions: Record<string, Record<string, number | string | boolean>>;
  created_at: string;
};

export function EvaluationsManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [name, setName] = useState("Adaptive vs Sequential Benchmark");
  const [baseline, setBaseline] = useState("sequential");
  const [candidate, setCandidate] = useState("adaptive");
  const [casesText, setCasesText] = useState(
    JSON.stringify(
      [
        { id: "c1", category: "decomposition", task: "Analyze requirements; design modular DAG; validate constraints", agent_count: 3 },
        { id: "c2", category: "synthesis", task: "Compare sequential vs parallel scheduling trade-offs", agent_count: 2 },
      ],
      null,
      2
    )
  );
  const [error, setError] = useState("");

  const { data: experiments = [] } = useQuery({
    queryKey: ["evaluations", projectId],
    queryFn: () => api<Experiment[]>(`/api/v1/evaluations${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const { data: policies = [] } = useQuery({
    queryKey: ["strategies"],
    queryFn: () => api<PolicyItem[]>("/api/v1/strategies"),
  });

  const { data: benchmarks = [] } = useQuery({
    queryKey: ["benchmarks", projectId],
    queryFn: () => api<BenchmarkReportItem[]>(`/api/v1/benchmarks${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api("/api/v1/evaluations/run", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId,
          name,
          baseline_strategy: baseline,
          candidate_strategy: candidate,
          cases: JSON.parse(casesText),
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      await qc.invalidateQueries({ queryKey: ["evaluations"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Evaluation failed"),
  });

  const benchmarkMutation = useMutation({
    mutationFn: () =>
      api("/api/v1/benchmarks/run", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId,
          name: "RQ1-RQ6 Suite",
          strategies: ["sequential", "parallel", "supervisor", "reviewer_loop", "adaptive"],
          repetitions: 1,
          seed: 42,
        }),
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["benchmarks"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Benchmark failed"),
  });

  async function promotePolicy(id: string) {
    await api(`/api/v1/strategies/${id}/promote`, { method: "POST" });
    await qc.invalidateQueries({ queryKey: ["strategies"] });
  }

  async function rollbackPolicy(id: string) {
    await api(`/api/v1/strategies/${id}/rollback`, { method: "POST" });
    await qc.invalidateQueries({ queryKey: ["strategies"] });
  }

  function downloadBenchmark(b: BenchmarkReportItem) {
    const blob = new Blob([JSON.stringify(b, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `aco-benchmark-${b.id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const latest = experiments[0];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Benchmark & Evaluation Studio</div>
          <h1 className="dash-title">Evaluations & Benchmarks</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Compare baseline strategies, run reproducible RQ1–RQ6 suites, download artifacts, and govern policy promotion or rollback.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!projectId || benchmarkMutation.isPending}
            onClick={() => { setError(""); benchmarkMutation.mutate(); }}
          >
            <Play size={14} /> {benchmarkMutation.isPending ? "Running RQ1–RQ6…" : "Run RQ1–RQ6 Benchmark"}
          </button>
          <button type="button" className="btn btn-primary" disabled={!projectId} onClick={() => { setError(""); setModal(true); }}>
            <Plus size={14} /> Run evaluation
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginTop: 12 }}>{error}</div>}

      {latest && latest.results.length > 0 && (
        <section className="card" style={{ padding: 22, marginTop: 20 }}>
          <strong style={{ fontSize: 14 }}>Latest Comparison: {latest.name}</strong>
          <div style={{ height: 220, marginTop: 14 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={latest.results}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E7DCCF" />
                <XAxis dataKey="strategy_name" />
                <YAxis domain={[0, 1]} />
                <Tooltip />
                <Bar dataKey="quality_score" fill="#A56A45" name="Quality Score" radius={[6, 6, 0, 0]} />
                <Bar dataKey="success_rate" fill="#737A67" name="Success Rate" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "1.2fr 0.8fr", gap: 16, marginTop: 18 }}>
        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Experiment & Benchmark Runs</strong>
          {experiments.length === 0 && benchmarks.length === 0 ? (
            <p className="muted" style={{ fontSize: 12.5, marginTop: 14 }}>No evaluation runs yet. Run one to compare strategies.</p>
          ) : (
            <div style={{ display: "grid", gap: 12, marginTop: 14 }}>
              {benchmarks.map((b) => (
                <div key={b.id} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 14, background: "var(--beige)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13 }}>
                    <strong>{b.name} (seed={b.seed})</strong>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadBenchmark(b)}>
                      <Download size={12} /> JSON Report
                    </button>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8, marginTop: 10 }}>
                    {(b.summary?.strategies || []).map((st) => (
                      <div key={st.strategy} style={{ background: "var(--surface)", borderRadius: 8, padding: 8, fontSize: 11.5 }}>
                        <strong>{st.strategy}</strong>
                        <div className="muted">Quality {(st.mean_quality * 100).toFixed(0)}% · {st.mean_latency_ms}ms</div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
              {experiments.map((exp) => (
                <div key={exp.id} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 14 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                    <strong>{exp.name}</strong>
                    <span className="muted" style={{ fontSize: 11 }}>{new Date(exp.created_at).toLocaleString()}</span>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 10 }}>
                    {exp.results.map((r) => (
                      <div key={r.strategy_name} style={{ background: "var(--beige)", borderRadius: 10, padding: 10, fontSize: 12 }}>
                        <strong>{r.strategy_name}</strong>
                        <div className="muted" style={{ marginTop: 4 }}>
                          Quality: {(r.quality_score * 100).toFixed(1)}% · Success: {(r.success_rate * 100).toFixed(0)}% · Latency: {r.avg_latency_ms}ms
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Strategy Policy Registry</strong>
          <p className="muted" style={{ fontSize: 11.5, marginTop: 4 }}>
            Policy updates require explicit operator approval before promotion and support safe rollback.
          </p>
          <div style={{ display: "grid", gap: 10, marginTop: 14 }}>
            {policies.map((p) => (
              <div key={p.id} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <div>
                  <strong style={{ fontSize: 12.5 }}>{p.name} v{p.version}</strong>
                  <div className="muted" style={{ fontSize: 11 }}>{p.status}</div>
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  {p.status === "candidate" && (
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => promotePolicy(p.id)}>
                      <Check size={12} /> Promote
                    </button>
                  )}
                  {p.status === "rolled_back" && (
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => rollbackPolicy(p.id)}>
                      <RotateCcw size={12} /> Restore
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Run Evaluation</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={(e: FormEvent) => { e.preventDefault(); setError(""); runMutation.mutate(); }}>
              <div>
                <label className="label">Experiment Name</label>
                <input className="input" required value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Baseline Strategy</label>
                  <select className="input" value={baseline} onChange={(e) => setBaseline(e.target.value)}>
                    <option value="sequential">sequential</option>
                    <option value="parallel">parallel</option>
                    <option value="supervisor">supervisor</option>
                    <option value="reviewer_loop">reviewer_loop</option>
                  </select>
                </div>
                <div>
                  <label className="label">Candidate Strategy</label>
                  <select className="input" value={candidate} onChange={(e) => setCandidate(e.target.value)}>
                    <option value="adaptive">adaptive</option>
                    <option value="supervisor">supervisor</option>
                    <option value="reviewer_loop">reviewer_loop</option>
                    <option value="parallel">parallel</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="label">Test Cases (JSON Array)</label>
                <textarea className="input" rows={6} style={{ fontSize: 12 }} value={casesText} onChange={(e) => setCasesText(e.target.value)} />
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={runMutation.isPending}>
                <Play size={13} /> {runMutation.isPending ? "Running benchmark…" : "Run Comparison"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
