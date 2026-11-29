"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api, KeyItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

export function ApiKeysManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState("executions:read,executions:write");
  const [expiresDays, setExpiresDays] = useState("90");
  const [revealedKey, setRevealedKey] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const { data: keys = [], isLoading } = useQuery({
    queryKey: ["api-keys", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<KeyItem[]>(`/api/v1/api-keys?project_id=${projectId}`),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api<{ key: string; warning: string }>("/api/v1/api-keys", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId,
          name,
          scopes: scopes.split(",").map((s) => s.trim()).filter(Boolean),
          expires_in_days: expiresDays ? Number(expiresDays) : null,
        }),
      }),
    onSuccess: async (res) => {
      setModal(false);
      setName("");
      setRevealedKey(res.key);
      setNotice(res.warning);
      await qc.invalidateQueries({ queryKey: ["api-keys", projectId] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to create API key"),
  });

  async function rotateKey(id: string) {
    if (!confirm("Rotate this API key? The previous secret will stop working immediately.")) return;
    const res = await api<{ key: string; warning: string }>(`/api/v1/api-keys/${id}/rotate`, { method: "POST" });
    setRevealedKey(res.key);
    setNotice(res.warning);
    await qc.invalidateQueries({ queryKey: ["api-keys", projectId] });
  }

  async function revokeKey(id: string) {
    if (!confirm("Revoke this API key permanently?")) return;
    await api(`/api/v1/api-keys/${id}`, { method: "DELETE" });
    await qc.invalidateQueries({ queryKey: ["api-keys", projectId] });
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">SDK Authentication</div>
          <h1 className="dash-title">API Keys</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Project-scoped Bearer keys hashed at rest. New secrets are revealed exactly once.
          </p>
        </div>
        <button type="button" className="btn btn-primary" disabled={!projectId} onClick={() => { setError(""); setModal(true); }}>
          <Plus size={14} /> Create API key
        </button>
      </div>

      {notice && <div className="success" style={{ marginTop: 14 }}>{notice}</div>}
      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}
      {revealedKey && (
        <div className="card" style={{ marginTop: 14, padding: 16 }}>
          <strong style={{ fontSize: 12.5 }}>Secret key (copy now — hidden on refresh)</strong>
          <div style={{ display: "flex", gap: 10, marginTop: 8, alignItems: "center" }}>
            <code style={{ flex: 1, overflowWrap: "anywhere", fontSize: 12 }}>{revealedKey}</code>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => navigator.clipboard.writeText(revealedKey)}>
              <Copy size={12} /> Copy
            </button>
          </div>
        </div>
      )}

      <section className="card" style={{ marginTop: 20, padding: 20 }}>
        {!projectId ? (
          <p className="muted">Select or create a project first.</p>
        ) : isLoading ? (
          <p className="muted">Loading API keys…</p>
        ) : keys.length === 0 ? (
          <p className="muted" style={{ textAlign: "center", padding: 24 }}>No API keys created for this project.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>NAME</th><th>PREFIX</th><th>SCOPES</th><th>LAST USED</th><th>STATUS</th><th>ACTIONS</th></tr>
              </thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k.id}>
                    <td><strong>{k.name}</strong></td>
                    <td><code>{k.prefix}…</code></td>
                    <td className="muted">{k.scopes.join(", ")}</td>
                    <td className="muted">{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</td>
                    <td><span className={`status ${k.revoked ? "failed" : "completed"}`}>{k.revoked ? "revoked" : "active"}</span></td>
                    <td>
                      {!k.revoked && (
                        <div style={{ display: "flex", gap: 8 }}>
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => rotateKey(k.id)}>
                            <RefreshCw size={12} /> Rotate
                          </button>
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => revokeKey(k.id)}>
                            <Trash2 size={12} /> Revoke
                          </button>
                        </div>
                      )}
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
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Create API key</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={(e: FormEvent) => { e.preventDefault(); setError(""); createMutation.mutate(); }}>
              <div>
                <label className="label">Key name</label>
                <input className="input" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="CI Pipeline Key" />
              </div>
              <div>
                <label className="label">Scopes (comma-separated)</label>
                <input className="input" value={scopes} onChange={(e) => setScopes(e.target.value)} />
              </div>
              <div>
                <label className="label">Expires in days (optional)</label>
                <input className="input" type="number" min={1} max={3650} value={expiresDays} onChange={(e) => setExpiresDays(e.target.value)} />
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Generating…" : "Generate API Key"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
