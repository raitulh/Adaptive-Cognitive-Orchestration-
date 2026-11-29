"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import { api, ModelConnectionItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type ProviderSpec = { id: string; name: string; requires_key: boolean; supports_local: boolean; default_model: string };

export function ModelsManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [name, setName] = useState("");
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("llama3.2");
  const [baseUrl, setBaseUrl] = useState("http://localhost:11434");
  const [apiKey, setApiKey] = useState("");
  const [isDefault, setIsDefault] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");

  const { data: providers = [] } = useQuery({
    queryKey: ["providers"],
    queryFn: () => api<ProviderSpec[]>("/api/v1/providers"),
  });

  const { data: connections = [], isLoading } = useQuery({
    queryKey: ["model-connections", projectId],
    queryFn: () => api<ModelConnectionItem[]>(`/api/v1/models/connections${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api("/api/v1/models/connections", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId || null,
          name,
          provider,
          model,
          base_url: baseUrl || null,
          api_key: apiKey || null,
          is_default: isDefault,
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      setApiKey("");
      await qc.invalidateQueries({ queryKey: ["model-connections"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to save model connection"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/models/connections/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["model-connections"] }),
  });

  async function testConnection(id: string) {
    setError("");
    setStatusMsg("");
    try {
      const res = await api<{ ok: boolean; provider: string; error?: string }>("/api/v1/providers/test", {
        method: "POST",
        body: JSON.stringify({ connection_id: id }),
      });
      setStatusMsg(res.ok ? `Provider '${res.provider}' responded healthy.` : `Provider unreachable: ${res.error || "check endpoint/key"}`);
      await qc.invalidateQueries({ queryKey: ["model-connections"] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Test failed");
    }
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Model Independence</div>
          <h1 className="dash-title">Model Providers</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Connect OpenAI, Anthropic, Google Gemini, Ollama local endpoints, and OpenAI-compatible gateways. Credentials are envelope-encrypted and never exposed back.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => { setError(""); setModal(true); }}>
          <Plus size={14} /> Add model connection
        </button>
      </div>

      {statusMsg && <div className="success" style={{ marginTop: 14 }}>{statusMsg}</div>}
      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: 10, marginTop: 20 }}>
        {providers.map((p) => (
          <div key={p.id} className="card" style={{ padding: 14 }}>
            <strong style={{ fontSize: 13 }}>{p.name}</strong>
            <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
              default: <code>{p.default_model}</code>
            </div>
          </div>
        ))}
      </div>

      <section className="card" style={{ marginTop: 18, padding: 20 }}>
        {isLoading ? (
          <p className="muted">Loading connections…</p>
        ) : connections.length === 0 ? (
          <p className="muted" style={{ padding: 28, textAlign: "center" }}>
            No saved model connections yet. The credential-free <code>mock</code> provider is always available.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>CONNECTION</th>
                  <th>PROVIDER / MODEL</th>
                  <th>CREDENTIALS</th>
                  <th>STATUS</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {connections.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <strong>{c.name}</strong> {c.is_default && <span className="pill">default</span>}
                      {c.base_url && <div className="muted" style={{ fontSize: 11 }}>{c.base_url}</div>}
                    </td>
                    <td><span className="status">{c.provider}</span> <code>{c.model}</code></td>
                    <td className="muted">
                      {c.has_credentials ? <><ShieldCheck size={13} style={{ display: "inline", marginRight: 4 }} />Encrypted</> : "None"}
                    </td>
                    <td>
                      <span className={`status ${c.last_status === "healthy" ? "completed" : ""}`}>
                        {c.last_status || "untested"}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => testConnection(c.id)}>
                          <CheckCircle2 size={12} /> Test
                        </button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => deleteMutation.mutate(c.id)}>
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
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Add model connection</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={(e: FormEvent) => { e.preventDefault(); setError(""); createMutation.mutate(); }}>
              <div>
                <label className="label">Connection name</label>
                <input className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Local Ollama Llama" />
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Provider</label>
                  <select
                    className="input"
                    value={provider}
                    onChange={(e) => {
                      const v = e.target.value;
                      setProvider(v);
                      const spec = providers.find((p) => p.id === v);
                      if (spec) setModel(spec.default_model);
                      setBaseUrl(v === "ollama" ? "http://localhost:11434" : "");
                    }}
                  >
                    {providers.map((p) => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label">Model</label>
                  <input className="input" required value={model} onChange={(e) => setModel(e.target.value)} />
                </div>
              </div>
              <div>
                <label className="label">Base URL (optional / Ollama endpoint)</label>
                <input className="input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://api.openai.com/v1 or http://localhost:11434" />
              </div>
              <div>
                <label className="label">API Key (encrypted at rest, never shown again)</label>
                <input className="input" type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="Leave empty for mock / Ollama" />
              </div>
              <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5 }}>
                <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} /> Set as organization default
              </label>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Encrypting & saving…" : "Save connection"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
