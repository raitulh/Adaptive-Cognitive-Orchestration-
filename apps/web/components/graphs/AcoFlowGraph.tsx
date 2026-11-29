"use client";

import "@xyflow/react/dist/style.css";

import { useCallback, useEffect, useMemo, useState } from "react";
import dagre from "@dagrejs/dagre";
import {
  Background,
  BackgroundVariant,
  type Connection,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  MiniMap,
  type Node,
  type NodeProps,
  type OnEdgesChange,
  type OnNodesChange,
  Position,
  ReactFlow,
  ReactFlowProvider,
} from "@xyflow/react";
import { LayoutGrid } from "lucide-react";

export type AcoNodeStatus =
  | "idle"
  | "pending"
  | "ready"
  | "running"
  | "waiting"
  | "waiting_approval"
  | "completed"
  | "failed"
  | "skipped";

export type AcoGraphNodeInput = {
  id: string;
  label: string;
  kind: string;
  subtitle?: string;
  status?: AcoNodeStatus;
  badge?: string;
  position?: { x: number; y: number };
  selected?: boolean;
};

export type AcoGraphEdgeInput = {
  id: string;
  source: string;
  target: string;
  label?: string;
  operator?: string;
  animated?: boolean;
};

type CustomNodeData = {
  label: string;
  kind: string;
  subtitle?: string;
  status?: AcoNodeStatus;
  badge?: string;
  direction: "TB" | "LR";
  selectedNode?: boolean;
};

const STATUS_STYLE: Record<string, { border: string; bg: string; pillBg: string; pillInk: string }> = {
  running: { border: "#D97706", bg: "#FFFBEB", pillBg: "#FEF3C7", pillInk: "#92400E" },
  completed: { border: "#4D7C5B", bg: "#F4FBF6", pillBg: "#DCFCE7", pillInk: "#166534" },
  failed: { border: "#A44A45", bg: "#FEF2F2", pillBg: "#FEE2E2", pillInk: "#991B1B" },
  waiting: { border: "#B45309", bg: "#FFF7ED", pillBg: "#FFEDD5", pillInk: "#9A3412" },
  waiting_approval: { border: "#B45309", bg: "#FFF7ED", pillBg: "#FFEDD5", pillInk: "#9A3412" },
  skipped: { border: "#9E9286", bg: "#F5F2EE", pillBg: "#E7E1DA", pillInk: "#5C5248" },
  pending: { border: "#CBBBA9", bg: "#FFFDF9", pillBg: "#F6F0E6", pillInk: "#74675D" },
  ready: { border: "#A56A45", bg: "#FFFDF9", pillBg: "#F4E5D8", pillInk: "#8A4F2B" },
  idle: { border: "#E7DCCF", bg: "#FFFDF9", pillBg: "#F6F0E6", pillInk: "#A56A45" },
};

function AcoCardNode({ data }: NodeProps<Node<CustomNodeData>>) {
  const palette = STATUS_STYLE[data.status || "idle"] || STATUS_STYLE.idle;
  const isLR = data.direction === "LR";

  return (
    <div
      style={{
        width: 210,
        padding: "10px 12px",
        borderRadius: 12,
        background: palette.bg,
        border: data.selectedNode ? "2px solid #A56A45" : `1.5px solid ${palette.border}`,
        boxShadow: data.selectedNode ? "0 10px 24px #a56a4528" : "0 6px 16px #2b1e1410",
        fontSize: 12,
      }}
    >
      <Handle
        type="target"
        position={isLR ? Position.Left : Position.Top}
        style={{ background: "#A56A45", width: 8, height: 8, border: "1.5px solid #FFFDF9" }}
      />
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
        <span
          style={{
            fontSize: 10,
            fontWeight: 700,
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            color: palette.pillInk,
            background: palette.pillBg,
            padding: "2px 7px",
            borderRadius: 999,
          }}
        >
          {data.kind.replace(/_/g, " ")}
        </span>
        {data.badge && (
          <span className="muted" style={{ fontSize: 10, fontWeight: 600 }}>
            {data.badge}
          </span>
        )}
      </div>
      <div style={{ fontWeight: 700, fontSize: 13, marginTop: 6, color: "#1E1915", wordBreak: "break-word" }}>
        {data.label}
      </div>
      {data.subtitle && (
        <div className="muted" style={{ fontSize: 11, marginTop: 3, lineHeight: 1.35, wordBreak: "break-word" }}>
          {data.subtitle}
        </div>
      )}
      <Handle
        type="source"
        position={isLR ? Position.Right : Position.Bottom}
        style={{ background: "#A56A45", width: 8, height: 8, border: "1.5px solid #FFFDF9" }}
      />
    </div>
  );
}

