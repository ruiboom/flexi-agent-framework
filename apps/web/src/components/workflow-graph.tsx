"use client";

import { useMemo } from "react";
import {
  Background,
  BackgroundVariant,
  ReactFlow,
  type Edge as RFEdge,
  type Node as RFNode,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { WorkflowFile } from "@/lib/api";

const X_GAP = 200;
const Y_GAP = 80;

export function WorkflowGraph({
  workflow,
  currentAgent,
  height = 220,
}: {
  workflow: WorkflowFile;
  currentAgent: string | null;
  height?: number;
}) {
  const { nodes, edges } = useMemo(() => buildGraph(workflow, currentAgent), [workflow, currentAgent]);
  return (
    <div style={{ height }} className="rounded-md border border-border bg-bg">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        proOptions={{ hideAttribution: true }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        panOnScroll={false}
        panOnDrag={false}
      >
        <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#252a31" />
      </ReactFlow>
    </div>
  );
}

function buildGraph(workflow: WorkflowFile, currentAgent: string | null) {
  const inline = workflow.spec.agents ?? [];
  const fromSet = workflow.spec.agentSet?.agents ?? [];
  const allMap = new Map<string, (typeof inline)[number]>();
  for (const a of fromSet) allMap.set(a.name, a);
  for (const a of inline) allMap.set(a.name, a);
  const agents = [...allMap.values()];

  // Adjacency for BFS depth calc
  const adj: Record<string, string[]> = {};
  for (const e of workflow.spec.edges) {
    const from = "from" in e ? e.from : (e as { from: string }).from;
    const targets =
      "to" in e
        ? [e.to]
        : [e.conditional.then, e.conditional.else];
    adj[from] = (adj[from] ?? []).concat(targets);
  }

  const depth: Record<string, number> = {};
  const queue: [string, number][] = [[workflow.spec.entry, 0]];
  const visited = new Set<string>();
  while (queue.length) {
    const [n, d] = queue.shift()!;
    if (visited.has(n)) continue;
    visited.add(n);
    depth[n] = Math.max(depth[n] ?? 0, d);
    for (const t of adj[n] ?? []) {
      queue.push([t, d + 1]);
    }
  }
  for (const a of agents) {
    if (!(a.name in depth)) depth[a.name] = 0;
  }

  const hasEnd = workflow.spec.edges.some(
    (e) =>
      ("to" in e && e.to === "__end__") ||
      ("conditional" in e &&
        (e.conditional.then === "__end__" || e.conditional.else === "__end__")),
  );
  const isLeaf = (name: string): boolean => {
    return !workflow.spec.edges.some((e) => "from" in e && e.from === name);
  };
  const naturalEnd = agents.some((a) => isLeaf(a.name));
  const showEnd = hasEnd || naturalEnd;

  const maxDepth = Math.max(0, ...Object.values(depth));

  const byDepth: Record<number, string[]> = {};
  for (const a of agents) {
    const d = depth[a.name] ?? 0;
    byDepth[d] = (byDepth[d] ?? []).concat([a.name]);
  }
  if (showEnd) {
    byDepth[maxDepth + 1] = ["__end__"];
  }

  const nodes: RFNode[] = [];
  for (const [dStr, names] of Object.entries(byDepth)) {
    const d = parseInt(dStr, 10);
    names.forEach((n, i) => {
      const agent = agents.find((a) => a.name === n);
      const isCurrent = n === currentAgent;
      const isEnd = n === "__end__";
      const hasTools = agent && agent.tools.length > 0;
      const label = isEnd ? "END" : n + (hasTools ? " ⚙" : "");
      nodes.push({
        id: n,
        position: { x: d * X_GAP, y: i * Y_GAP },
        data: { label },
        type: isEnd ? "output" : d === 0 ? "input" : "default",
        sourcePosition: "right" as never,
        targetPosition: "left" as never,
        style: {
          padding: 6,
          borderRadius: 6,
          border: "1px solid #252a31",
          background: isCurrent ? "#7c5cff" : isEnd ? "#13171c" : "#13171c",
          color: isCurrent ? "white" : "#e6e9ef",
          fontSize: 12,
          fontFamily: "ui-monospace, monospace",
          width: 140,
          textAlign: "center",
        },
      });
    });
  }

  // Implicit "fall-through to END" for agents with no outgoing edges
  const edges: RFEdge[] = [];
  let edgeId = 0;
  for (const e of workflow.spec.edges) {
    if ("to" in e) {
      edges.push({
        id: `e${edgeId++}`,
        source: e.from,
        target: e.to,
        type: "smoothstep",
        style: { stroke: "#7c5cff" },
      });
    } else {
      edges.push({
        id: `e${edgeId++}`,
        source: e.from,
        target: e.conditional.then,
        label: "yes",
        type: "smoothstep",
        style: { stroke: "#3ddc97" },
        labelStyle: { fontSize: 10, fill: "#7a8290" },
      });
      edges.push({
        id: `e${edgeId++}`,
        source: e.from,
        target: e.conditional.else,
        label: "no",
        type: "smoothstep",
        style: { stroke: "#ff6b7a" },
        labelStyle: { fontSize: 10, fill: "#7a8290" },
      });
    }
  }
  if (showEnd) {
    for (const a of agents) {
      if (isLeaf(a.name)) {
        edges.push({
          id: `e${edgeId++}`,
          source: a.name,
          target: "__end__",
          type: "smoothstep",
          style: { stroke: "#7c5cff", strokeDasharray: "4 4" },
        });
      }
    }
  }
  return { nodes, edges };
}
