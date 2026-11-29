"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Edit3, Plus, Trash2, X } from "lucide-react";
import { api, Project } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

export function ProjectsManager() {
  const qc = useQueryClient();
  const { refreshWorkspace, setProjectId } = useWorkspace();
  const [modal, setModal] = useState(false);
  const [editing, setEditing] = useState<Project | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [environment, setEnvironment] = useState("development");
  const [error, setError] = useState("");

  const { data: projects = [], isLoading } = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<Project[]>("/api/v1/projects"),
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (editing) {
        return api<Project>(`/api/v1/projects/${editing.id}`, {
          method: "PATCH",
          body: JSON.stringify({ name, description, environment }),
        });
      }
      return api<Project>("/api/v1/projects", {
        method: "POST",
        body: JSON.stringify({ name, description, environment }),
      });
    },
    onSuccess: async (proj) => {
      setModal(false);
      setEditing(null);
      setProjectId(proj.id);
      await qc.invalidateQueries({ queryKey: ["projects"] });
      await refreshWorkspace();
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to save project"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`/api/v1/projects/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["projects"] });
      await refreshWorkspace();
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to delete project"),
  });

  function openCreate() {
    setError("");
    setEditing(null);
    setName("");
    setDescription("");
    setEnvironment("development");
    setModal(true);
  }

  function openEdit(proj: Project) {
    setError("");
    setEditing(proj);
    setName(proj.name);
    setDescription(proj.description);
    setEnvironment(proj.environment);
    setModal(true);
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    saveMutation.mutate();
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">Control Plane</div>
          <h1 className="dash-title">Projects</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Organize agents, orchestrators, workflows, tools, and memory into isolated project workspaces.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={openCreate}>
          <Plus size={14} /> Create project
        </button>
      </div>

      {error && <div className="error" style={{ marginTop: 16 }}>{error}</div>}

      <section className="card" style={{ marginTop: 22, padding: 20 }}>
        {isLoading ? (
          <p className="muted">Loading projects…</p>
        ) : projects.length === 0 ? (
          <div style={{ textAlign: "center", padding: 36 }}>
            <strong style={{ fontSize: 14 }}>No projects yet</strong>
            <p className="muted" style={{ fontSize: 12.5 }}>Create your first project to register agents and orchestrators.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>NAME</th>
                  <th>ENVIRONMENT</th>
                  <th>DESCRIPTION</th>
                  <th>CREATED</th>
                  <th>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <strong>{p.name}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>{p.slug}</div>
                    </td>
                    <td><span className="status">{p.environment}</span></td>
                    <td className="muted">{p.description || "—"}</td>
                    <td className="muted">{new Date(p.created_at).toLocaleDateString()}</td>
                    <td>
                      <div style={{ display: "flex", gap: 8 }}>
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => openEdit(p)}>
                          <Edit3 size={12} /> Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => {
                            if (confirm(`Delete project '${p.name}' and all its executions?`)) {
                              deleteMutation.mutate(p.id);
                            }
                          }}
                        >
                          <Trash2 size={12} /> Delete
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
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>
                {editing ? "Edit project" : "Create project"}
              </h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}>
                <X size={14} />
              </button>
            </div>
            <form className="form-stack" onSubmit={onSubmit}>
              <div>
                <label className="label">Project name</label>
                <input className="input" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="Production Research Lab" />
              </div>
              <div>
                <label className="label">Default environment</label>
                <select className="input" value={environment} onChange={(e) => setEnvironment(e.target.value)}>
                  <option value="development">development</option>
                  <option value="staging">staging</option>
                  <option value="production">production</option>
                </select>
              </div>
              <div>
                <label className="label">Description</label>
                <textarea className="input" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Purpose and scope of this project" />
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={saveMutation.isPending}>
                {saveMutation.isPending ? "Saving…" : editing ? "Save changes" : "Create project"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
