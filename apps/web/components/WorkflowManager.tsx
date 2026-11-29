"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, GitBranch, Play, Plus, Save, Trash2 } from "lucide-react";
import { AgentItem, api, OrchestratorItem, WorkflowItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type GraphNode = {
  id: string;
  name: string;
  node_type: "agent" | "orchestrator" | "tool" | "condition" | "human_approval";
  description: string;
  agent_id?: string;
  orchestrator_id?: string;
  tool_name?: string;
  condition_expr?: string;
  depends_on: string[];
  position?: { x: number; y: number };
};

type Validation = {
  valid: boolean;
  version: number;
  node_count?: number;
  execution_order?: string[];
  error?: string;
};

export default function WorkflowManager() {
  const router = useRouter();
  const { projectId } = useWorkspace();
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [orchestrators, setOrchestrators] = useState<OrchestratorItem[]>([]);
  const [rows, setRows] = useState<WorkflowItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [name, setName] = useState("Adaptive DAG Pipeline");
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string>("");
  const [jsonText, setJsonText] = useState('{\n  "nodes": [],\n  "max_concurrency": 4\n}');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [validation, setValidation] = useState<Validation | null>(null);

  useEffect(() => {
    if (!projectId) return;
    Promise.all([
      api<WorkflowItem[]>(`/api/v1/projects/${projectId}/workflows`),
      api<AgentItem[]>(`/api/v1/projects/${projectId}/agents`),
      api<OrchestratorItem[]>(`/api/v1/projects/${projectId}/orchestrators`),
    ])
      .then(([w, a, o]) => {
        setRows(w);
        setAgents(a);
        setOrchestrators(o);
      })
      .catch((e) => setError(e.message));
  }, [projectId]);

  const syncJsonFromNodes = (nextNodes: GraphNode[]) => {
    setNodes(nextNodes);
    setJsonText(JSON.stringify({ nodes: nextNodes, max_concurrency: 4 }, null, 2));
  };

  function addNode(kind: GraphNode["node_type"]) {
    const idx = nodes.length + 1;
    const id = `${kind}-${idx}`;
    const prev = nodes[nodes.length - 1];
    const next: GraphNode = {
      id,
      name: `${kind} step ${idx}`,
      node_type: kind,
      description: `Execute ${kind} step ${idx}`,
      agent_id: kind === "agent" ? agents[0]?.id || "" : "",
      orchestrator_id: kind === "orchestrator" ? orchestrators[0]?.id : undefined,
      tool_name: kind === "tool" ? "calculator" : undefined,
      condition_expr: kind === "condition" ? "always" : undefined,
      depends_on: prev ? [prev.id] : [],
      position: { x: 40 + ((idx - 1) % 3) * 230, y: 40 + Math.floor((idx - 1) / 3) * 140 },
    };
    const updated = [...nodes, next];
    syncJsonFromNodes(updated);
    setSelectedNodeId(id);
  }

  function loadWorkflow(item: WorkflowItem) {
    setSelectedId(item.id);
    setName(item.name);
    const loadedNodes = Array.isArray(item.definition.nodes) ? (item.definition.nodes as GraphNode[]) : [];
    const positioned = loadedNodes.map((n, i) => ({
      ...n,
      node_type: n.node_type || "agent",
      depends_on: n.depends_on || [],
      position: n.position || { x: 40 + (i % 3) * 230, y: 40 + Math.floor(i / 3) * 140 },
    }));
    syncJsonFromNodes(positioned);
    setSelectedNodeId(positioned[0]?.id || "");
    setValidation(null);
    setNotice("");
    setError("");
  }

  async function saveWorkflow() {
    if (!projectId) return;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const parsed = JSON.parse(jsonText);
      if (selectedId) {
        const updated = await api<WorkflowItem>(`/api/v1/workflows/${selectedId}`, {
          method: "PATCH",
          body: JSON.stringify({ name, definition: parsed }),
        });
        setRows((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
        setNotice(`Saved workflow '${updated.name}' (v${updated.version}).`);
      } else {
        const created = await api<WorkflowItem>(`/api/v1/projects/${projectId}/workflows`, {
          method: "POST",
          body: JSON.stringify({ name, definition: parsed }),
        });
        setSelectedId(created.id);
        setRows((prev) => [created, ...prev]);
        setNotice(`Created workflow '${created.name}'.`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save workflow");
    } finally {
      setBusy(false);
    }
  }

  async function validateCurrent() {
    if (!selectedId) {
      setError("Save the workflow first to run server-side DAG validation.");
      return;
    }
    setError("");
    try {
      const res = await api<Validation>(`/api/v1/workflows/${selectedId}/validate`, { method: "POST" });
      setValidation(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Validation failed");
    }
  }

  async function executeCurrent() {
    if (!selectedId) return;
    setError("");
    try {
      const exec = await api<{ id: string }>(`/api/v1/workflows/${selectedId}/execute`, {
        method: "POST",
        body: JSON.stringify({ input: `Execute workflow ${name}` }),
      });
      router.push(`/dashboard/executions?id=${exec.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Execution failed");
    }
  }

  async function deleteWorkflow(id: string) {
    if (!confirm("Delete this workflow?")) return;
    await api(`/api/v1/workflows/${id}`, { method: "DELETE" });
    setRows((prev) => prev.filter((r) => r.id !== id));
    if (selectedId === id) {
      setSelectedId("");
      syncJsonFromNodes([]);
    }
  }

  const selectedNode = useMemo(() => nodes.find((n) => n.id === selectedNodeId) || null, [nodes, selectedNodeId]);

  const updateSelectedNode = (patch: Partial<GraphNode>) => {
    if (!selectedNode) return;
    syncJsonFromNodes(nodes.map((n) => (n.id === selectedNode.id ? { ...n, ...patch } : n)));
  };

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 15, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Visual DAG Studio</div>
          <h1 className="dash-title">Workflows</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Design agent, orchestrator, tool, conditional, and human-approval DAGs, validate cycles, and execute on workers.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-secondary btn-sm" onClick={validateCurrent} disabled={!selectedId}>
            <GitBranch size={13} /> Validate DAG
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={saveWorkflow} disabled={busy || !projectId}>
            <Save size={13} /> {busy ? "Saving…" : selectedId ? "Save Version" : "Save New"}
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={executeCurrent} disabled={!selectedId}>
            <Play size={13} /> Execute Workflow
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}
      {notice && <div className="success" style={{ marginTop: 14 }}>{notice}</div>}
      {validation && (
        <div className={validation.valid ? "success" : "error"} style={{ marginTop: 14 }}>
          {validation.valid ? (
            <>
              <CheckCircle2 size={14} style={{ display: "inline", marginRight: 6 }} />
              Valid DAG (v{validation.version}) · {validation.node_count} nodes · Topological order:{" "}
              <code>{validation.execution_order?.join(" → ")}</code>
            </>
          ) : (
            <>
              <AlertTriangle size={14} style={{ display: "inline", marginRight: 6 }} />
              Invalid DAG: {validation.error}
            </>
          )}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "240px minmax(0, 1fr) 310px", gap: 14, marginTop: 20 }}>
        <aside className="card" style={{ padding: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <strong style={{ fontSize: 13 }}>Saved Workflows</strong>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setSelectedId("");
                setName("New DAG Workflow");
                syncJsonFromNodes([]);
                setValidation(null);
              }}
            >
              <Plus size={12} /> New
            </button>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            {rows.length === 0 ? (
              <p className="muted" style={{ fontSize: 12 }}>No saved workflows.</p>
            ) : (
              rows.map((w) => (
                <div
                  key={w.id}
                  onClick={() => loadWorkflow(w)}
                  style={{
                    padding: 10,
                    borderRadius: 11,
                    border: "1px solid var(--line)",
                    cursor: "pointer",
                    background: w.id === selectedId ? "var(--beige)" : "var(--surface)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                  }}
                >
                  <div>
                    <div style={{ fontSize: 12.5, fontWeight: 700 }}>{w.name}</div>
                    <div className="muted" style={{ fontSize: 10.5 }}>v{w.version}</div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteWorkflow(w.id);
                    }}
                    style={{ border: 0, background: "transparent", color: "var(--danger)" }}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))
            )}
          </div>
        </aside>

        <section className="card" style={{ padding: 16 }}>
          <div style={{ display: "flex", gap: 10, justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", marginBottom: 12 }}>
            <input
              aria-label="Workflow name"
              className="input"
              style={{ maxWidth: 260 }}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {(["agent", "orchestrator", "tool", "condition", "human_approval"] as const).map((kind) => (
                <button key={kind} type="button" className="btn btn-secondary btn-sm" onClick={() => addNode(kind)}>
                  + {kind.replace("_", " ")}
                </button>
              ))}
            </div>
          </div>

          <div
            style={{
              position: "relative",
              minHeight: 330,
              border: "1px dashed #cbbba9",
              borderRadius: 14,
              background: "#faf4eb",
              overflow: "auto",
            }}
          >
            <svg style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
              {nodes.flatMap((n) =>
                (n.depends_on || []).map((depId) => {
                  const src = nodes.find((x) => x.id === depId);
                  if (!src) return null;
                  const x1 = (src.position?.x || 40) + 95;
                  const y1 = (src.position?.y || 40) + 46;
                  const x2 = (n.position?.x || 40) + 95;
                  const y2 = (n.position?.y || 40) + 4;
                  return (
                    <line
                      key={`${depId}-${n.id}`}
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke="#A56A45"
                      strokeWidth={2}
                      strokeDasharray="4 2"
                    />
                  );
                })
              )}
            </svg>

            {nodes.length === 0 ? (
              <div style={{ padding: 70, textAlign: "center" }}>
                <p className="muted" style={{ fontSize: 13 }}>
                  Click <strong>+ agent</strong>, <strong>+ tool</strong>, or <strong>+ human approval</strong> above to compose your DAG.
                </p>
              </div>
            ) : (
              nodes.map((node) => (
                <div
                  key={node.id}
                  onClick={() => setSelectedNodeId(node.id)}
                  style={{
                    position: "absolute",
                    left: node.position?.x || 40,
                    top: node.position?.y || 40,
                    width: 190,
                    padding: 10,
                    borderRadius: 12,
                    cursor: "pointer",
                    background: "var(--surface)",
                    border: node.id === selectedNodeId ? "2px solid var(--accent)" : "1px solid var(--line)",
                    boxShadow: "0 8px 20px #2b1e1410",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--accent)", fontWeight: 700, textTransform: "uppercase" }}>
                    <span>{node.node_type.replace("_", " ")}</span>
                    <span>{node.id}</span>
                  </div>
                  <div style={{ fontSize: 12.5, fontWeight: 700, marginTop: 4 }}>{node.name}</div>
                  <div className="muted" style={{ fontSize: 10.5, marginTop: 3 }}>
                    deps: {node.depends_on.length ? node.depends_on.join(", ") : "root"}
                  </div>
                </div>
              ))
            )}
          </div>

          <div style={{ marginTop: 12 }}>
            <label className="label">Workflow JSON Definition (synchronized)</label>
            <textarea
              className="input"
              rows={8}
              spellCheck={false}
              value={jsonText}
              onChange={(e) => {
                setJsonText(e.target.value);
                try {
                  const parsed = JSON.parse(e.target.value);
                  if (Array.isArray(parsed.nodes)) setNodes(parsed.nodes);
                } catch {
                  // Allow in-progress JSON editing
                }
              }}
              style={{ fontSize: 12 }}
            />
          </div>
        </section>

        <aside className="card" style={{ padding: 16 }}>
          <strong style={{ fontSize: 13 }}>Node Inspector</strong>
          {!selectedNode ? (
            <p className="muted" style={{ fontSize: 12, marginTop: 12 }}>Select a node on the canvas to edit its properties and edges.</p>
          ) : (
            <div className="form-stack" style={{ marginTop: 14 }}>
              <div>
                <label className="label">Node Name</label>
                <input className="input" value={selectedNode.name} onChange={(e) => updateSelectedNode({ name: e.target.value })} />
              </div>
              {selectedNode.node_type === "agent" && (
                <div>
                  <label className="label">Assigned Agent</label>
                  <select className="input" value={selectedNode.agent_id || ""} onChange={(e) => updateSelectedNode({ agent_id: e.target.value })}>
                    <option value="">Select agent</option>
                    {agents.map((a) => (
                      <option key={a.id} value={a.id}>{a.name}</option>
                    ))}
                  </select>
                </div>
              )}
              {selectedNode.node_type === "tool" && (
                <div>
                  <label className="label">Tool Name</label>
                  <input className="input" value={selectedNode.tool_name || ""} onChange={(e) => updateSelectedNode({ tool_name: e.target.value })} />
                </div>
              )}
              {selectedNode.node_type === "condition" && (
                <div>
                  <label className="label">Condition Expression</label>
                  <input className="input" value={selectedNode.condition_expr || ""} onChange={(e) => updateSelectedNode({ condition_expr: e.target.value })} placeholder="agent-1.output contains 'ok'" />
                </div>
              )}
              <div>
                <label className="label">Task / Prompt</label>
                <textarea className="input" rows={3} value={selectedNode.description} onChange={(e) => updateSelectedNode({ description: e.target.value })} />
              </div>
              <div>
                <label className="label">Dependencies (edges from)</label>
                <div style={{ display: "grid", gap: 5, maxHeight: 110, overflowY: "auto", border: "1px solid var(--line)", borderRadius: 10, padding: 8 }}>
                  {nodes
                    .filter((other) => other.id !== selectedNode.id)
                    .map((other) => (
                      <label key={other.id} style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={selectedNode.depends_on.includes(other.id)}
                          onChange={(e) => {
                            const deps = e.target.checked
                              ? [...selectedNode.depends_on, other.id]
                              : selectedNode.depends_on.filter((d) => d !== other.id);
                            updateSelectedNode({ depends_on: deps });
                          }}
                        />
                        {other.name} ({other.id})
                      </label>
                    ))}
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <div>
                  <label className="label">Canvas X</label>
                  <input
                    className="input"
                    type="number"
                    value={selectedNode.position?.x || 40}
                    onChange={(e) => updateSelectedNode({ position: { x: Number(e.target.value), y: selectedNode.position?.y || 40 } })}
                  />
                </div>
                <div>
                  <label className="label">Canvas Y</label>
                  <input
                    className="input"
                    type="number"
                    value={selectedNode.position?.y || 40}
                    onChange={(e) => updateSelectedNode({ position: { x: selectedNode.position?.x || 40, y: Number(e.target.value) } })}
                  />
                </div>
              </div>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={() => {
                  const remaining = nodes
                    .filter((n) => n.id !== selectedNode.id)
                    .map((n) => ({ ...n, depends_on: n.depends_on.filter((d) => d !== selectedNode.id) }));
                  syncJsonFromNodes(remaining);
                  setSelectedNodeId(remaining[0]?.id || "");
                }}
              >
                <Trash2 size={12} /> Remove Node
              </button>
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
