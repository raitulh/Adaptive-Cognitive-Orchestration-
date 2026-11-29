"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Play, RefreshCw, RotateCcw, StopCircle, X } from "lucide-react";
import { AcoFlowGraph, type AcoGraphEdgeInput, type AcoGraphNodeInput, type AcoNodeStatus } from "@/components/graphs/AcoFlowGraph";
import { api, ExecutionDetail, ExecutionItem, getApiUrl, OrchestratorItem, WorkflowItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type EventItem = { id: string; event_type: string; message: string; created_at: string; payload: Record<string, unknown> };

export function ExecutionsManager() {
  const qc = useQueryClient();
  const params = useSearchParams();
  const initialId = params.get("id") || "";
  const { projectId } = useWorkspace();

  const [statusFilter, setStatusFilter] = useState("");
  const [selectedId, setSelectedId] = useState(initialId);
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState("");
  const [activeTab, setActiveTab] = useState<"graph" | "timeline" | "tasks" | "io" | "logs" | "checkpoints">("graph");
  const [liveEvents, setLiveEvents] = useState<EventItem[]>([]);
  const [modal, setModal] = useState(false);
  const [mode, setMode] = useState<"orchestrator" | "workflow">("orchestrator");
  const [orchestratorId, setOrchestratorId] = useState("");
  const [workflowId, setWorkflowId] = useState("");
  const [input, setInput] = useState("");
  const [error, setError] = useState("");

  const { data: executions = [], isLoading, refetch } = useQuery({
    queryKey: ["executions", projectId, statusFilter],
    queryFn: () => {
      const qs = new URLSearchParams();
      if (projectId) qs.set("project_id", projectId);
      if (statusFilter) qs.set("status", statusFilter);
      return api<ExecutionItem[]>(`/api/v1/executions?${qs.toString()}`);
    },
    refetchInterval: 4000,
  });

  const { data: orchestrators = [] } = useQuery({
    queryKey: ["orchestrators", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<OrchestratorItem[]>(`/api/v1/projects/${projectId}/orchestrators`),
  });

  const { data: workflows = [] } = useQuery({
    queryKey: ["workflows", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<WorkflowItem[]>(`/api/v1/projects/${projectId}/workflows`),
  });

  const { data: detail, refetch: refetchDetail } = useQuery({
    queryKey: ["execution-detail", selectedId],
    enabled: Boolean(selectedId),
    queryFn: () => api<ExecutionDetail>(`/api/v1/executions/${selectedId}`),
    refetchInterval: 3000,
  });

  const { data: logsData } = useQuery({
    queryKey: ["execution-logs", selectedId],
    enabled: Boolean(selectedId) && activeTab === "logs",
    queryFn: () => api<{ execution_id: string; logs: string[] }>(`/api/v1/executions/${selectedId}/logs`),
  });

  useEffect(() => {
    if (!selectedId) {
      setLiveEvents([]);
      return;
    }
    api<EventItem[]>(`/api/v1/executions/${selectedId}/events`).then(setLiveEvents).catch(() => {});
    const es = new EventSource(`${getApiUrl()}/api/v1/executions/${selectedId}/stream`, { withCredentials: true });
    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as EventItem;
        setLiveEvents((prev) => (prev.some((e) => e.id === parsed.id) ? prev : [...prev, parsed]));
        refetchDetail();
      } catch {
        // Ignore malformed keepalive frames
      }
    };
    es.onerror = () => {
      es.close();
    };
    return () => es.close();
  }, [selectedId, refetchDetail]);

  const launchMutation = useMutation({
    mutationFn: () =>
      api<ExecutionItem>("/api/v1/executions", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId,
          orchestrator_id: mode === "orchestrator" ? orchestratorId || orchestrators[0]?.id : undefined,
          workflow_id: mode === "workflow" ? workflowId || workflows[0]?.id : undefined,
          input,
        }),
      }),
    onSuccess: async (created) => {
      setModal(false);
      setInput("");
      setSelectedId(created.id);
      await qc.invalidateQueries({ queryKey: ["executions"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to launch execution"),
  });

  const executionGraph = useMemo(() => {
    if (!detail) return { nodes: [] as AcoGraphNodeInput[], edges: [] as AcoGraphEdgeInput[] };
    const taskByKey = new Map(detail.tasks.map((t) => [t.node_key, t]));
    const snapNodes = Array.isArray(detail.workflow_snapshot?.nodes) ? detail.workflow_snapshot.nodes : [];
    const pendingApprovalNode = detail.checkpoints.find((c) => c.pending_approval_node)?.pending_approval_node;

    if (snapNodes.length > 0) {
      const gNodes: AcoGraphNodeInput[] = snapNodes.map((raw) => {
        const nid = String(raw.id || "");
        const taskRow = taskByKey.get(nid);
        const status = (
          pendingApprovalNode === nid
            ? "waiting_approval"
            : taskRow?.status || (detail.status === "queued" ? "pending" : "idle")
        ) as AcoNodeStatus;
        return {
          id: nid,
          label: String(raw.name || taskRow?.name || nid),
          kind: String(raw.node_type || taskRow?.node_type || "agent"),
          subtitle: taskRow ? `attempt #${taskRow.attempt} · ${status}` : status,
          badge: taskRow?.worker_id ? taskRow.worker_id.slice(0, 10) : nid,
          status,
          selected: selectedGraphNodeId === nid,
        };
      });
      const gEdges: AcoGraphEdgeInput[] = [];
      for (const raw of snapNodes) {
        const nid = String(raw.id || "");
        const deps = Array.isArray(raw.depends_on) ? raw.depends_on : [];
        const taskRow = taskByKey.get(nid);
        for (const dep of deps) {
          gEdges.push({
            id: `${String(dep)}->${nid}`,
            source: String(dep),
            target: nid,
            animated: taskRow?.status === "running",
          });
        }
      }
      return { nodes: gNodes, edges: gEdges };
    }

    const rootNode: AcoGraphNodeInput = {
      id: "exec-root",
      label: detail.strategy ? `Coordinator (${detail.strategy})` : "ACO Coordinator",
      kind: "orchestrator",
      subtitle: detail.status,
      badge: detail.id.slice(0, 8),
      status: (detail.status === "waiting_approval" ? "waiting_approval" : detail.status) as AcoNodeStatus,
      selected: selectedGraphNodeId === "exec-root",
    };
    const taskNodes: AcoGraphNodeInput[] = detail.tasks.map((t) => ({
      id: t.node_key,
      label: t.name,
      kind: t.node_type || "agent",
      subtitle: `attempt #${t.attempt} · ${t.status}`,
      badge: t.worker_id ? t.worker_id.slice(0, 10) : undefined,
      status: (t.status || "pending") as AcoNodeStatus,
      selected: selectedGraphNodeId === t.node_key,
    }));
    const taskEdges: AcoGraphEdgeInput[] = detail.tasks.map((t) => ({
      id: `exec-root->${t.node_key}`,
      source: "exec-root",
      target: t.node_key,
      animated: t.status === "running",
    }));
    return { nodes: [rootNode, ...taskNodes], edges: taskEdges };
  }, [detail, selectedGraphNodeId]);

  const selectedGraphTask = useMemo(
    () => detail?.tasks.find((t) => t.node_key === selectedGraphNodeId) || null,
    [detail, selectedGraphNodeId],
  );

  async function actionExecution(action: "cancel" | "retry" | "replay") {
    if (!selectedId) return;
    const res = await api<ExecutionItem>(`/api/v1/executions/${selectedId}/${action}`, { method: "POST" });
    if (action === "replay" && res?.id) {
      setSelectedId(res.id);
    }
    await refetch();
    await refetchDetail();
  }

  async function approveStep(approved: boolean) {
    if (!selectedId || !detail) return;
    const pendingNode = detail.checkpoints.find((c) => c.pending_approval_node)?.pending_approval_node || "human-approval-gate";
    await api(`/api/v1/executions/${selectedId}/approve`, {
      method: "POST",
      body: JSON.stringify({ node_id: pendingNode, approved }),
    });
    await refetch();
    await refetchDetail();
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 15, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Execution Monitoring</div>
          <h1 className="dash-title">Executions</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Queue tasks, stream real-time SSE events, inspect DAG checkpoints, and manage approvals or retries.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <select aria-label="Filter status" className="input" style={{ width: 150 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All statuses</option>
            <option value="queued">queued</option>
            <option value="running">running</option>
            <option value="waiting_approval">waiting_approval</option>
            <option value="completed">completed</option>
            <option value="failed">failed</option>
            <option value="cancelled">cancelled</option>
          </select>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => refetch()}>
            <RefreshCw size={13} /> Refresh
          </button>
          <button type="button" className="btn btn-primary btn-sm" disabled={!projectId} onClick={() => { setError(""); setModal(true); }}>
            <Play size={13} /> Run execution
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: selectedId ? "minmax(0, 1fr) minmax(0, 1.15fr)" : "1fr", gap: 16, marginTop: 20 }}>
        <section className="card" style={{ padding: 18 }}>
          {isLoading ? (
            <p className="muted">Loading executions…</p>
          ) : executions.length === 0 ? (
            <p className="muted" style={{ padding: 24, textAlign: "center" }}>No executions match your filter.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>EXECUTION</th>
                    <th>STATUS</th>
                    <th>DURATION</th>
                    <th>TOKENS</th>
                    <th>CREATED</th>
                  </tr>
                </thead>
                <tbody>
                  {executions.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => setSelectedId(row.id)}
                      style={{ cursor: "pointer", background: row.id === selectedId ? "var(--beige)" : "transparent" }}
                    >
                      <td>
                        <strong>{row.id.slice(0, 8)}…</strong>
                        <div className="muted" style={{ fontSize: 11 }}>{row.input.slice(0, 52)}</div>
                      </td>
                      <td><span className={`status ${row.status}`}>{row.status.replace("_", " ")}</span></td>
                      <td className="muted">{row.duration_ms ? `${Math.round(row.duration_ms)} ms` : "—"}</td>
                      <td className="muted">{row.total_tokens || 0}</td>
                      <td className="muted">{new Date(row.created_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {selectedId && detail && (
          <section className="card" style={{ padding: 20 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
              <div>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <strong style={{ fontSize: 15 }}>Execution {detail.id.slice(0, 8)}</strong>
                  <span className={`status ${detail.status}`}>{detail.status.replace("_", " ")}</span>
                </div>
                <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
                  Strategy: {detail.strategy || "pending"} · v{detail.version || 1} · Token #{detail.fencing_token || 0} ·
                  Worker: {detail.worker_id ? detail.worker_id.slice(0, 14) : "unclaimed"} · Tokens: {detail.total_tokens || 0}
                  {detail.estimated_cost_usd ? ` · Cost: $${detail.estimated_cost_usd.toFixed(5)}` : ""}
                </div>
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {detail.status === "waiting_approval" && (
                  <>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => approveStep(true)}>
                      <Check size={12} /> Approve
                    </button>
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => approveStep(false)}>
                      Reject
                    </button>
                  </>
                )}
                {!["completed", "failed", "cancelled", "timed_out"].includes(detail.status) && (
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => actionExecution("cancel")}>
                    <StopCircle size={12} /> Cancel
                  </button>
                )}
                {["failed", "cancelled", "timed_out"].includes(detail.status) && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => actionExecution("retry")}>
                    <RotateCcw size={12} /> Retry
                  </button>
                )}
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => actionExecution("replay")}>
                  <Play size={12} /> Replay
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedId("")}>
                  <X size={12} />
                </button>
              </div>
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 16, borderBottom: "1px solid var(--line)", paddingBottom: 10 }}>
              {(["graph", "timeline", "tasks", "io", "logs", "checkpoints"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setActiveTab(tab)}
                  className={`btn btn-sm ${activeTab === tab ? "btn-primary" : "btn-secondary"}`}
                >
                  {tab.toUpperCase()}
                </button>
              ))}
            </div>

            {activeTab === "graph" && (
              <div style={{ marginTop: 14, display: "grid", gap: 12 }}>
                <AcoFlowGraph
                  nodes={executionGraph.nodes}
                  edges={executionGraph.edges}
                  direction="LR"
                  height={320}
                  emptyMessage="Waiting for orchestrator or workflow graph nodes…"
                  onNodeClick={(nodeId) => setSelectedGraphNodeId(nodeId)}
                />
                {selectedGraphTask && (
                  <div className="card" style={{ padding: 12, background: "var(--beige)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                      <strong>{selectedGraphTask.name} ({selectedGraphTask.node_key})</strong>
                      <span className={`status ${selectedGraphTask.status}`}>{selectedGraphTask.status}</span>
                    </div>
                    {selectedGraphTask.output && (
                      <pre style={{ margin: "8px 0 0", fontSize: 11.5, whiteSpace: "pre-wrap" }}>
                        {selectedGraphTask.output.slice(0, 600)}
                      </pre>
                    )}
                    {selectedGraphTask.error && (
                      <div className="error" style={{ marginTop: 8 }}>{selectedGraphTask.error}</div>
                    )}
                  </div>
                )}
              </div>
            )}

            {activeTab === "timeline" && (
              <div style={{ marginTop: 14, maxHeight: 380, overflowY: "auto" }}>
                {liveEvents.length === 0 ? (
                  <p className="muted" style={{ fontSize: 12 }}>Waiting for runtime events…</p>
                ) : (
                  liveEvents.map((ev) => (
                    <div key={ev.id} style={{ borderLeft: "2px solid var(--peach)", padding: "2px 0 12px 12px", marginBottom: 4 }}>
                      <div style={{ fontSize: 12.5, fontWeight: 700 }}>{ev.message}</div>
                      <div className="muted" style={{ fontSize: 11 }}>
                        {ev.event_type} · {new Date(ev.created_at).toLocaleTimeString()}
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === "tasks" && (
              <div style={{ marginTop: 14, display: "grid", gap: 10 }}>
                {detail.tasks.length === 0 ? (
                  <p className="muted" style={{ fontSize: 12 }}>No task records persisted yet.</p>
                ) : (
                  detail.tasks.map((t) => (
                    <div key={t.id} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                        <strong>{t.name}</strong>
                        <span className={`status ${t.status}`}>{t.status}</span>
                      </div>
                      <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
                        Attempt #{t.attempt} · Token #{t.fencing_token || 0} {t.worker_id ? `· Worker ${t.worker_id.slice(0, 14)}` : ""}
                      </div>
                      {t.output && <pre style={{ margin: "8px 0 0", fontSize: 11.5, whiteSpace: "pre-wrap" }}>{t.output.slice(0, 400)}</pre>}
                      {t.error && <div className="error" style={{ marginTop: 8 }}>{t.error}</div>}
                    </div>
                  ))
                )}
              </div>
            )}

            {activeTab === "io" && (
              <div style={{ marginTop: 14, display: "grid", gap: 12 }}>
                <div>
                  <div className="eyebrow">Input</div>
                  <pre style={{ background: "var(--beige)", padding: 12, borderRadius: 10, fontSize: 12, whiteSpace: "pre-wrap" }}>{detail.input}</pre>
                </div>
                <div>
                  <div className="eyebrow">Output</div>
                  <pre style={{ background: "var(--beige)", padding: 12, borderRadius: 10, fontSize: 12, whiteSpace: "pre-wrap" }}>
                    {detail.output || "(No output yet)"}
                  </pre>
                </div>
                {detail.error && <div className="error">{detail.error}</div>}
              </div>
            )}

            {activeTab === "logs" && (
              <div className="code-window" style={{ marginTop: 14, maxHeight: 360 }}>
                <pre>{logsData?.logs?.length ? logsData.logs.join("\n") : "No logs recorded yet."}</pre>
              </div>
            )}

            {activeTab === "checkpoints" && (
              <div style={{ marginTop: 14, display: "grid", gap: 12 }}>
                {detail.evaluation && (
                  <div className="card" style={{ padding: 14, background: "var(--beige)" }}>
                    <strong style={{ fontSize: 13 }}>
                      Verification Report · Quality Score {(detail.evaluation.quality_score * 100).toFixed(0)}%
                    </strong>
                    <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                      Completeness: {detail.evaluation.completeness_score} · Constraints: {detail.evaluation.constraint_score} · Efficiency:{" "}
                      {detail.evaluation.efficiency_score}
                    </div>
                  </div>
                )}
                {detail.checkpoints.length === 0 ? (
                  <p className="muted" style={{ fontSize: 12 }}>No checkpoints persisted.</p>
                ) : (
                  detail.checkpoints.map((cp) => (
                    <div key={cp.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12, fontSize: 12 }}>
                      <strong>
                        Step {cp.step_index} · {cp.checkpoint_type || "workflow"} (schema v{cp.schema_version || 2})
                      </strong>
                      <div className="muted" style={{ marginTop: 4 }}>
                        Completed: {cp.completed_nodes.join(", ") || "none"}
                        {cp.failed_nodes && cp.failed_nodes.length > 0 ? ` · Failed: ${cp.failed_nodes.join(", ")}` : ""}
                      </div>
                      {cp.object_key && <div className="muted" style={{ fontSize: 11 }}>Artifact: {cp.object_key}</div>}
                    </div>
                  ))
                )}
              </div>
            )}
          </section>
        )}
      </div>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Run execution</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form
              className="form-stack"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                setError("");
                launchMutation.mutate();
              }}
            >
              <div>
                <label className="label">Execution Target</label>
                <select className="input" value={mode} onChange={(e) => setMode(e.target.value as "orchestrator" | "workflow")}>
                  <option value="orchestrator">Orchestrator Team</option>
                  <option value="workflow">Persisted Workflow DAG</option>
                </select>
              </div>
              {mode === "orchestrator" ? (
                <div>
                  <label className="label">Orchestrator</label>
                  <select className="input" value={orchestratorId || orchestrators[0]?.id || ""} onChange={(e) => setOrchestratorId(e.target.value)}>
                    {orchestrators.map((o) => (
                      <option key={o.id} value={o.id}>{o.name} · {o.strategy}</option>
                    ))}
                  </select>
                </div>
              ) : (
                <div>
                  <label className="label">Workflow</label>
                  <select className="input" value={workflowId || workflows[0]?.id || ""} onChange={(e) => setWorkflowId(e.target.value)}>
                    {workflows.map((w) => (
                      <option key={w.id} value={w.id}>{w.name} (v{w.version})</option>
                    ))}
                  </select>
                </div>
              )}
              <div>
                <label className="label">Task / Input</label>
                <textarea className="input" rows={4} required value={input} onChange={(e) => setInput(e.target.value)} placeholder="Describe the task for the ACO runtime…" />
              </div>
              {error && <div className="error">{error}</div>}
              <button
                className="btn btn-primary"
                type="submit"
                disabled={launchMutation.isPending || (mode === "orchestrator" ? orchestrators.length === 0 : workflows.length === 0)}
              >
                {launchMutation.isPending ? "Queueing…" : "Queue Execution"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
