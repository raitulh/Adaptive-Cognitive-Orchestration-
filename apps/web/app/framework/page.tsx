"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Play } from "lucide-react";
import { CodeBlock, SiteFooter, SiteNav } from "@/components/SiteChrome";

export default function FrameworkPage() {
  const [strategy, setStrategy] = useState("adaptive");
  const [agentA, setAgentA] = useState("researcher");
  const [agentB, setAgentB] = useState("developer");
  const [taskInput, setTaskInput] = useState("Analyze architecture requirements; design module API; verify constraints");

  const simulation = useMemo(() => {
    const clauses = taskInput.split(/[;\n]| and | then /i).filter((s) => s.trim()).length;
    const complexity = Math.min(1, 0.1 + Math.min(0.45, taskInput.length / 1400) + Math.max(0, clauses - 1) * 0.08 + 0.06);
    const chosen =
      strategy !== "adaptive"
        ? strategy
        : complexity >= 0.45 || clauses > 1
          ? "parallel"
          : "sequential";
    const levels =
      chosen === "parallel"
        ? [[agentA, agentB]]
        : [[agentA], [agentB]];
    return { complexity: complexity.toFixed(2), chosen, clauses, levels };
  }, [strategy, agentA, agentB, taskInput]);

  const generatedPython = `from aco import Agent, Engine, Orchestrator

a1 = Agent(name="${agentA}", role="Primary specialist")
a2 = Agent(name="${agentB}", role="Execution specialist")

team = Orchestrator(
    name="playground-team",
    agents=[a1, a2],
    strategy="${strategy}",
)

async with Engine(name="local-demo", adaptive=${strategy === "adaptive" ? "True" : "False"}) as engine:
    result = await engine.run(${JSON.stringify(taskInput)}, orchestrator=team)
    print(result.strategy, result.status, result.output)`;

  return (
    <main>
      <SiteNav />
      <section className="section">
        <div className="container">
          <div className="eyebrow">ACO Python Framework</div>
          <h1 className="serif" style={{ fontSize: "clamp(36px, 5vw, 56px)", fontWeight: 400, margin: "12px 0 14px" }}>
            Independent Runtime & SDK
          </h1>
          <p className="muted" style={{ maxWidth: 680, fontSize: 14.5, lineHeight: 1.75 }}>
            Install <code>aco-framework</code> directly into any Python 3.11+ service. Every public object—Engine, Agent,
            Orchestrator, Workflow, TaskNode, Tool, Memory, Provider, Execution, Evaluation, Checkpoint, Event, and
            Policy—is strictly typed with Pydantic v2.
          </p>

          <div id="playground" className="card" style={{ padding: 28, marginTop: 36, background: "linear-gradient(145deg, #FFFDF9, #F6EFE6)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
              <div>
                <div className="eyebrow">Interactive DAG & Strategy Playground</div>
                <h2 className="serif" style={{ fontSize: 28, fontWeight: 400, margin: "6px 0 0" }}>
                  Preview Cognitive Core planning & topological levels
                </h2>
              </div>
              <Link href="/sign-up" className="btn btn-primary btn-sm">
                <Play size={13} /> Run in Control Plane
              </Link>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, marginTop: 24 }}>
              <div style={{ display: "grid", gap: 14 }}>
                <div>
                  <label className="label" htmlFor="pg-task">Task prompt</label>
                  <textarea id="pg-task" className="input" rows={3} value={taskInput} onChange={(e) => setTaskInput(e.target.value)} />
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
                  <div>
                    <label className="label" htmlFor="pg-strat">Strategy</label>
                    <select id="pg-strat" className="input" value={strategy} onChange={(e) => setStrategy(e.target.value)}>
                      <option value="adaptive">adaptive</option>
                      <option value="sequential">sequential</option>
                      <option value="parallel">parallel</option>
                      <option value="supervisor">supervisor</option>
                      <option value="collaborative">collaborative</option>
                    </select>
                  </div>
                  <div>
                    <label className="label" htmlFor="pg-a1">Agent 1</label>
                    <input id="pg-a1" className="input" value={agentA} onChange={(e) => setAgentA(e.target.value)} />
                  </div>
                  <div>
                    <label className="label" htmlFor="pg-a2">Agent 2</label>
                    <input id="pg-a2" className="input" value={agentB} onChange={(e) => setAgentB(e.target.value)} />
                  </div>
                </div>

                <div className="card" style={{ padding: 16, borderRadius: 14 }}>
                  <div style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 13, fontWeight: 700 }}>
                    <CheckCircle2 size={16} color="var(--success)" />
                    Cognitive Core Analysis
                  </div>
                  <div className="muted" style={{ fontSize: 12.5, marginTop: 10, display: "grid", gap: 6 }}>
                    <div>Estimated complexity: <strong>{simulation.complexity}</strong> ({simulation.clauses} clauses)</div>
                    <div>Selected execution pattern: <strong>{simulation.chosen}</strong></div>
                    <div>
                      Topological DAG levels:{" "}
                      <code>{simulation.levels.map((lvl, idx) => `L${idx + 1}[${lvl.join(", ")}]`).join(" → ")}</code>
                    </div>
                  </div>
                </div>
              </div>

              <CodeBlock title="generated_aco_run.py" code={generatedPython} />
            </div>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
