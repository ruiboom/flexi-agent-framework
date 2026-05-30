"use client";

import yaml from "js-yaml";
import type { AgentSpec } from "./api";

/** Build the body of an Agent file from an AgentSpec form. */
export function agentFileFromSpec(spec: AgentSpec, description?: string | null): unknown {
  return {
    apiVersion: "flexi/v1",
    kind: "Agent",
    metadata: { name: spec.name, ...(description ? { description } : {}) },
    spec: cleanAgentSpec(spec),
  };
}

export function agentFileToYaml(spec: AgentSpec, description?: string | null): string {
  return yaml.dump(agentFileFromSpec(spec, description), { lineWidth: 100, noRefs: true });
}

export function agentSetFileToYaml(
  name: string,
  description: string | null,
  agents: AgentEntry[],
): string {
  return yaml.dump(
    {
      apiVersion: "flexi/v1",
      kind: "AgentSet",
      metadata: { name, ...(description ? { description } : {}) },
      spec: {
        agents: agents.map(agentEntryToYaml),
      },
    },
    { lineWidth: 100, noRefs: true },
  );
}

export type AgentEntry =
  | { kind: "ref"; ref: string }
  | { kind: "inline"; spec: AgentSpec };

function agentEntryToYaml(e: AgentEntry): unknown {
  if (e.kind === "ref") return { $ref: e.ref };
  return cleanAgentSpec(e.spec);
}

export function cleanAgentSpec(s: AgentSpec): Record<string, unknown> {
  const out: Record<string, unknown> = {
    name: s.name,
    model: { provider: s.model.provider, name: s.model.name },
    systemPrompt: s.systemPrompt,
  };
  if (s.description) out.description = s.description;
  if (s.model.options && Object.keys(s.model.options).length > 0) {
    (out.model as { options?: unknown }).options = s.model.options;
  }
  if (s.tools && s.tools.length > 0) out.tools = s.tools;
  if (s.maxIterations !== 8) out.maxIterations = s.maxIterations;
  if (s.onError && s.onError !== "stop") out.onError = s.onError;
  return out;
}

export function workflowFileToYaml(input: {
  name: string;
  description: string | null;
  agents: AgentEntry[];
  agentSetRef: string | null;
  entry: string;
  edges: WorkflowEdgeForm[];
  inputs: WorkflowInputForm[];
}): string {
  const spec: Record<string, unknown> = { entry: input.entry };
  if (input.agentSetRef) {
    spec.agentSet = { $ref: input.agentSetRef };
  }
  if (input.agents.length > 0) {
    spec.agents = input.agents.map(agentEntryToYaml);
  }
  if (input.edges.length > 0) {
    spec.edges = input.edges.map(edgeToYaml);
  }
  if (input.inputs.length > 0) {
    spec.inputs = input.inputs.map((i) => ({
      name: i.name,
      type: "string",
      required: i.required,
      ...(i.description ? { description: i.description } : {}),
    }));
  }
  return yaml.dump(
    {
      apiVersion: "flexi/v1",
      kind: "Workflow",
      metadata: {
        name: input.name,
        ...(input.description ? { description: input.description } : {}),
      },
      spec,
    },
    { lineWidth: 100, noRefs: true },
  );
}

export type WorkflowEdgeForm =
  | { kind: "static"; from: string; to: string }
  | { kind: "conditional"; from: string; when: string; thenT: string; elseT: string };

function edgeToYaml(e: WorkflowEdgeForm): unknown {
  if (e.kind === "static") return { from: e.from, to: e.to };
  return {
    from: e.from,
    conditional: { when: e.when, then: e.thenT, else: e.elseT },
  };
}

export type WorkflowInputForm = {
  name: string;
  required: boolean;
  description: string;
};

/** Best-effort: load a YAML string into a JS object. */
export function loadYaml<T = unknown>(text: string): T {
  return yaml.load(text) as T;
}
