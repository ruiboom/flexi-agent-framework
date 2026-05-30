"use client";

import type { AgentSpec } from "./api";
import { type AgentEntry, type WorkflowEdgeForm, type WorkflowInputForm, loadYaml } from "./yaml";
import type { WorkflowFormState } from "@/components/workflow-form";

const EMPTY: WorkflowFormState = {
  name: "",
  description: "",
  agentSetRef: null,
  agents: [],
  externalAgentNames: [],
  entry: "",
  edges: [],
  inputs: [],
};

export function emptyWorkflow(): WorkflowFormState {
  return { ...EMPTY, agents: [], externalAgentNames: [], edges: [], inputs: [] };
}

/** Pull a WorkflowFormState out of a workflow YAML string. */
export function workflowFromYaml(yamlText: string): WorkflowFormState {
  const out = emptyWorkflow();
  let parsed: any;
  try {
    parsed = loadYaml<any>(yamlText);
  } catch {
    return out;
  }
  if (!parsed || typeof parsed !== "object") return out;
  out.name = parsed.metadata?.name ?? "";
  out.description = parsed.metadata?.description ?? "";
  const spec = parsed.spec ?? {};
  out.entry = spec.entry ?? "";
  // agents (preserve $ref or inline)
  const rawAgents: any[] = spec.agents ?? [];
  for (const a of rawAgents) {
    if (a && typeof a === "object" && "$ref" in a) {
      out.agents.push({ kind: "ref", ref: String(a.$ref) });
    } else if (a && typeof a === "object") {
      out.agents.push({ kind: "inline", spec: a as AgentSpec });
    }
  }
  // agentSet ref
  if (spec.agentSet && typeof spec.agentSet === "object" && "$ref" in spec.agentSet) {
    out.agentSetRef = String(spec.agentSet.$ref);
  }
  // edges
  const rawEdges: any[] = spec.edges ?? [];
  for (const e of rawEdges) {
    if (!e || typeof e !== "object") continue;
    if ("conditional" in e) {
      out.edges.push({
        kind: "conditional",
        from: String(e.from ?? ""),
        when: String(e.conditional?.when ?? ""),
        thenT: String(e.conditional?.then ?? ""),
        elseT: String(e.conditional?.else ?? ""),
      } satisfies WorkflowEdgeForm);
    } else {
      out.edges.push({
        kind: "static",
        from: String(e.from ?? ""),
        to: String(e.to ?? ""),
      } satisfies WorkflowEdgeForm);
    }
  }
  // inputs
  const rawInputs: any[] = spec.inputs ?? [];
  for (const i of rawInputs) {
    out.inputs.push({
      name: String(i?.name ?? ""),
      required: i?.required !== false,
      description: String(i?.description ?? ""),
    } satisfies WorkflowInputForm);
  }
  return out;
}
