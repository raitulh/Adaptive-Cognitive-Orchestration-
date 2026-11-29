"use client";

import Link from "next/link";
import { useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowRight,
  ChevronDown,
  Database,
  GitBranch,
  Layers3,
  LineChart,
  Network,
  RefreshCw,
  Server,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import { CodeBlock, SiteFooter, SiteNav } from "@/components/SiteChrome";

const layers = [
  {
    id: "cognitive",
    title: "Cognitive Core",
    tag: "Intent · Complexity · Planning",
    summary:
      "Normalizes incoming requests, classifies intent, estimates complexity from task shape and tool footprints, and generates a validated ExecutionPlan without executing untrusted model code.",
    contract: "aco.cognitive.CognitiveCore.plan(task, agents, policy)",
  },
  {
    id: "meta",
    title: "Meta-Orchestrator",
    tag: "Routing · Conflict Resolution",
    summary:
      "Coordinates top-level strategy selection, bridges Cognitive Core insights with contextual bandit scoring, and routes delegated sub-tasks across child orchestrators.",
    contract: "aco.meta_orchestrator.MetaOrchestrator.analyze_and_select(...)",
  },
  {
    id: "dynamic",
    title: "Dynamic Orchestrators",
    tag: "Hierarchy · Lifecycle · Budgets",
    summary:
      "Creates, suspends, resumes, and terminates bounded orchestrator topologies from validated specs while enforcing maximum hierarchy depth and cycle invariants.",
    contract: "aco.orchestrator_manager.OrchestratorManager",
  },
  {
    id: "agent",
    title: "Agent Runtime",
    tag: "Tools · Scopes · Mailboxes",
    summary:
      "Executes model turns with strict tool allowlists, JSON schema input/output validation, permission scopes, cooperative cancellation, and inter-agent mailbox messages.",
    contract: "aco.agents.Agent.run(task, providers, tools)",
  },
  {
    id: "memory",
    title: "Memory Engine",
    tag: "8 Memory Types · Tenant Isolated",
    summary:
      "Supports short-term, long-term, episodic, semantic, procedural, project, agent, and shared memories with TTL expiration, versioning, relationships, and hybrid lexical + vector search.",
    contract: "aco.memory.InMemoryStore / PostgreSQL + pgvector",
  },
  {
    id: "learning",
    title: "Adaptive Learning",
    tag: "Contextual Bandit · Policy Gates",
    summary:
      "Uses an interpretable contextual bandit to score strategies from measurable quality, latency, and token outcomes, with explicit operator approval before policy promotion.",
    contract: "aco.learning.ContextualStrategyBandit",
  },
  {
    id: "runtime",
    title: "Execution Runtime",
    tag: "Priority DAG · Checkpoints · Recovery",
    summary:
      "Executes validated DAGs concurrently via a priority scheduler with token-bucket rate limits, PostgreSQL row-lock worker leases, transactional outbox, and checkpoint resumption.",
    contract: "aco.scheduler.TaskScheduler + aco.recovery.RecoveryEngine",
  },
];

const features = [
  { icon: Network, title: "Adaptive Orchestration", text: "Choose sequential, parallel, supervisor, collaborative, or hierarchical execution dynamically from task features and observed rewards." },
  { icon: GitBranch, title: "Dynamic Multi-Orchestrator", text: "Compose parent and child orchestrator trees with cycle prevention, depth bounds, and lifecycle controls." },
  { icon: Workflow, title: "Cognitive DAG Execution", text: "Validate dependency graphs, evaluate safe conditional branches, expand subgraphs safely, and run independent levels concurrently." },
  { icon: Database, title: "Shared Agent Memory", text: "Persist episodic, semantic, procedural, and project facts with strict organization-level isolation and expiration policies." },
  { icon: LineChart, title: "Execution-History Learning", text: "Compare candidate strategies against baselines with reproducible evaluations and approval-gated policy rollouts." },
  { icon: RefreshCw, title: "Intelligent Recovery", text: "Classify transient vs permanent failures, retry eligible steps with backoff, restore checkpoints, and escalate approval gates." },
  { icon: Server, title: "Model Independence", text: "Run offline with MockProvider or Ollama, or connect OpenAI, Anthropic, Google Gemini, and OpenAI-compatible endpoints." },
  { icon: ShieldCheck, title: "Developer-First SDK", text: "Clean async Python API, FastAPI control plane, CLI toolchain, SSRF-hardened tools, and OpenTelemetry instrumentation." },
];

const steps = [
  { num: "01", title: "Define an objective", body: "Provide a task prompt or persisted workflow DAG with explicit constraints and policy limits." },
  { num: "02", title: "Create agents & orchestrators", body: "Bind roles, instructions, model providers, and scoped tools inside Python or the Control Plane." },
  { num: "03", title: "Execute through ACO Runtime", body: "Cognitive Core plans the run; TaskScheduler dispatches ready DAG nodes with bounded concurrency." },
  { num: "04", title: "Monitor & evaluate execution", body: "Track live SSE events, task timelines, checkpoints, token usage, and VerificationEngine scores." },
  { num: "05", title: "Improve future strategy selection", body: "Feed evaluated rewards back to the contextual bandit and promote winning policies after review." },
];

const integrations = [
  { name: "OpenAI", detail: "Chat Completions, tool calls, SSE streaming, embeddings" },
  { name: "Anthropic", detail: "Messages API, tool_use blocks, streaming" },
  { name: "Google Gemini", detail: "generateContent, function declarations, usage tracking" },
  { name: "Ollama (Local)", detail: "Zero-key local inference & embeddings via /api/chat" },
  { name: "OpenAI-Compatible", detail: "vLLM, LiteLLM, Together, Groq, Azure compatible gateways" },
  { name: "MCP Client Adapter", detail: "JSON-RPC 2.0 tool & resource bridge with scope checks" },
  { name: "A2A Adapter", detail: "AgentCard discovery and tasks/send delegation" },
  { name: "PostgreSQL + Redis", detail: "Authoritative state, RLS, pgvector, Streams & outbox" },
];

const faqs = [
  {
    q: "What is ACO?",
    a: "ACO (Adaptive Cognitive Orchestration) is an independent Python AI orchestration runtime and web control plane designed from first principles to build, execute, monitor, and evaluate multi-agent and multi-orchestrator systems.",
  },
  {
    q: "How is it different from other agent frameworks?",
    a: "ACO is not a wrapper around LangGraph, CrewAI, Agno, or AutoGen. It owns its own Cognitive Core, DAG engine, priority scheduler, transactional outbox queue, recovery checkpoints, and interpretable contextual-bandit policy selector.",
  },
  {
    q: "Can I use local models?",
    a: "Yes. ACO includes a native OllamaProvider for local HTTP inference and a credential-free MockProvider for deterministic local development and CI testing.",
  },
  {
    q: "Does it support multi-orchestrator execution?",
    a: "Yes. OrchestratorManager enforces bounded depth and cycle prevention for nested parent-child orchestrator topologies, while MetaOrchestrator and CoordinationEngine coordinate sequential, parallel, supervisor, collaborative, and hierarchical runs.",
  },
  {
    q: "Is it open source?",
    a: "Yes. ACO is licensed under the Apache-2.0 license. You can inspect the engine, install aco-framework locally, or self-host the entire Docker Compose stack.",
  },
  {
    q: "How do I install it?",
    a: "Install the core Python framework with `pip install -e packages/aco-core` (or `aco init` to scaffold a project), or launch the full Control Plane using `docker compose up --build`.",
  },
];

const sdkCode = `import asyncio
from aco import Engine, Agent, Orchestrator, Tool

engine = Engine(name="my-project", adaptive=True, memory=True)

researcher = Agent(
    name="researcher",
    role="Research specialist",
    provider="mock",
    model="mock-model",
)

developer = Agent(
    name="developer",
    role="Software engineer",
    provider="mock",
    model="mock-model",
)

orchestrator = Orchestrator(
    name="development-team",
    agents=[researcher, developer],
    strategy="adaptive",
)

async def main():
    async with engine:
        result = await engine.run(
            "Research and build a software project",
            orchestrator=orchestrator,
        )
        print(result.status, result.execution_id)
        print(result.output)

asyncio.run(main())`;

export function LandingPageClient() {
  const [activeLayer, setActiveLayer] = useState(layers[0]);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  return (
    <main>
      <SiteNav />

      <section className="hero">
        <div className="container hero-grid">
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }}>
            <div className="pill">
              <span style={{ width: 6, height: 6, borderRadius: 8, background: "var(--success)" }} />
              One Intelligence · Multiple Orchestrators · Adaptive Execution
            </div>
            <h1>
              Orchestrate Intelligence.
              <br />
              <span className="gradient-text">Adapt Without Limits.</span>
            </h1>
            <p className="hero-copy">
              Build, coordinate, and evolve intelligent multi-agent systems with an independent adaptive orchestration
              framework. Own your DAG execution, scheduling, memory, recovery, and strategy evaluation.
            </p>
            <div style={{ display: "flex", gap: 11, flexWrap: "wrap", marginTop: 26 }}>
              <Link className="btn btn-primary" href="/sign-up">
                Get Started <ArrowRight size={15} />
              </Link>
              <Link className="btn btn-secondary" href="/docs">
                Explore Documentation
              </Link>
            </div>
            <div style={{ display: "flex", gap: 20, flexWrap: "wrap", marginTop: 28, fontSize: 12, color: "var(--muted)" }}>
              <span>✓ Independent Python Engine</span>
              <span>✓ PostgreSQL + Redis Control Plane</span>
              <span>✓ Apache-2.0 Open Architecture</span>
            </div>
          </motion.div>

          <motion.div
            className="hero-art"
            aria-label="Abstract multi-orchestrator system visualization"
            initial={{ opacity: 0, scale: 0.98 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.5 }}
          >
            <div className="orb" />
            <div className="orbit one" />
            <div className="orbit two" />
            <div className="node n1">
              COGNITIVE CORE
              <small>Intent · Complexity · Policy</small>
            </div>
            <div className="node n4">
              META-ORCHESTRATOR
              <small>Bandit Selection · Routing</small>
            </div>
            <div className="node n2">
              SUB-ORCHESTRATORS
              <small>Supervisor · Parallel · DAG</small>
            </div>
            <div className="node n3">
              AGENT RUNTIME
              <small>Scoped Tools · Checkpoints</small>
            </div>
          </motion.div>
        </div>
      </section>

      <section className="section" id="architecture">
        <div className="container">
          <div className="eyebrow">Interactive architecture explorer</div>
          <h2 className="serif" style={{ fontSize: "clamp(32px, 4vw, 48px)", fontWeight: 400, margin: "12px 0 12px" }}>
            Seven layers of independent orchestration.
          </h2>
          <p className="muted" style={{ maxWidth: 660, lineHeight: 1.75, fontSize: 14 }}>
            Select any subsystem below to inspect its exact runtime responsibility and Python module boundary.
          </p>

          <div style={{ display: "grid", gridTemplateColumns: "minmax(260px, 0.9fr) 1.1fr", gap: 20, marginTop: 30, alignItems: "start" }}>
            <div style={{ display: "grid", gap: 8 }}>
              {layers.map((layer) => {
                const selected = layer.id === activeLayer.id;
                return (
                  <button
                    key={layer.id}
                    type="button"
                    onClick={() => setActiveLayer(layer)}
                    className="card"
                    style={{
                      padding: "14px 18px",
                      textAlign: "left",
                      borderRadius: 14,
                      background: selected ? "var(--ink)" : "var(--surface)",
                      color: selected ? "#fffaf3" : "var(--ink)",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>{layer.title}</div>
                      <div style={{ fontSize: 11, opacity: 0.72, marginTop: 2 }}>{layer.tag}</div>
                    </div>
                    <Layers3 size={16} />
                  </button>
                );
              })}
            </div>

            <div className="card" style={{ padding: 28, background: "linear-gradient(145deg, #FFFDF9, #F6ECE1)" }}>
              <div className="pill">{activeLayer.tag}</div>
              <h3 className="serif" style={{ fontSize: 32, fontWeight: 400, margin: "16px 0 10px" }}>
                {activeLayer.title}
              </h3>
              <p className="muted" style={{ fontSize: 14, lineHeight: 1.8 }}>
                {activeLayer.summary}
              </p>
              <div style={{ marginTop: 22, padding: 14, borderRadius: 12, background: "#211d19", color: "#f9eee1", fontSize: 12, fontFamily: "var(--font-google-sans)" }}>
                {activeLayer.contract}
              </div>
              <div style={{ marginTop: 20, display: "flex", gap: 10, flexWrap: "wrap" }}>
                <Link href="/architecture" className="btn btn-secondary btn-sm">
                  Full Architecture Diagram
                </Link>
                <Link href="/docs/architecture/overview" className="btn btn-primary btn-sm">
                  Read Technical Spec <ArrowRight size={13} />
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="section" id="features" style={{ background: "var(--beige)" }}>
        <div className="container">
          <div className="eyebrow">Core capabilities</div>
          <h2 className="serif" style={{ fontSize: "clamp(32px, 4vw, 46px)", fontWeight: 400, margin: "12px 0 28px" }}>
            Engineered for deterministic control and measurable adaptation.
          </h2>
          <div className="feature-grid">
            {features.map(({ icon: Icon, title, text }) => (
              <article className="card feature-card" key={title}>
                <div className="feature-icon">
                  <Icon size={18} />
                </div>
                <h3>{title}</h3>
                <p>{text}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <div className="eyebrow">How it works</div>
          <h2 className="serif" style={{ fontSize: "clamp(30px, 4vw, 44px)", fontWeight: 400, margin: "12px 0 28px" }}>
            Five stages from objective to evaluated execution.
          </h2>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 14 }}>
            {steps.map((s) => (
              <div key={s.num} className="card" style={{ padding: 20 }}>
                <div style={{ fontFamily: "var(--font-google-sans)", fontWeight: 700, fontSize: 26, color: "var(--accent)" }}>{s.num}</div>
                <h3 style={{ fontSize: 15, fontWeight: 700, margin: "10px 0 6px" }}>{s.title}</h3>
                <p className="muted" style={{ fontSize: 12.5, lineHeight: 1.65, margin: 0 }}>
                  {s.body}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" style={{ background: "var(--beige)" }}>
        <div className="container" style={{ display: "grid", gridTemplateColumns: "0.9fr 1.1fr", gap: 40, alignItems: "center" }}>
          <div>
            <div className="eyebrow">Python-first developer SDK</div>
            <h2 className="serif" style={{ fontSize: 42, fontWeight: 400, lineHeight: 1.06, margin: "14px 0" }}>
              Clean primitives. Zero hidden wrappers.
            </h2>
            <p className="muted" style={{ fontSize: 14, lineHeight: 1.8 }}>
              Run locally with <code>MockProvider</code> or <code>OllamaProvider</code>, then connect your application
              directly to the ACO Control Plane for durable worker execution, live SSE monitoring, and tenant-isolated
              memory.
            </p>
            <div style={{ display: "flex", gap: 10, marginTop: 18, flexWrap: "wrap" }}>
              <Link href="/framework" className="btn btn-primary">
                Explore SDK & Playground <ArrowRight size={14} />
              </Link>
              <Link href="/docs/getting-started/quickstart" className="btn btn-secondary">
                Quickstart Guide
              </Link>
            </div>
          </div>
          <CodeBlock title="quickstart.py" code={sdkCode} />
        </div>
      </section>

      <section className="section">
        <div className="container">
          <div className="eyebrow">Implemented integrations</div>
          <h2 className="serif" style={{ fontSize: "clamp(30px, 4vw, 44px)", fontWeight: 400, margin: "12px 0 26px" }}>
            Providers, protocols, and durable infrastructure.
          </h2>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12 }}>
            {integrations.map((item) => (
              <div key={item.name} className="card" style={{ padding: 18 }}>
                <strong style={{ fontSize: 14 }}>{item.name}</strong>
                <p className="muted" style={{ fontSize: 12, lineHeight: 1.6, margin: "6px 0 0" }}>
                  {item.detail}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section style={{ padding: "64px 0", background: "var(--dream-gradient)" }}>
        <div className="container" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 24, flexWrap: "wrap" }}>
          <div>
            <div className="eyebrow">Developer documentation</div>
            <h2 className="serif" style={{ fontSize: 38, fontWeight: 400, margin: "8px 0 6px" }}>
              Everything you need to build with ACO.
            </h2>
            <p style={{ margin: 0, fontSize: 14, color: "#4e3c31" }}>
              Architecture references, Python SDK, CLI guides, API specifications, and deployment runbooks.
            </p>
          </div>
          <div style={{ display: "flex", gap: 10 }}>
            <Link href="/docs" className="btn btn-primary">
              Browse Documentation <ArrowRight size={14} />
            </Link>
            <Link href="/sign-up" className="btn btn-secondary">
              Launch Control Plane
            </Link>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container" style={{ maxWidth: 840 }}>
          <div className="eyebrow">Frequently asked questions</div>
          <h2 className="serif" style={{ fontSize: 38, fontWeight: 400, margin: "10px 0 26px" }}>
            Clarity on architecture and execution.
          </h2>
          <div style={{ display: "grid", gap: 10 }}>
            {faqs.map((item, idx) => {
              const open = openFaq === idx;
              return (
                <div key={item.q} className="card" style={{ borderRadius: 15, overflow: "hidden" }}>
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenFaq(open ? null : idx)}
                    style={{
                      width: "100%",
                      padding: "17px 20px",
                      background: "transparent",
                      border: 0,
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      textAlign: "left",
                      fontWeight: 700,
                      fontSize: 14,
                    }}
                  >
                    <span>{item.q}</span>
                    <ChevronDown size={16} style={{ transform: open ? "rotate(180deg)" : "none", transition: "transform 0.16s" }} />
                  </button>
                  {open && (
                    <div className="muted" style={{ padding: "0 20px 18px", fontSize: 13, lineHeight: 1.75 }}>
                      {item.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      <SiteFooter />
    </main>
  );
}
