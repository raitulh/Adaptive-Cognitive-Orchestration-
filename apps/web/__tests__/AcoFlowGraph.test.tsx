import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AcoFlowGraph, computeDagrePositions } from "@/components/graphs/AcoFlowGraph";

describe("AcoFlowGraph", () => {
  it("computes acyclic dagre positions for connected nodes", () => {
    const positions = computeDagrePositions(
      [
        { id: "n1", label: "Plan", kind: "agent" },
        { id: "n2", label: "Execute", kind: "tool" },
      ],
      [{ id: "e1", source: "n1", target: "n2" }],
      "LR",
    );
    expect(positions.n1).toBeDefined();
    expect(positions.n2).toBeDefined();
    expect(positions.n2.x).toBeGreaterThan(positions.n1.x);
  });

  it("renders nodes cleanly and shows empty placeholder when empty", () => {
    const { rerender } = render(<AcoFlowGraph nodes={[]} edges={[]} emptyMessage="No nodes here" />);
    expect(screen.getByText("No nodes here")).toBeInTheDocument();

    rerender(
      <AcoFlowGraph
        nodes={[
          { id: "a", label: "Researcher", kind: "agent", status: "running" },
          { id: "b", label: "Reviewer", kind: "human_approval", status: "waiting_approval" },
        ]}
        edges={[{ id: "a->b", source: "a", target: "b" }]}
      />,
    );
    expect(screen.getByText("Researcher")).toBeInTheDocument();
    expect(screen.getByText("Reviewer")).toBeInTheDocument();
  });
});
