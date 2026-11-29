export type DocSection = {
  title: string;
  body: string;
  code?: string;
  codeTitle?: string;
};

export type DocPageEntry = {
  slug: string;
  category: string;
  title: string;
  lead: string;
  sections: DocSection[];
};

export const DOC_PAGES: DocPageEntry[] = [
  {
    slug: "introduction",
    category: "Getting Started",
    title: "Introduction to ACO",
    lead: "Adaptive Cognitive Orchestration (ACO) is an independent Python multi-orchestrator runtime paired with a PostgreSQL-backed developer control plane.",
    sections: [
      {
        title: "One Intelligence. Multiple Orchestrators. Adaptive Execution.",
        body: "ACO separates core agent/DAG runtime execution from control-plane persistence and monitoring. You can run ACO entirely in-process in Python without creating an account, or deploy the FastAPI + Worker + Next.js stack for multi-tenant durable orchestration.",
      },
      {
        title: "No hidden orchestration wrappers",
        body: "ACO implements its own Cognitive Core, Meta-Orchestrator, Dynamic OrchestratorManager, DAG validator, priority scheduler, memory engine, recovery checkpoints, and contextual-bandit strategy selector.",
      },
    ],
  },
  {
    slug: "getting-started/installation",
    category: "Getting Started",
    title: "Installation",
    lead: "Install the core Python package or launch the complete Docker Compose stack.",
    sections: [
      {
        title: "Install the Python SDK & CLI",
        body: "Requires Python 3.11 or newer. Core dependencies are lightweight (Pydantic, httpx, cryptography).",
        codeTitle: "bash",
        code: "python -m pip install -e packages/aco-core\naco --help",
      },
      {
        title: "Full Control Plane with Docker Compose",
        body: "Copy .env.example to .env, replace SECRET_KEY and POSTGRES_PASSWORD, and boot PostgreSQL (pgvector), Redis, MinIO, API, Worker, Scheduler, and Web.",
        codeTitle: "bash",
        code: "cp .env.example .env\ndocker compose up --build",
      },
    ],
  },
  {
    slug: "getting-started/quickstart",
    category: "Getting Started",
    title: "Quickstart",
    lead: "Scaffold a local project and run your first adaptive multi-agent team in under two minutes.",
    sections: [
      {
        title: "Scaffold & run locally",
        body: "Use `aco init` or import Engine, Agent, and Orchestrator directly in Python.",
        codeTitle: "quickstart.py",
        code: `import asyncio
from aco import Engine, Agent, Orchestrator

async def main():
    researcher = Agent(name="researcher", role="Research specialist")
    developer = Agent(name="developer", role="Software engineer")
    team = Orchestrator(name="dev-team", agents=[researcher, developer], strategy="adaptive")
    async with Engine(name="quickstart") as engine:
        result = await engine.run("Design a modular task scheduler", orchestrator=team)
        print(result.status, result.strategy)
        print(result.output)

asyncio.run(main())`,
      },
    ],
  },
  {
    slug: "concepts/core-concepts",
    category: "Core Concepts",
    title: "Core Concepts",
    lead: "Understand Agents, Orchestrators, Workflows, Policies, Checkpoints, and Memory.",
    sections: [
      {
        title: "Building blocks",
        body: "Agents wrap model providers, system instructions, and scoped tools. Orchestrators coordinate teams of agents or child orchestrators under explicit concurrency and failure policies. Workflows express explicit TaskNode DAGs with conditional edges and human-approval gates.",
      },
    ],
  },
  {
    slug: "architecture/overview",
    category: "Architecture",
    title: "Architecture Overview",
    lead: "System trust boundaries between Core Engine, Control Plane API, PostgreSQL, Redis, and Workers.",
    sections: [
      {
        title: "Authoritative persistence & outbox",
        body: "PostgreSQL is the single source of truth for configurations, executions, tasks, checkpoints, and memory. Every queued job and event writes to transactional_outbox in the same transaction before Redis Streams notification.",
      },
      {
        title: "Worker lease & fencing",
        body: "Workers claim queued or expired-lease executions via SELECT ... FOR UPDATE SKIP LOCKED, renew leases during active turns, and check worker_id fencing before committing terminal state.",
      },
    ],
  },
  {
    slug: "concepts/engines",
    category: "Core Engine",
    title: "Cognitive Core & Engines",
    lead: "Task normalization, intent classification, complexity scoring, and plan generation.",
    sections: [
      {
        title: "CognitiveCore & MetaOrchestrator",
        body: "CognitiveCore normalizes requests, classifies intent (research, engineering, data_analysis, tool_automation, review), estimates complexity, and validates ExecutionPlan constraints before dispatching to MetaOrchestrator.",
      },
    ],
  },
  {
    slug: "concepts/agents",
    category: "Core Engine",
    title: "Agents & Runtime",
    lead: "Instruction framing, tool-call budgets, structured JSON output validation, and AgentMailbox.",
    sections: [
      {
        title: "Scoped agent execution",
        body: "Each Agent enforces allowed_tools, permission scopes, max_tool_calls, timeout_seconds, cooperative cancellation, and optional output_schema validation.",
        codeTitle: "agent_tools.py",
        code: `from aco import Agent, create_builtin_tools
tools = create_builtin_tools()
analyst = Agent(name="analyst", tools=["calculator", "json_processor"], permissions=["tool:execute"])`,
      },
    ],
  },
  {
    slug: "concepts/orchestrators",
    category: "Core Engine",
    title: "Orchestrators & Coordination",
    lead: "Sequential, parallel, supervisor, collaborative, hierarchical, and adaptive strategies.",
    sections: [
      {
        title: "Multi-orchestrator hierarchies",
        body: "OrchestratorManager creates topologies from validated OrchestratorConfig specs, enforces max_depth and max_orchestrators, prevents cycles, and supports suspend/resume/terminate lifecycle transitions.",
      },
    ],
  },
  {
    slug: "concepts/cognitive-dag",
    category: "Core Engine",
    title: "Cognitive DAG Engine",
    lead: "Cycle detection, topological levels, conditional routing, and bounded dynamic expansion.",
    sections: [
      {
        title: "Safe conditional routing & expansion",
        body: "DAG validates duplicate IDs, self-dependencies, unknown targets, and cycles before executing a single node. EdgeConditions and AST-whitelisted condition expressions route branches safely without arbitrary eval().",
      },
    ],
  },
  {
    slug: "concepts/task-scheduling",
    category: "Core Engine",
    title: "Task Scheduling",
    lead: "Priority dispatch, bounded concurrency, token-bucket rate limits, and dead-letter queues.",
    sections: [
      {
        title: "TaskScheduler invariants",
        body: "Nodes are scheduled by topological dependency readiness and priority. Global, workflow, and per-orchestrator concurrency semaphores plus AsyncRateLimiter prevent provider saturation.",
      },
    ],
  },
  {
    slug: "concepts/memory-system",
    category: "Memory & Learning",
    title: "Memory System",
    lead: "Eight memory types with TTL expiration, importance scoring, versioning, and tenant isolation.",
    sections: [
      {
        title: "Hybrid retrieval & PostgreSQL pgvector",
        body: "Supports short_term, long_term, episodic, semantic, procedural, project, agent, and shared memories. Search blends lexical matching, cosine vector similarity, importance, and recency strictly scoped to organization_id.",
      },
    ],
  },
  {
    slug: "concepts/adaptive-learning",
    category: "Memory & Learning",
    title: "Adaptive Learning Engine",
    lead: "Interpretable contextual bandit with offline evaluation and approval-gated policy rollouts.",
    sections: [
      {
        title: "ContextualStrategyBandit",
        body: "Extracts safe pre-execution context features (task length, complexity, agent count, tools, hierarchy) and updates ridge-style strategy weights from VerificationEngine rewards. New policy candidates require explicit operator approval before promotion.",
      },
    ],
  },
  {
    slug: "providers/overview",
    category: "Providers & Tools",
    title: "Model Providers",
    lead: "Vendor-independent adapters for OpenAI, Anthropic, Google Gemini, Ollama, and Mock.",
    sections: [
      {
        title: "Configuring providers",
        body: "Register providers programmatically via ProviderRegistry or store envelope-encrypted ModelConnections in the Control Plane.",
        codeTitle: "providers.py",
        code: `from aco import ProviderRegistry, OllamaProvider, AnthropicProvider
providers = ProviderRegistry()
providers.register("ollama", OllamaProvider(base_url="http://localhost:11434"))`,
      },
    ],
  },
  {
    slug: "tools/overview",
    category: "Providers & Tools",
    title: "Tools & Sandbox Policies",
    lead: "Permission scopes, schema validation, approval gates, and SSRF-safe built-in tools.",
    sections: [
      {
        title: "Built-in tools",
        body: "Includes AST-safe calculator, path-restricted read_text_file, json_processor, SSRF-hardened http_client (blocking RFC1918/loopback/metadata IPs), and pluggable SearchBackend. Arbitrary shell execution is never exposed by default.",
      },
    ],
  },
  {
    slug: "protocols/mcp",
    category: "Protocols",
    title: "MCP Integration",
    lead: "JSON-RPC 2.0 MCPClient adapter bridging external tools and resources into ACO.",
    sections: [
      {
        title: "Wrapping MCP tools safely",
        body: "MCPClient validates outbound URLs against SSRF, initializes capabilities, discovers tools/list, and wraps each remote tool as a permission-checked ACO Tool. Note: Do not claim full external MCP certification without running target conformance suites.",
      },
    ],
  },
  {
    slug: "protocols/a2a",
    category: "Protocols",
    title: "A2A Integration",
    lead: "Agent-to-Agent discovery and tasks/send delegation via A2AAdapter.",
    sections: [
      {
        title: "External agent delegation",
        body: "A2AAdapter fetches /.well-known/agent.json cards and dispatches tasks/send JSON-RPC calls over SSRF-validated HTTPS endpoints with bearer authentication.",
      },
    ],
  },
  {
    slug: "runtime/execution-lifecycle",
    category: "Execution & Recovery",
    title: "Execution Lifecycle",
    lead: "Explicit state transitions from pending/planning/queued through terminal states.",
    sections: [
      {
        title: "States & transitions",
        body: "Executions transition cleanly across pending → planning → queued → running → waiting_approval / retrying → completed / failed / cancelled / timed_out, emitting durable ExecutionEvents at every boundary.",
      },
    ],
  },
  {
    slug: "runtime/checkpoints",
    category: "Execution & Recovery",
    title: "Checkpoints & Crash Recovery",
    lead: "Per-level checkpoints persisted in PostgreSQL and object storage for safe worker resume.",
    sections: [
      {
        title: "Resuming interrupted DAGs",
        body: "After each topological level or human_approval pause, TaskScheduler saves completed node IDs and outputs. When another worker reclaims an abandoned lease or an operator approves a gate, already-completed idempotent nodes are skipped.",
      },
    ],
  },
  {
    slug: "runtime/error-handling",
    category: "Execution & Recovery",
    title: "Error Handling & Recovery",
    lead: "Failure categorization, exponential backoff retries, fallback replanning, and DLQ.",
    sections: [
      {
        title: "Failure taxonomy",
        body: "RecoveryEngine distinguishes transient_network, rate_limit, timeout, and worker_lost (retry-eligible) from validation_error, permission_denied, and permanent_error. Exhausted executions move to dead_letter_jobs for operator inspection and replay.",
      },
    ],
  },
  {
    slug: "security/overview",
    category: "Security",
    title: "Security Architecture",
    lead: "Multi-tenant RLS, Argon2id, HttpOnly sessions, TOTP MFA, envelope encryption, and SSRF guards.",
    sections: [
      {
        title: "Defense in depth",
        body: "Every organization resource enforces backend RBAC (owner > admin > developer > viewer) plus PostgreSQL Row-Level Security. Model keys use AES-256-GCM envelope encryption (EnvelopeCipher) and are never returned to clients.",
      },
    ],
  },
  {
    slug: "api/overview",
    category: "Reference",
    title: "REST & SDK API Reference",
    lead: "Versioned /api/v1 endpoints documented via OpenAPI at /api/docs.",
    sections: [
      {
        title: "Endpoint families",
        body: "Covers /auth/*, /organizations/*, /projects/*, /agents/*, /orchestrators/*, /workflows/*, /executions/* (including SSE /stream), /memory/*, /tools/*, /models/*, /evaluations/*, /analytics/*, /api-keys/*, /sdk/executions/*, and /health /ready /metrics.",
      },
    ],
  },
  {
    slug: "sdk/python-sdk",
    category: "Reference",
    title: "Python SDK Reference",
    lead: "Complete guide to Engine, Agent, Orchestrator, Workflow, ControlPlaneClient, and VerificationEngine.",
    sections: [
      {
        title: "Remote submission with ControlPlaneClient",
        body: "Use project-scoped API keys (aco_live_...) with ControlPlaneClient to submit executions and stream status from external Python applications.",
        codeTitle: "sdk_client.py",
        code: `async with ControlPlaneClient(base_url="http://localhost:8000", api_key="aco_live_...") as client:
    run = await client.submit_execution(orchestrator_id="...", input="Generate release checklist")
    print(run["id"], run["status"])`,
      },
    ],
  },
  {
    slug: "sdk/cli",
    category: "Reference",
    title: "CLI Reference",
    lead: "Manage scaffolds, validation, local DAG runs, benchmarks, and remote executions.",
    sections: [
      {
        title: "Available commands",
        body: "Run any command below after installing packages/aco-core.",
        codeTitle: "bash",
        code: "aco init my-app\naco doctor\naco config validate\naco agents list\naco orchestrators list\naco workflows run workflow.json\naco executions list\naco executions inspect <id>\naco benchmark --repetitions 3\naco export",
      },
    ],
  },
  {
    slug: "deployment/production",
    category: "Operations",
    title: "Production Deployment",
    lead: "Docker Compose, Nginx TLS ingress, Kubernetes manifests, backups, and monitoring.",
    sections: [
      {
        title: "Production hardening checklist",
        body: "Set APP_ENV=production, replace SECRET_KEY and ENCRYPTION_KEY (or mount KMS), configure SMTP, terminate TLS at Nginx or ingress, restrict PostgreSQL/Redis ports internally, and schedule pg_dump / PITR backups.",
      },
    ],
  },
  {
    slug: "operations/troubleshooting",
    category: "Operations",
    title: "Troubleshooting",
    lead: "Diagnose worker leases, CSRF checks, provider connectivity, and database migrations.",
    sections: [
      {
        title: "Common diagnostics",
        body: "Run `aco doctor` to check Python, config validity, API /health, and Ollama reachability. Check GET /api/v1/workers for worker heartbeats and GET /api/v1/dead-letter-jobs for exhausted runs.",
      },
    ],
  },
  {
    slug: "examples/overview",
    category: "Examples",
    title: "Runnable Examples",
    lead: "Verified Python scripts in docs/examples/ covering DAGs, tools, checkpoints, and benchmarks.",
    sections: [
      {
        title: "Run examples from repository root",
        body: "All scripts in docs/examples/ run cleanly with MockProvider and are verified in automated tests.",
        codeTitle: "bash",
        code: "PYTHONPATH=packages/aco-core/src python docs/examples/01_multi_orchestrator.py\nPYTHONPATH=packages/aco-core/src python docs/examples/02_dag_tools_and_recovery.py",
      },
    ],
  },
];

export function findDocBySlug(slug: string): DocPageEntry {
  const clean = slug.replace(/^\/+|\/+$/g, "");
  return (
    DOC_PAGES.find((d) => d.slug === clean) ||
    DOC_PAGES.find((d) => d.slug.endsWith(`/${clean}`)) ||
    DOC_PAGES[0]
  );
}
