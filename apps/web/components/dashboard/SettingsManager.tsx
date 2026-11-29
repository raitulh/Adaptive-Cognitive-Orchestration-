"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useWorkspace } from "@/components/WorkspaceContext";

type WebhookItem = { id: string; url: string; events: string[]; is_active: boolean; created_at: string };

export function SettingsManager() {
  const router = useRouter();
  const qc = useQueryClient();
  const { me, refreshWorkspace } = useWorkspace();

  const [fullName, setFullName] = useState(me?.user.full_name || "");
  const [timezoneName, setTimezoneName] = useState(me?.profile?.timezone_name || "UTC");
  const [orgName, setOrgName] = useState(me?.organization.name || "");
  const [mfaSecret, setMfaSecret] = useState("");
  const [mfaUri, setMfaUri] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const { data: webhooks = [] } = useQuery({
    queryKey: ["webhooks"],
    queryFn: () => api<WebhookItem[]>("/api/v1/webhooks"),
  });

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      await api("/api/v1/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName, timezone_name: timezoneName }),
      });
      await refreshWorkspace();
      setNotice("Profile updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update profile");
    }
  }

  async function saveOrg(e: FormEvent) {
    e.preventDefault();
    if (!me) return;
    setError("");
    setNotice("");
    try {
      await api(`/api/v1/organizations/${me.organization.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: orgName }),
      });
      await refreshWorkspace();
      setNotice("Organization updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update organization");
    }
  }

  async function startMfa() {
    const res = await api<{ secret: string; provisioning_uri: string }>("/api/v1/auth/mfa/setup", { method: "POST" });
    setMfaSecret(res.secret);
    setMfaUri(res.provisioning_uri);
  }

  async function confirmMfa(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/api/v1/auth/mfa/enable", { method: "POST", body: JSON.stringify({ code: mfaCode }) });
      setMfaSecret("");
      setMfaUri("");
      setMfaCode("");
      await refreshWorkspace();
      setNotice("MFA TOTP enabled on your account.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid MFA code");
    }
  }

  async function disableMfa() {
    await api("/api/v1/auth/mfa/disable", { method: "POST" });
    await refreshWorkspace();
    setNotice("MFA disabled.");
  }

  async function logoutAll() {
    await api("/api/v1/auth/logout-all", { method: "POST" });
    router.replace("/sign-in");
  }

  async function addWebhook(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const res = await api<{ signing_secret: string }>("/api/v1/webhooks", {
        method: "POST",
        body: JSON.stringify({ url: webhookUrl, events: ["execution.completed", "execution.failed"] }),
      });
      setWebhookUrl("");
      setWebhookSecret(res.signing_secret);
      await qc.invalidateQueries({ queryKey: ["webhooks"] });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Webhook creation failed");
    }
  }

  return (
    <>
      <div>
        <div className="eyebrow">Account & Organization Governance</div>
        <h1 className="dash-title">Settings</h1>
        <p className="muted" style={{ fontSize: 13 }}>
          Configure your profile, TOTP MFA security, active sessions, organization metadata, and signed webhooks.
        </p>
      </div>

      {notice && <div className="success" style={{ marginTop: 14 }}>{notice}</div>}
      {error && <div className="error" style={{ marginTop: 14 }}>{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 20 }}>
        <section className="card" style={{ padding: 22 }}>
          <strong style={{ fontSize: 14 }}>Profile Settings</strong>
          <form className="form-stack" onSubmit={saveProfile}>
            <div>
              <label className="label">Full name</label>
              <input className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>
            <div>
              <label className="label">Timezone</label>
              <input className="input" value={timezoneName} onChange={(e) => setTimezoneName(e.target.value)} />
            </div>
            <button className="btn btn-primary btn-sm" type="submit">Save Profile</button>
          </form>
        </section>

        <section className="card" style={{ padding: 22 }}>
          <strong style={{ fontSize: 14 }}>Organization Settings</strong>
          <form className="form-stack" onSubmit={saveOrg}>
            <div>
              <label className="label">Organization Name</label>
              <input className="input" value={orgName} onChange={(e) => setOrgName(e.target.value)} />
            </div>
            <button className="btn btn-primary btn-sm" type="submit">Update Organization</button>
          </form>
        </section>

        <section className="card" style={{ padding: 22 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheck size={16} color="var(--accent)" />
            <strong style={{ fontSize: 14 }}>Multi-Factor Authentication & Sessions</strong>
          </div>
          <p className="muted" style={{ fontSize: 12, marginTop: 6 }}>
            Status: <strong>{me?.user.mfa_enabled ? "Enabled" : "Disabled"}</strong>
          </p>
          {!me?.user.mfa_enabled ? (
            !mfaSecret ? (
              <button type="button" className="btn btn-secondary btn-sm" onClick={startMfa}>Set up TOTP MFA</button>
            ) : (
              <form className="form-stack" onSubmit={confirmMfa}>
                <div style={{ fontSize: 12, background: "var(--beige)", padding: 10, borderRadius: 10 }}>
                  Secret: <code>{mfaSecret}</code>
                  <div className="muted" style={{ fontSize: 10.5, overflowWrap: "anywhere", marginTop: 4 }}>{mfaUri}</div>
                </div>
                <input className="input" required placeholder="Enter 6-digit TOTP code" value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} />
                <button type="submit" className="btn btn-primary btn-sm">Enable MFA</button>
              </form>
            )
          ) : (
            <button type="button" className="btn btn-danger btn-sm" onClick={disableMfa}>Disable MFA</button>
          )}
          <div style={{ marginTop: 18, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
            <button type="button" className="btn btn-danger btn-sm" onClick={logoutAll}>
              <LogOut size={12} /> Revoke All Sessions (Log Out All Devices)
            </button>
          </div>
        </section>

        <section className="card" style={{ padding: 22 }}>
          <strong style={{ fontSize: 14 }}>Signed Webhooks</strong>
          <p className="muted" style={{ fontSize: 12, marginTop: 4 }}>
            Deliveries include HMAC-SHA256 `X-ACO-Signature-256` and timestamp headers.
          </p>
          <form style={{ display: "flex", gap: 8, marginTop: 12 }} onSubmit={addWebhook}>
            <input className="input" required type="url" value={webhookUrl} onChange={(e) => setWebhookUrl(e.target.value)} placeholder="https://example.com/webhooks/aco" />
            <button type="submit" className="btn btn-primary btn-sm"><Plus size={12} /> Add</button>
          </form>
          {webhookSecret && (
            <div className="success" style={{ marginTop: 10, overflowWrap: "anywhere" }}>
              Signing secret (save once): <code>{webhookSecret}</code>
            </div>
          )}
          <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
            {webhooks.map((w) => (
              <div key={w.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", border: "1px solid var(--line)", borderRadius: 10, padding: 10, fontSize: 12 }}>
                <span style={{ overflowWrap: "anywhere" }}>{w.url}</span>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={async () => {
                    await api(`/api/v1/webhooks/${w.id}`, { method: "DELETE" });
                    await qc.invalidateQueries({ queryKey: ["webhooks"] });
                  }}
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
