"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, Trash2, X } from "lucide-react";
import { api, ToolItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

export function ToolsManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [testTarget, setTestTarget] = useState<ToolItem | null>(null);
  const [testArgs, setTestArgs] = useState('{"expression": "12 * 4 + 2"}');
  const [testResult, setTestResult] = useState("");

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [kind, setKind] = useState("json_transform");
  const [permissionScope, setPermissionScope] = useState("tool:execute");
  const [requiresApproval, setRequiresApproval] = useState(false);
  const [schemaText, setSchemaText] = useState('{"type": "object", "properties": {"data": {"type": "string"}}, "required": ["data"]}');
  const [error, setError] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["tools", projectId],
    queryFn: () => api<{ builtins: ToolItem[]; custom: ToolItem[] }>(`/api/v1/tools${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api("/api/v1/tools", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId || null,
          name,
          description,
          kind,
          permission_scope: permissionScope,
          requires_approval: requiresApproval,
          input_schema: JSON.parse(schemaText),
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      setName("");
      setDescription("");
      await qc.invalidateQueries({ queryKey: ["tools"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to register tool"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/tools/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tools"] }),
  });

  async function runToolTest(e: FormEvent) {
    e.preventDefault();
    if (!testTarget) return;
    setError("");
    setTestResult("");
    try {
      const res = await api<{ output: unknown }>(`/api/v1/tools/${testTarget.id}/test`, {
        method: "POST",
        body: JSON.stringify({ arguments: JSON.parse(testArgs), approved: true }),
      });
      setTestResult(JSON.stringify(res.output, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tool test failed");
    }
  }

  const allTools = [...(data?.builtins || []), ...(data?.custom || [])];

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Tool & Protocol Registry</div>
          <h1 className="dash-title">Tools</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Manage permission-scoped built-in tools and register custom JSON-schema validated tools.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => { setError(""); setModal(true); }}>
          <Plus size={14} /> Register tool
        </button>
      </div>

      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      <section className="card" style={{ marginTop: 22, padding: 20 }}>
        {isLoading ? (
          <p className="muted">Loading tool registry…</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>TOOL</th>
                  <th>KIND</th>
                  <th>PERMISSION SCOPE</th>
                  <th>APPROVAL</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {allTools.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <strong>{t.name}</strong> <span className="muted" style={{ fontSize: 11 }}>v{t.version}</span>
                      <div className="muted" style={{ fontSize: 11.5 }}>{t.description}</div>
                    </td>
                    <td><span className="status">{t.kind}</span></td>
                    <td><code>{t.permission_scope}</code></td>
                    <td className="muted">{t.requires_approval ? "Required" : "Policy default"}</td>
                    <td>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => {
                            setTestTarget(t);
                            setTestResult("");
                            if (t.name === "calculator") setTestArgs('{"expression": "12 * 4 + 2"}');
                            else if (t.name === "json_processor") setTestArgs('{"data": "{\\"a\\": 42}", "operation": "extract", "path": "a"}');
                            else setTestArgs("{}");
                          }}
                        >
                          <Play size={12} /> Test
                        </button>
                        {!t.is_builtin && (
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => deleteMutation.mutate(t.id)}>
                            <Trash2 size={12} />
                          </button>
                        )}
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
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Register custom tool</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={(e: FormEvent) => { e.preventDefault(); setError(""); createMutation.mutate(); }}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Tool name</label>
                  <input className="input" required pattern="^[a-zA-Z0-9_-]+$" value={name} onChange={(e) => setName(e.target.value)} placeholder="custom_formatter" />
                </div>
                <div>
                  <label className="label">Kind</label>
                  <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
                    <option value="json_transform">json_transform</option>
                    <option value="http">http</option>
                    <option value="mcp">mcp</option>
                    <option value="custom">custom</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="label">Description</label>
                <input className="input" required value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Describe tool capability" />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Permission scope</label>
                  <input className="input" value={permissionScope} onChange={(e) => setPermissionScope(e.target.value)} />
                </div>
                <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5, paddingTop: 22 }}>
                  <input type="checkbox" checked={requiresApproval} onChange={(e) => setRequiresApproval(e.target.checked)} /> Require human approval
                </label>
              </div>
              <div>
                <label className="label">Input JSON Schema</label>
                <textarea className="input" rows={4} style={{ fontSize: 12 }} value={schemaText} onChange={(e) => setSchemaText(e.target.value)} />
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Registering…" : "Register tool"}
              </button>
            </form>
          </div>
        </div>
      )}

      {testTarget && (
        <div className="modal-backdrop" onClick={() => setTestTarget(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 24, fontWeight: 400, margin: 0 }}>Test tool: {testTarget.name}</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setTestTarget(null)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={runToolTest}>
              <div>
                <label className="label">Arguments (JSON)</label>
                <textarea className="input" rows={4} style={{ fontSize: 12 }} value={testArgs} onChange={(e) => setTestArgs(e.target.value)} />
              </div>
              <button type="submit" className="btn btn-primary"><Play size={13} /> Execute Tool</button>
            </form>
            {testResult && (
              <div className="card" style={{ marginTop: 14, padding: 12, background: "var(--beige)" }}>
                <div className="eyebrow">Output</div>
                <pre style={{ margin: "6px 0 0", fontSize: 12 }}>{testResult}</pre>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
