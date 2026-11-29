"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch, Plus, Save, Trash2, X } from "lucide-react";
import { AgentItem, api, OrchestratorItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type TopologyResponse = {
  live_graph: {
    nodes: { id: string; kind: string; label: string; strategy?: string; role?: string }[];
    edges: { source: string; target: string; relation: string }[];
  };
  saved_topologies: { id: string; name: string; strategy: string; created_at: string }[];
};

type CoordinationSummary = {
  events: { id: string; execution_id: string; event_type: string; conflict_resolution_mode?: string; created_at: string }[];
  delegations: { id: string; execution_id: string; task_summary: string; status: string; created_at: string }[];
};

export function OrchestratorsManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [name, setName] = useState("");
  const [strategy, setStrategy] = useState("adaptive");
  const [maxConcurrency, setMaxConcurrency] = useState(4);
  const [failurePolicy, setFailurePolicy] = useState("fail_fast");
  const [delegationEnabled, setDelegationEnabled] = useState(true);
  const [adaptive, setAdaptive] = useState(true);
  const [agentIds, setAgentIds] = useState<string[]>([]);
  const [childIds, setChildIds] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [topoMsg, setTopoMsg] = useState("");

  const { data: orchestrators = [], isLoading } = useQuery({
    queryKey: ["orchestrators", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<OrchestratorItem[]>(`/api/v1/projects/${projectId}/orchestrators`),
  });

  const { data: agents = [] } = useQuery({
    queryKey: ["agents", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<AgentItem[]>(`/api/v1/projects/${projectId}/agents`),
  });

  const { data: topology } = useQuery({
    queryKey: ["topologies", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<TopologyResponse>(`/api/v1/projects/${projectId}/topologies`),
  });

  const { data: coordination } = useQuery({
    queryKey: ["coordination-events", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<CoordinationSummary>(`/api/v1/projects/${projectId}/coordination-events`),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}/orchestrators`, {
        method: "POST",
        body: JSON.stringify({
          name,
          strategy,
          config: {
            agent_ids: agentIds,
            child_orchestrator_ids: childIds,
            max_concurrency: maxConcurrency,
            adaptive,
            delegation_enabled: delegationEnabled,
            failure_policy: failurePolicy,
          },
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      await qc.invalidateQueries({ queryKey: ["orchestrators", projectId] });
      await qc.invalidateQueries({ queryKey: ["topologies", projectId] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to create orchestrator"),
  });

  const saveTopologyMutation = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}/topologies`, {
        method: "POST",
        body: JSON.stringify({
          name: `Snapshot ${new Date().toLocaleTimeString()}`,
          strategy: orchestrators[0]?.strategy || "hierarchical",
          root_orchestrator_id: orchestrators[0]?.id || null,
          graph_json: topology?.live_graph || {},
        }),
      }),
    onSuccess: async () => {
      setTopoMsg("Saved topology snapshot.");
      await qc.invalidateQueries({ queryKey: ["topologies", projectId] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/orchestrators/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["orchestrators", projectId] });
      await qc.invalidateQueries({ queryKey: ["topologies", projectId] });
    },
  });

  function openCreate() {
    setError("");
    setName("");
    setStrategy("adaptive");
    setMaxConcurrency(4);
    setFailurePolicy("fail_fast");
    setDelegationEnabled(true);
    setAdaptive(true);
    setAgentIds(agents[0] ? [agents[0].id] : []);
    setChildIds([]);
    setModal(true);
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Orchestration Studio</div>
          <h1 className="dash-title">Orchestrators & Topologies</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Compose hierarchical teams, delegation links, and conflict-resolution policies with live graph visualization.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!projectId || saveTopologyMutation.isPending}
            onClick={() => saveTopologyMutation.mutate()}
          >
            <Save size={14} /> Save Topology Snapshot
          </button>
          <button type="button" className="btn btn-primary" disabled={!projectId} onClick={openCreate}>
            <Plus size={14} /> Create orchestrator
          </button>
        </div>
      </div>

      {topoMsg && <div className="pill" style={{ marginTop: 12 }}>{topoMsg}</div>}

      <section className="card" style={{ marginTop: 20, padding: 20 }}>
        {!projectId ? (
          <p className="muted">Select or create a project first.</p>
        ) : isLoading ? (
          <p className="muted">Loading orchestrators…</p>
        ) : orchestrators.length === 0 ? (
          <p className="muted">No orchestrators in this project yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>NAME</th>
                  <th>STRATEGY</th>
                  <th>AGENTS</th>
                  <th>CHILDREN</th>
                  <th>CONCURRENCY</th>
                  <th>FAILURE POLICY</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {orchestrators.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <strong>{o.name}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>{o.id.slice(0, 8)}</div>
                    </td>
                    <td><span className="status">{o.strategy}</span></td>
                    <td>{o.config?.agent_ids?.length || 0}</td>
                    <td>{o.config?.child_orchestrator_ids?.length || 0}</td>
                    <td>{o.config?.max_concurrency || 4}</td>
                    <td className="muted">{o.config?.failure_policy || "fail_fast"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => {
                          if (confirm(`Delete orchestrator '${o.name}'?`)) deleteMutation.mutate(o.id);
                        }}
                      >
                        <Trash2 size={12} /> Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {projectId && topology && (
        <div style={{ display: "grid", gridTemplateColumns: "1.3fr 0.7fr", gap: 16, marginTop: 16 }}>
          <section className="card" style={{ padding: 20 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <GitBranch size={15} />
              <strong style={{ fontSize: 14 }}>Live Orchestration Hierarchy & Edges</strong>
            </div>
            <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
              {topology.live_graph.nodes.map((node) => (
                <div
                  key={node.id}
                  style={{
                    border: "1px solid var(--line)",
                    borderRadius: 12,
                    padding: "10px 14px",
                    background: node.kind === "meta_orchestrator" ? "var(--beige)" : "var(--surface)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    fontSize: 12.5,
                  }}
                >
                  <div>
                    <strong>{node.label}</strong>
                    <span className="muted" style={{ marginLeft: 8, fontSize: 11 }}>{node.kind}</span>
                  </div>
                  <span className="status">{node.strategy || node.role || "node"}</span>
                </div>
              ))}
              {topology.live_graph.edges.length > 0 && (
                <div className="muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  Active edges:{" "}
                  {topology.live_graph.edges.map((e, idx) => (
                    <span key={idx} style={{ marginRight: 10 }}>
                      {e.source} —[{e.relation}]→ {e.target}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </section>

          <section className="card" style={{ padding: 20 }}>
            <strong style={{ fontSize: 14 }}>Coordination & Delegations</strong>
            <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
              {(!coordination?.events.length && !coordination?.delegations.length) ? (
                <p className="muted" style={{ fontSize: 12 }}>Run an orchestrator to observe live delegation & conflict events.</p>
              ) : (
                <>
                  {coordination?.events.slice(0, 5).map((ev) => (
                    <div key={ev.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 10, fontSize: 12 }}>
                      <strong>{ev.event_type}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>
                        mode: {ev.conflict_resolution_mode || "evidence"} · exec {ev.execution_id.slice(0, 8)}
                      </div>
                    </div>
                  ))}
                  {coordination?.delegations.slice(0, 5).map((d) => (
                    <div key={d.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 10, fontSize: 12 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>Delegation</strong>
                        <span className={`status ${d.status}`}>{d.status}</span>
                      </div>
                      <div className="muted" style={{ fontSize: 11, marginTop: 3 }}>{d.task_summary}</div>
                    </div>
                  ))}
                </>
              )}
            </div>
          </section>
        </div>
      )}

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Create orchestrator</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form
              className="form-stack"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                setError("");
                createMutation.mutate();
              }}
            >
              <div>
                <label className="label">Name</label>
                <input className="input" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="engineering-team" />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Coordination strategy</label>
                  <select className="input" value={strategy} onChange={(e) => setStrategy(e.target.value)}>
                    <option value="adaptive">adaptive</option>
                    <option value="sequential">sequential</option>
                    <option value="parallel">parallel</option>
                    <option value="supervisor">supervisor</option>
                    <option value="collaborative">collaborative</option>
                    <option value="reviewer_loop">reviewer_loop</option>
                    <option value="hierarchical">hierarchical</option>
                    <option value="event_driven">event_driven</option>
                  </select>
                </div>
                <div>
                  <label className="label">Failure policy</label>
                  <select className="input" value={failurePolicy} onChange={(e) => setFailurePolicy(e.target.value)}>
                    <option value="fail_fast">fail_fast</option>
                    <option value="replan">replan</option>
                    <option value="continue_partial">continue_partial</option>
                    <option value="escalate">escalate</option>
                  </select>
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Max concurrency</label>
                  <input className="input" type="number" min={1} max={64} value={maxConcurrency} onChange={(e) => setMaxConcurrency(Number(e.target.value))} />
                </div>
                <div style={{ display: "grid", alignContent: "end", gap: 6 }}>
                  <label style={{ fontSize: 12, display: "flex", gap: 7, alignItems: "center" }}>
                    <input type="checkbox" checked={adaptive} onChange={(e) => setAdaptive(e.target.checked)} /> Adaptive policy enabled
                  </label>
                  <label style={{ fontSize: 12, display: "flex", gap: 7, alignItems: "center" }}>
                    <input type="checkbox" checked={delegationEnabled} onChange={(e) => setDelegationEnabled(e.target.checked)} /> Delegation enabled
                  </label>
                </div>
              </div>
              <div>
                <label className="label">Assigned agents</label>
                <div style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, display: "grid", gap: 7, maxHeight: 150, overflowY: "auto" }}>
                  {agents.length === 0 ? (
                    <span className="muted" style={{ fontSize: 12 }}>Create agents first.</span>
                  ) : (
                    agents.map((a) => (
                      <label key={a.id} style={{ fontSize: 12.5, display: "flex", gap: 8, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={agentIds.includes(a.id)}
                          onChange={(e) =>
                            setAgentIds((prev) => (e.target.checked ? [...prev, a.id] : prev.filter((id) => id !== a.id)))
                          }
                        />
                        <strong>{a.name}</strong> <span className="muted">— {a.role}</span>
                      </label>
                    ))
                  )}
                </div>
              </div>
              {orchestrators.length > 0 && (
                <div>
                  <label className="label">Child orchestrators (optional)</label>
                  <div style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, display: "grid", gap: 7, maxHeight: 120, overflowY: "auto" }}>
                    {orchestrators.map((child) => (
                      <label key={child.id} style={{ fontSize: 12.5, display: "flex", gap: 8, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={childIds.includes(child.id)}
                          onChange={(e) =>
                            setChildIds((prev) => (e.target.checked ? [...prev, child.id] : prev.filter((id) => id !== child.id)))
                          }
                        />
                        {child.name} ({child.strategy})
                      </label>
                    ))}
                  </div>
                </div>
              )}
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={createMutation.isPending || (agentIds.length === 0 && childIds.length === 0)}>
                {createMutation.isPending ? "Creating…" : "Create orchestrator"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
