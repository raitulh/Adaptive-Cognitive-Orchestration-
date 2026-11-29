const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function csrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const entry = document.cookie.split("; ").find((part) => part.startsWith("aco_csrf="));
  return entry ? decodeURIComponent(entry.split("=").slice(1).join("=")) : undefined;
}

export function getApiUrl(): string {
  return API_URL;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const csrf = csrfToken();
  if (csrf && !["GET", "HEAD", "OPTIONS"].includes((init.method || "GET").toUpperCase())) {
    headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      typeof data.detail === "string"
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map((d: { msg?: string }) => d.msg || "Validation error").join(", ")
          : `Request failed (${response.status})`;
    throw new Error(message);
  }
  return data as T;
}

export type MeResponse = {
  user: { id: string; email: string; full_name: string; is_verified: boolean; mfa_enabled: boolean };
  profile: { display_name: string; timezone_name: string; bio: string };
  organization: { id: string; name: string; slug: string };
  organizations: { id: string; name: string; slug: string; role: string }[];
  role: string;
};

export type Project = {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string;
  environment: string;
  status: string;
  created_at: string;
  updated_at: string;
};

export type AgentItem = {
  id: string;
  project_id: string;
  name: string;
  role: string;
  current_version: number;
  status: string;
  config: Record<string, unknown>;
  created_at: string;
};

export type OrchestratorItem = {
  id: string;
  project_id: string;
  parent_orchestrator_id?: string | null;
  name: string;
  strategy: string;
  current_version: number;
  status: string;
  config: {
    agent_ids?: string[];
    child_orchestrator_ids?: string[];
    max_concurrency?: number;
    adaptive?: boolean;
    delegation_enabled?: boolean;
    failure_policy?: string;
  };
  created_at: string;
};

export type WorkflowItem = {
  id: string;
  project_id: string;
  name: string;
  description: string;
  version: number;
  is_active: boolean;
  definition: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type ExecutionItem = {
  id: string;
  project_id: string;
  orchestrator_id?: string | null;
  workflow_id?: string | null;
  trigger_type?: string;
  input: string;
  status: string;
  version?: number;
  fencing_token?: number;
  worker_id?: string | null;
  strategy?: string | null;
  output: string;
  error?: string | null;
  attempt_count?: number;
  total_tokens?: number;
  estimated_cost_usd?: number;
  duration_ms?: number | null;
  approved_nodes?: string[];
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
};

export type ExecutionDetail = ExecutionItem & {
  tasks: {
    id: string;
    node_key: string;
    name: string;
    node_type: string;
    status: string;
    attempt: number;
    priority?: number;
    fencing_token?: number;
    worker_id?: string | null;
    output: string;
    error?: string | null;
  }[];
  steps: {
    id: string;
    step_index: number;
    step_type: string;
    actor: string;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
    latency_ms: number;
  }[];
  checkpoints: {
    id: string;
    schema_version?: number;
    checkpoint_type?: string;
    step_index: number;
    completed_nodes: string[];
    skipped_nodes: string[];
    failed_nodes?: string[];
    pending_approval_node?: string | null;
    object_key?: string | null;
    created_at: string;
  }[];
  evaluation?: {
    passed: boolean;
    quality_score: number;
    completeness_score: number;
    constraint_score: number;
    efficiency_score: number;
    incomplete_reasons: string[];
  } | null;
  workflow_snapshot?: {
    nodes?: Record<string, unknown>[];
    edges?: Record<string, unknown>[];
  } | null;
};

export type MemoryItem = {
  id: string;
  project_id?: string | null;
  agent_id?: string | null;
  scope: string;
  memory_type: string;
  content: string;
  importance: number;
  version: number;
  metadata: Record<string, unknown>;
  expires_at?: string | null;
  created_at: string;
  score?: number;
  rrf_score?: number;
};

export type ToolItem = {
  id: string;
  name: string;
  description: string;
  kind: string;
  version: string;
  input_schema: Record<string, unknown>;
  permission_scope: string;
  requires_approval: boolean;
  is_builtin: boolean;
};

export type ModelConnectionItem = {
  id: string;
  project_id?: string | null;
  name: string;
  provider: string;
  model: string;
  base_url?: string | null;
  has_credentials: boolean;
  is_default: boolean;
  last_tested_at?: string | null;
  last_status?: string | null;
  created_at: string;
};

export type KeyItem = {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at?: string | null;
  expires_at?: string | null;
  revoked: boolean;
};

export type MemberItem = {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
};

export type NotificationItem = {
  id: string;
  title: string;
  body: string;
  severity: string;
  read: boolean;
  created_at: string;
};