const NODE_TYPES = { acoCard: AcoCardNode };

export function computeDagrePositions(
  nodes: AcoGraphNodeInput[],
  edges: AcoGraphEdgeInput[],
  direction: "TB" | "LR" = "LR",
): Record<string, { x: number; y: number }> {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: direction, nodesep: 42, ranksep: 68, marginx: 24, marginy: 24 });

  for (const n of nodes) {
    g.setNode(n.id, { width: 210, height: 86 });
  }
  for (const e of edges) {
    if (e.source && e.target && e.source !== e.target) {
      g.setEdge(e.source, e.target);
    }
  }
  dagre.layout(g);

  const out: Record<string, { x: number; y: number }> = {};
  for (const n of nodes) {
    const pt = g.node(n.id);
    if (pt) {
      out[n.id] = { x: Math.round(pt.x - 105), y: Math.round(pt.y - 43) };
    }
  }
  return out;
}

type AcoFlowGraphProps = {
  nodes: AcoGraphNodeInput[];
  edges: AcoGraphEdgeInput[];
  editable?: boolean;
  direction?: "TB" | "LR";
  height?: number;
  emptyMessage?: string;
  onNodeClick?: (nodeId: string) => void;
  onNodesPositionChange?: (positions: Record<string, { x: number; y: number }>) => void;
  onConnectNodes?: (source: string, target: string) => void;
  onEdgeClick?: (edgeId: string, source: string, target: string) => void;
};

