"use client";

import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, X } from "lucide-react";
import { api, MemberItem } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type Invitation = { id: string; email: string; role: string; expires_at: string; accepted_at?: string | null };
type AuditEntry = { id: string; action: string; resource_type: string; resource_id?: string | null; created_at: string };

export function TeamManager() {
  const qc = useQueryClient();
  const { me } = useWorkspace();
  const orgId = me?.organization.id || "";
  const [modal, setModal] = useState(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("developer");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const { data: members = [] } = useQuery({
    queryKey: ["org-members", orgId],
    enabled: Boolean(orgId),
    queryFn: () => api<MemberItem[]>(`/api/v1/organizations/${orgId}/members`),
  });

  const { data: invites = [] } = useQuery({
    queryKey: ["org-invites", orgId],
    enabled: Boolean(orgId),
    queryFn: () => api<Invitation[]>(`/api/v1/organizations/${orgId}/invitations`),
  });

  const { data: auditLogs = [] } = useQuery({
    queryKey: ["audit-logs", orgId],
    enabled: Boolean(orgId),
    queryFn: () => api<AuditEntry[]>("/api/v1/audit-logs"),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      api<{ development_token?: string }>(`/api/v1/organizations/${orgId}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email, role }),
      }),
    onSuccess: async (res) => {
      setModal(false);
      setEmail("");
      setNotice(
        res.development_token
          ? `Invitation created. Dev invite token: ${res.development_token}`
          : "Invitation created."
      );
      await qc.invalidateQueries({ queryKey: ["org-invites", orgId] });
    },
    onError: (e) => setError(e instanceof Error ? e.message : "Failed to send invitation"),
  });

  async function updateRole(memberId: string, nextRole: string) {
    await api(`/api/v1/organizations/${orgId}/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify({ role: nextRole }),
    });
    await qc.invalidateQueries({ queryKey: ["org-members", orgId] });
  }

  async function removeMember(memberId: string) {
    if (!confirm("Remove this member from the organization?")) return;
    await api(`/api/v1/organizations/${orgId}/members/${memberId}`, { method: "DELETE" });
    await qc.invalidateQueries({ queryKey: ["org-members", orgId] });
  }

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <div className="eyebrow">RBAC & Governance</div>
          <h1 className="dash-title">Team & Permissions</h1>
          <p className="muted" style={{ fontSize: 13 }}>
            Manage organization members, RBAC roles (Owner, Admin, Developer, Viewer), invitations, and audit logs.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => { setError(""); setModal(true); }}>
          <Plus size={14} /> Invite member
        </button>
      </div>

      {notice && <div className="success" style={{ marginTop: 14 }}>{notice}</div>}
      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      <section className="card" style={{ marginTop: 20, padding: 20 }}>
        <strong style={{ fontSize: 14 }}>Organization Members</strong>
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="data-table">
            <thead>
              <tr><th>MEMBER</th><th>EMAIL</th><th>ROLE</th><th>JOINED</th><th></th></tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id}>
                  <td><strong>{m.full_name}</strong></td>
                  <td className="muted">{m.email}</td>
                  <td>
                    <select
                      aria-label={`Role for ${m.full_name}`}
                      className="input"
                      style={{ width: 130, padding: "5px 8px" }}
                      value={m.role}
                      onChange={(e) => updateRole(m.id, e.target.value)}
                    >
                      <option value="owner">owner</option>
                      <option value="admin">admin</option>
                      <option value="developer">developer</option>
                      <option value="viewer">viewer</option>
                    </select>
                  </td>
                  <td className="muted">{new Date(m.created_at).toLocaleDateString()}</td>
                  <td>
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => removeMember(m.id)}>
                      <Trash2 size={12} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 16 }}>
        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Pending Invitations</strong>
          {invites.length === 0 ? (
            <p className="muted" style={{ fontSize: 12.5, marginTop: 12 }}>No invitations sent.</p>
          ) : (
            <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
              {invites.map((i) => (
                <div key={i.id} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 10, fontSize: 12 }}>
                  <strong>{i.email}</strong> · <span className="status">{i.role}</span>
                  <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
                    {i.accepted_at ? "Accepted" : `Expires ${new Date(i.expires_at).toLocaleDateString()}`}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card" style={{ padding: 20 }}>
          <strong style={{ fontSize: 14 }}>Recent Audit Logs</strong>
          {auditLogs.length === 0 ? (
            <p className="muted" style={{ fontSize: 12.5, marginTop: 12 }}>No audit log entries yet.</p>
          ) : (
            <div style={{ display: "grid", gap: 8, marginTop: 12, maxHeight: 240, overflowY: "auto" }}>
              {auditLogs.map((a) => (
                <div key={a.id} style={{ borderBottom: "1px solid var(--line)", paddingBottom: 8, fontSize: 12 }}>
                  <strong>{a.action}</strong> <span className="muted">({a.resource_type})</span>
                  <div className="muted" style={{ fontSize: 10.5 }}>{new Date(a.created_at).toLocaleString()}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 className="serif" style={{ fontSize: 26, fontWeight: 400, margin: 0 }}>Invite team member</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setModal(false)}><X size={14} /></button>
            </div>
            <form className="form-stack" onSubmit={(e: FormEvent) => { e.preventDefault(); setError(""); inviteMutation.mutate(); }}>
              <div>
                <label className="label">Email address</label>
                <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="colleague@company.com" />
              </div>
              <div>
                <label className="label">Role</label>
                <select className="input" value={role} onChange={(e) => setRole(e.target.value)}>
                  <option value="developer">developer</option>
                  <option value="admin">admin</option>
                  <option value="viewer">viewer</option>
                  <option value="owner">owner</option>
                </select>
              </div>
              {error && <div className="error">{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={inviteMutation.isPending}>
                {inviteMutation.isPending ? "Sending…" : "Send invitation"}
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
