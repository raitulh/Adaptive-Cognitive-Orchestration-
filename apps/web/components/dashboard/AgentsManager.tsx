"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, Trash2, X } from "lucide-react";
import { AgentItem, api, ToolItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

export function AgentsManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [testTarget, setTestTarget] = useState<AgentItem | null>(null);
  const [testInput, setTestInput] = useState("Explain how DAG scheduling ensures deterministic execution.");
  const [testOutput, setTestOutput] = useState("");
  const [testBusy, setTestBusy] = useState(false);

  const [name, setName] = useState("");
  const [role, setRole] = useState("Research specialist");
  const [instructions, setInstructions] = useState("Complete the assigned task accurately and concisely.");
  const [provider, setProvider] = useState("mock");
  const [model, setModel] = useState("mock-model");
  const [selectedTools, setSelectedTools] = useState<string[]>([]);
  const [permissions, setPermissions] = useState("tool:execute");
  const [timeoutSeconds, setTimeoutSeconds] = useState(60);
  const [maxRetries, setMaxRetries] = useState(1);
  const [error, setError] = useState("");

  const { data: agents = [], isLoading } = useQuery({
    queryKey: ["agents", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<AgentItem[]>(`/api/v1/projects/${projectId}/agents`),
  });

  const { data: toolsData } = useQuery({
    queryKey: ["tools", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ builtins: ToolItem[]; custom: ToolItem[] }>(`/api/v1/tools?project_id=${projectId}`),
  });

  const availableTools = [...(toolsData?.builtins || []), ...(toolsData?.custom || [])];

  const createMutation = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}/agents`, {
        method: "POST",
        body: JSON.stringify({
          name,
          role,
          config: {
            provider,
            model,
            instructions,
            temperature: 0.2,
            allowed_tools: selectedTools,
            permissions: permissions.split(",").map((s) => s.trim()).filter(Boolean),
            max_tool_calls: 5,
            timeout_seconds: timeoutSeconds,
            max_retries: maxRetries,
            memory_enabled: true,
          },
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      await qc.invalidateQueries({ queryKey: ["agents", projectId] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to create agent"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/agents/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agents", projectId] }),
  });

  async function runAgentTest(e: FormEvent) {
    e.preventDefault();
    if (!testTarget) return;
    setTestBusy(true);
    setTestOutput("");
    setError("");
    try {
      const res = await api<{ output: string; input_tokens?: number; output_tokens?: number }>(
        `/api/v1/agents/${testTarget.id}/test`,
        { method: "POST", body: JSON.stringify({ input: testInput }) }
      );
      setTestOutput(res.output);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Agent test failed");
    } finally {
      setTestBusy(false);
    }
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Agent Runtime Configuration</div>
          <h1 className="dash-title">Agents</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Define model-backed agents with system instructions, scoped tool allowlists, timeouts, and retry rules.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          disabled={!projectId}
          onClick={() => {
            setError("");
            setName("");
            setSelectedTools([]);
            setModal(true);
          }}
        >
          <Plus size={14} /> Create agent
        </button>
      </div>

      {error && <div className="error" style={{ marginTop: 16 }}>{error}</div>}

      <section className="card" style={{ marginTop: 22, padding: 20 }}>
        {!projectId ? (
          <p className="muted">Select or create a project first.</p>
        ) : isLoading ? (
          <p className="muted">Loading agents…</p>
        ) : agents.length === 0 ? (
          <p className="muted">No agents in this project yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>AGENT</th>
                  <th>ROLE</th>
                  <th>PROVIDER / MODEL</th>
                  <th>TOOLS</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {agents.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <strong>{a.name}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>v{a.current_version} · {a.id.slice(0, 8)}</div>
                    </td>
                    <td>{a.role}</td>
                    <td>
                      <span className="status">{String(a.config?.provider || "mock")}</span>{" "}
                      <span className="muted" style={{ fontSize: 12 }}>{String(a.config?.model || "mock-model")}</span>
                    </td>
                    <td className="muted">
                      {Array.isArray(a.config?.allowed_tools) && a.config.allowed_tools.length > 0
                        ? (a.config.allowed_tools as string[]).join(", ")
                        : "none"}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => {
                            setTestTarget(a);
                            setTestOutput("");
                            setError("");
                          }}
                        >
                          <Play size={12} /> Test
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => {
                            if (confirm(`Delete agent '${a.name}'?`)) deleteMutation.mutate(a.id);
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Create agent</h3>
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
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Name</label>
                  <input className="input" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="researcher" />
                </div>
                <div>
                  <label className="label">Role</label>
                  <input className="input" value={role} onChange={(e) => setRole(e.target.value)} />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Provider</label>
                  <select
                    className="input"
                    value={provider}
                    onChange={(e) => {
                      const p = e.target.value;
                      setProvider(p);
                      if (p === "mock") setModel("mock-model");
                      if (p === "openai") setModel("gpt-4o-mini");
                      if (p === "anthropic") setModel("claude-3-5-sonnet-latest");
                      if (p === "gemini") setModel("gemini-2.5-flash");
                      if (p === "ollama") setModel("llama3.2");
                    }}
                  >
                    <option value="mock">Mock (deterministic, no key)</option>
                    <option value="openai">OpenAI</option>
                    <option value="anthropic">Anthropic</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="ollama">Ollama (Local)</option>
                    <option value="openai_compatible">OpenAI-Compatible</option>
                  </select>
                </div>
                <div>
                  <label className="label">Model</label>
                  <input className="input" value={model} onChange={(e) => setModel(e.target.value)} />
                </div>
              </div>
              <div>
                <label className="label">System instructions</label>
                <textarea className="input" rows={3} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Permissions</label>
                  <input className="input" value={permissions} onChange={(e) => setPermissions(e.target.value)} />
                </div>
                <div>
                  <label className="label">Timeout (sec)</label>
                  <input className="input" type="number" min={5} max={3600} value={timeoutSeconds} onChange={(e) => setTimeoutSeconds(Number(e.target.value))} />
                </div>
                <div>
                  <label className="label">Max retries</label>
                  <input className="input" type="number" min={0} max={5} value={maxRetries} onChange={(e) => setMaxRetries(Number(e.target.value))} />
                </div>
              </div>
              <div>
                <label className="label">Allowed tools</label>
                <div style={{ border: "1px solid var(--line)", borderRadius: 11, padding: 10, display: "flex", gap: 12, flexWrap: "wrap" }}>
                  {availableTools.map((t) => (
                    <label key={t.name} style={{ fontSize: 12, display: "flex", gap: 6, alignItems: "center" }}>
                      <input
                        type="checkbox"
                        checked={selectedTools.includes(t.name)}
                        onChange={(e) =>
                          setSelectedTools((prev) =>
                            e.target.checked ? [...prev, t.name] : prev.filter((item) => item !== t.name)
                          )
                        }
                      />
                      {t.name}
                    </label>
                  ))}
                </div>
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Creating…" : "Create agent"}
              </button>
            </form>
          </div>
        </div>
      )}

      {testTarget && (
        <div className="modal-backdrop" onClick={() => setTestTarget(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 24, fontWeight: 400, margin: 0 }}>
                Test agent: {testTarget.name}
              </h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setTestTarget(null)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={runAgentTest}>
              <div>
                <label className="label">Prompt</label>
                <textarea className="input" rows={3} required value={testInput} onChange={(e) => setTestInput(e.target.value)} />
              </div>
              <button className="btn btn-primary" type="submit" disabled={testBusy}>
                {testBusy ? "Executing…" : <><Play size={13} /> Run Agent Test</>}
              </button>
            </form>
            {testOutput && (
              <div className="card" style={{ marginTop: 16, padding: 14, background: "var(--beige)" }}>
                <div className="eyebrow" style={{ marginBottom: 6 }}>Agent output</div>
                <pre style={{ margin: 0, fontSize: 12, whiteSpace: "pre-wrap" }}>{testOutput}</pre>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
