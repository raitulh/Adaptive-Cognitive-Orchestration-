"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Plus, Search, Trash2, X } from "lucide-react";
import { api, MemoryItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

const MEMORY_TYPES = [
  "",
  "working",
  "short_term",
  "long_term",
  "episodic",
  "semantic",
  "procedural",
  "project",
  "agent",
  "shared",
  "strategy",
  "execution_history",
];

type MemoryVersionItem = { id: string; version: number; content: string; created_at: string };
type AccessLogItem = { id: string; scope: string; query: string; returned_ids: string[]; latency_ms: number; created_at: string };

export function MemoryManager() {
  const qc = useQueryClient();
  const { projectId } = useWorkspace();
  const [memoryType, setMemoryType] = useState("");
  const [searchText, setSearchText] = useState("");
  const [searchResults, setSearchResults] = useState<MemoryItem[] | null>(null);
  const [modal, setModal] = useState(false);
  const [newType, setNewType] = useState("semantic");
  const [scope, setScope] = useState("default");
  const [content, setContent] = useState("");
  const [importance, setImportance] = useState(0.7);
  const [selectedVersionsId, setSelectedVersionsId] = useState<string | null>(null);
  const [showLogs, setShowLogs] = useState(false);
  const [error, setError] = useState("");

  const { data: items = [], isLoading } = useQuery({
    queryKey: ["memory", projectId, memoryType],
    queryFn: () => {
      const qs = new URLSearchParams();
      if (projectId) qs.set("project_id", projectId);
      if (memoryType) qs.set("memory_type", memoryType);
      return api<MemoryItem[]>(`/api/v1/memory?${qs.toString()}`);
    },
  });

  const { data: versions = [] } = useQuery({
    queryKey: ["memory-versions", selectedVersionsId],
    enabled: Boolean(selectedVersionsId),
    queryFn: () => api<MemoryVersionItem[]>(`/api/v1/memory/${selectedVersionsId}/versions`),
  });

  const { data: accessLogs = [] } = useQuery({
    queryKey: ["memory-access-logs", projectId],
    enabled: showLogs,
    queryFn: () => api<AccessLogItem[]>(`/api/v1/memory/access-logs${projectId ? `?project_id=${projectId}` : ""}`),
  });

  const addMutation = useMutation({
    mutationFn: () =>
      api("/api/v1/memory", {
        method: "POST",
        body: JSON.stringify({
          project_id: projectId || null,
          scope,
          memory_type: newType,
          content,
          importance,
        }),
      }),
    onSuccess: async () => {
      setModal(false);
      setContent("");
      setSearchResults(null);
      await qc.invalidateQueries({ queryKey: ["memory"] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to save memory"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/memory/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["memory"] }),
  });

  async function runSearch(e: FormEvent) {
    e.preventDefault();
    if (!searchText.trim()) {
      setSearchResults(null);
      return;
    }
    try {
      const rows = await api<MemoryItem[]>("/api/v1/memory/search", {
        method: "POST",
        body: JSON.stringify({
          query: searchText,
          project_id: projectId || null,
          memory_type: memoryType || null,
          limit: 20,
        }),
      });
      setSearchResults(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    }
  }

  const displayed = searchResults ?? items;

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Tenant-Isolated RRF Memory</div>
          <h1 className="dash-title">Memory Explorer</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Hybrid RRF retrieval across lexical, vector, importance, and recency dimensions with full version & access auditing.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn btn-secondary" onClick={() => setShowLogs((v) => !v)}>
            <History size={14} /> {showLogs ? "Hide Access Logs" : "Access Logs"}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setModal(true)}>
            <Plus size={14} /> Add memory
          </button>
        </div>
      </div>

      <div className="card" style={{ padding: 16, marginTop: 20, display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <form onSubmit={runSearch} style={{ display: "flex", gap: 8, flex: 1, minWidth: 240 }}>
          <input
            className="input"
            placeholder="Hybrid RRF search across memories…"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
          />
          <button type="submit" className="btn btn-secondary btn-sm">
            <Search size={13} /> Search
          </button>
          {searchResults && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setSearchResults(null); setSearchText(""); }}>
              Clear
            </button>
          )}
        </form>
        <select aria-label="Filter memory type" className="input" style={{ width: 175 }} value={memoryType} onChange={(e) => setMemoryType(e.target.value)}>
          {MEMORY_TYPES.map((t) => (
            <option key={t || "all"} value={t}>{t || "All memory types"}</option>
          ))}
        </select>
      </div>

      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      {showLogs && (
        <section className="card" style={{ marginTop: 16, padding: 18 }}>
          <strong style={{ fontSize: 13.5 }}>Recent Memory Access Logs</strong>
          {accessLogs.length === 0 ? (
            <p className="muted" style={{ fontSize: 12, marginTop: 8 }}>No retrieval queries recorded yet.</p>
          ) : (
            <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
              {accessLogs.slice(0, 10).map((log) => (
                <div key={log.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: "8px 12px", fontSize: 12 }}>
                  <strong>&ldquo;{log.query}&rdquo;</strong>{" "}
                  <span className="muted">
                    · scope: {log.scope} · hits: {log.returned_ids.length} · {log.latency_ms} ms
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      <section className="card" style={{ marginTop: 16, padding: 20 }}>
        {isLoading ? (
          <p className="muted">Loading memory records…</p>
        ) : displayed.length === 0 ? (
          <p className="muted" style={{ padding: 28, textAlign: "center" }}>No memory entries found.</p>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            {displayed.map((m) => (
              <div key={m.id} style={{ border: "1px solid var(--line)", borderRadius: 14, padding: 14, background: "var(--surface)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <span className="status">{m.memory_type}</span>
                    <span className="muted" style={{ fontSize: 11 }}>scope: {m.scope} · v{m.version} · importance {m.importance}</span>
                    {m.score !== undefined && <span className="pill">relevance {m.score}</span>}
                    {m.rrf_score !== undefined && <span className="pill">RRF {m.rrf_score}</span>}
                  </div>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setSelectedVersionsId((prev) => (prev === m.id ? null : m.id))}
                    >
                      <History size={12} /> Versions
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => {
                        if (confirm("Delete this memory entry?")) deleteMutation.mutate(m.id);
                      }}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
                <p style={{ fontSize: 13, lineHeight: 1.65, margin: "10px 0 6px" }}>{m.content}</p>
                <div className="muted" style={{ fontSize: 11 }}>{new Date(m.created_at).toLocaleString()}</div>
                {selectedVersionsId === m.id && versions.length > 0 && (
                  <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px dashed var(--line)", display: "grid", gap: 6 }}>
                    {versions.map((v) => (
                      <div key={v.id} className="muted" style={{ fontSize: 11.5 }}>
                        <strong>v{v.version}</strong> ({new Date(v.created_at).toLocaleString()}): {v.content.slice(0, 140)}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Create memory entry</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form
              className="form-stack"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                setError("");
                addMutation.mutate();
              }}
            >
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label className="label">Memory type</label>
                  <select className="input" value={newType} onChange={(e) => setNewType(e.target.value)}>
                    {MEMORY_TYPES.filter(Boolean).map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label">Scope</label>
                  <input className="input" value={scope} onChange={(e) => setScope(e.target.value)} />
                </div>
              </div>
              <div>
                <label className="label">Importance (0.0 – 1.0)</label>
                <input className="input" type="number" step="0.1" min={0} max={1} value={importance} onChange={(e) => setImportance(Number(e.target.value))} />
              </div>
              <div>
                <label className="label">Content</label>
                <textarea className="input" rows={4} required value={content} onChange={(e) => setContent(e.target.value)} placeholder="Store architectural fact, lesson, or context…" />
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={addMutation.isPending}>
                {addMutation.isPending ? "Saving…" : "Store memory"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