function AcoFlowGraphInner({
  nodes: rawNodes,
  edges: rawEdges,
  editable = false,
  direction = "LR",
  height = 380,
  emptyMessage = "No graph nodes available yet.",
  onNodeClick,
  onNodesPositionChange,
  onConnectNodes,
  onEdgeClick,
}: AcoFlowGraphProps) {
  const [dir, setDir] = useState<"TB" | "LR">(direction);

  const autoPositions = useMemo(
    () => computeDagrePositions(rawNodes, rawEdges, dir),
    [rawNodes, rawEdges, dir],
  );

  const buildFlowNodes = useCallback(
    (items: AcoGraphNodeInput[], positionsMap: Record<string, { x: number; y: number }>): Node<CustomNodeData>[] =>
      items.map((n) => ({
        id: n.id,
        type: "acoCard",
        position: n.position ?? positionsMap[n.id] ?? { x: 40, y: 40 },
        data: {
          label: n.label,
          kind: n.kind,
          subtitle: n.subtitle,
          status: n.status || "idle",
          badge: n.badge,
          direction: dir,
          selectedNode: Boolean(n.selected),
        },
      })),
    [dir],
  );

  const buildFlowEdges = useCallback(
    (items: AcoGraphEdgeInput[]): Edge[] =>
      items.map((e) => {
        const isFailure = e.operator === "on_failure";
        const color = isFailure ? "#A44A45" : "#A56A45";
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.label || (e.operator && e.operator !== "always" ? e.operator : undefined),
          animated: Boolean(e.animated),
          markerEnd: { type: MarkerType.ArrowClosed, color },
          style: {
            stroke: color,
            strokeWidth: 2,
            strokeDasharray: isFailure ? "5 3" : undefined,
          },
          labelStyle: { fontSize: 10, fill: "#74675D", fontWeight: 600 },
        };
      }),
    [],
  );

  const [rfNodes, setRfNodes] = useState<Node<CustomNodeData>[]>(() => buildFlowNodes(rawNodes, autoPositions));
  const [rfEdges, setRfEdges] = useState<Edge[]>(() => buildFlowEdges(rawEdges));

  useEffect(() => {
    setRfNodes(buildFlowNodes(rawNodes, autoPositions));
  }, [rawNodes, autoPositions, buildFlowNodes]);

  useEffect(() => {
    setRfEdges(buildFlowEdges(rawEdges));
  }, [rawEdges, buildFlowEdges]);

  const onNodesChange: OnNodesChange<Node<CustomNodeData>> = useCallback(
    (changes) => {
      setRfNodes((prev) => changes.applyTo(prev));
    },
    [],
  );

  const onEdgesChange: OnEdgesChange<Edge> = useCallback(
    (changes) => {
      setRfEdges((prev) => changes.applyTo(prev));
    },
    [],
  );

  const handleNodeDragStop = useCallback(
    (_: unknown, dragged: Node<CustomNodeData>) => {
      if (!editable || !onNodesPositionChange) return;
      const updated: Record<string, { x: number; y: number }> = {};
      for (const n of rfNodes) {
        updated[n.id] =
          n.id === dragged.id
            ? { x: Math.round(dragged.position.x), y: Math.round(dragged.position.y) }
            : { x: Math.round(n.position.x), y: Math.round(n.position.y) };
      }
      onNodesPositionChange(updated);
    },
    [editable, onNodesPositionChange, rfNodes],
  );

  const handleConnect = useCallback(
    (conn: Connection) => {
      if (editable && onConnectNodes && conn.source && conn.target && conn.source !== conn.target) {
        onConnectNodes(conn.source, conn.target);
      }
    },
    [editable, onConnectNodes],
  );

  const runAutoLayout = useCallback(() => {
    const nextDir = dir === "LR" ? "TB" : "LR";
    setDir(nextDir);
    const laidOut = computeDagrePositions(rawNodes, rawEdges, nextDir);
    setRfNodes(buildFlowNodes(rawNodes.map((n) => ({ ...n, position: laidOut[n.id] })), laidOut));
    if (editable && onNodesPositionChange) {
      onNodesPositionChange(laidOut);
    }
  }, [dir, rawNodes, rawEdges, buildFlowNodes, editable, onNodesPositionChange]);

  if (rawNodes.length === 0) {
    return (
      <div
        style={{
          height,
          border: "1px dashed #cbbba9",
          borderRadius: 14,
          background: "#faf4eb",
          display: "grid",
          placeItems: "center",
          padding: 24,
          textAlign: "center",
        }}
      >
        <p className="muted" style={{ fontSize: 13, margin: 0 }}>{emptyMessage}</p>
      </div>
    );
  }

  return (
    <div
      style={{
        position: "relative",
        height,
        border: "1px solid var(--line)",
        borderRadius: 14,
        background: "#faf4eb",
        overflow: "hidden",
      }}
    >
      <div style={{ position: "absolute", top: 10, right: 10, zIndex: 10, display: "flex", gap: 6 }}>
        <button type="button" className="btn btn-secondary btn-sm" onClick={runAutoLayout}>
          <LayoutGrid size={12} /> Auto Layout ({dir})
        </button>
      </div>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        nodeTypes={NODE_TYPES}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeDragStop={handleNodeDragStop}
        onNodeClick={(_, node) => onNodeClick?.(node.id)}
        onEdgeClick={(_, edge) => onEdgeClick?.(edge.id, edge.source, edge.target)}
        onConnect={handleConnect}
        nodesDraggable={editable}
        nodesConnectable={editable}
        elementsSelectable
        fitView
        fitViewOptions={{ padding: 0.2 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="#d9cbbd" />
        <Controls showInteractive={false} />
        <MiniMap
          pannable
          zoomable
          nodeColor={() => "#E7DCCF"}
          maskColor="#fbf8f299"
          style={{ width: 110, height: 70, borderRadius: 10 }}
        />
      </ReactFlow>
    </div>
  );
}

export function AcoFlowGraph(props: AcoFlowGraphProps) {
  return (
    <ReactFlowProvider>
      <AcoFlowGraphInner {...props} />
    </ReactFlowProvider>
  );
}
