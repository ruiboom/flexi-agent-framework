// REST client. Same-origin via Next.js rewrite at /api/flexi/* -> http://127.0.0.1:8000/api/*

export type WorkflowSummary = {
  name: string;
  description: string | null;
  path: string;
  entry: string;
  inputs: { name: string; type: "string"; required: boolean; default: unknown; description?: string | null }[];
};

export type AgentSpec = {
  name: string;
  description: string | null;
  systemPrompt: string;
  model: { provider: "ollama"; name: string; options: Record<string, unknown> };
  tools: string[];
  maxIterations: number;
  onError?: "stop" | "continue";
};

export type StaticEdge = { from: string; to: string };
export type ConditionalSpec = { when: string; then: string; else: string };
export type ConditionalEdge = { from: string; conditional: ConditionalSpec };
export type WorkflowEdge = StaticEdge | ConditionalEdge;

export type ShellSecuritySpec = {
  additionalAllowlist: string[];
  timeoutSeconds: number;
};

export type SecuritySpec = {
  shell: ShellSecuritySpec | null;
};

export type WorkflowFile = {
  apiVersion: "flexi/v1";
  kind: "Workflow";
  metadata: { name: string; description: string | null };
  spec: {
    agents: AgentSpec[];
    agentSet: { agents: AgentSpec[] } | null;
    entry: string;
    edges: WorkflowEdge[];
    inputs: WorkflowSummary["inputs"];
    limits: { maxSteps: number; maxWallClockSeconds: number };
    humanInTheLoop: { allowMessageInjection: boolean };
    security: SecuritySpec | null;
  };
};

export type WorkflowDetail = WorkflowSummary & {
  yaml: string;
  parsed: WorkflowFile;
  raw: Record<string, unknown> | null;
  agents_meta: { kind: "ref" | "inline"; ref?: string; name?: string }[];
  issues: string[];
};

// ---- Agents (reusable agent files) ----

export type AgentFile = {
  apiVersion: "flexi/v1";
  kind: "Agent";
  metadata: { name: string; description: string | null };
  spec: AgentSpec;
};

export type AgentSummary = {
  name: string;
  description: string | null;
  model: string;
  tool_count: number;
  path: string;
};

export type AgentDetail = AgentSummary & {
  yaml: string;
  parsed: AgentFile;
};

// ---- AgentSets ----

export type AgentSetFile = {
  apiVersion: "flexi/v1";
  kind: "AgentSet";
  metadata: { name: string; description: string | null };
  spec: { agents: AgentSpec[] };
};

export type AgentSetSummary = {
  name: string;
  description: string | null;
  agent_count: number;
  path: string;
};

export type AgentSetDetail = AgentSetSummary & {
  yaml: string;
  parsed: AgentSetFile;
  raw: Record<string, unknown> | null;
};

// ---- Tools (registry + MCP, for tool picker) ----

export type ToolInfo = {
  name: string;
  kind: "builtin" | "mcp";
  description: string | null;
  server: string | null;
};

export type ReferencesOut = {
  workflows: string[];
  agentsets?: string[];
};

export type RunSummary = {
  run_id: string;
  workflow_name: string;
  status: "pending" | "warming" | "running" | "awaiting_human" | "completed" | "error" | "cancelled";
  created_at: string;
  updated_at: string;
  error: string | null;
  inputs: Record<string, unknown>;
};

export type RunDetail = RunSummary & {
  workflow_yaml: string;
  events: FlexiEvent[];
};

export type FlexiEventKind =
  | "run.started"
  | "run.paused"
  | "run.resumed"
  | "run.completed"
  | "run.error"
  | "run.cancelled"
  | "run.warming_models"
  | "agent.entered"
  | "agent.exited"
  | "agent.thinking"
  | "agent.message"
  | "agent.error"
  | "tool.call.started"
  | "tool.call.completed"
  | "tool.call.error"
  | "state.updated"
  | "human.message.injected";

export type CheckpointSummary = {
  checkpoint_id: string;
  parent_checkpoint_id: string | null;
  created_at: string | null;
  next_nodes: string[];
  metadata: Record<string, unknown>;
};

export type MCPTransport = "stdio" | "sse" | "streamable_http";

export type MCPServer = {
  name: string;
  transport: MCPTransport;
  command: string | null;
  args: string[];
  url: string | null;
  env: Record<string, string>;
  enabled: boolean;
  description: string | null;
  status: "unloaded" | "ready" | "error" | "disabled";
  error: string | null;
  tool_count: number;
  tools: { name: string; namespaced: string; description: string }[];
  created_at: string;
  updated_at: string;
};

export type MCPServerInput = {
  name: string;
  transport: MCPTransport;
  command?: string | null;
  args?: string[];
  url?: string | null;
  env?: Record<string, string>;
  enabled?: boolean;
  description?: string | null;
};

export type FlexiEvent = {
  event_id: string;
  run_id: string;
  seq: number;
  kind: FlexiEventKind;
  payload: Record<string, unknown>;
  created_at: string;
};

const BASE = "/api/flexi";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  listWorkflows: () => req<WorkflowSummary[]>("/workflows"),
  getWorkflow: (name: string) => req<WorkflowDetail>(`/workflows/${encodeURIComponent(name)}`),
  putWorkflow: (name: string, yaml: string) =>
    req<WorkflowDetail>(`/workflows/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify({ yaml }),
    }),
  startRun: (workflow: string, inputs: Record<string, unknown>) =>
    req<RunSummary>("/runs", { method: "POST", body: JSON.stringify({ workflow, inputs }) }),
  listRuns: () => req<RunSummary[]>("/runs"),
  getRun: (runId: string) => req<RunDetail>(`/runs/${encodeURIComponent(runId)}`),
  stopRun: (runId: string) =>
    req<{ status: string }>(`/runs/${encodeURIComponent(runId)}/stop`, { method: "POST" }),
  pauseRun: (runId: string) =>
    req<{ status: string }>(`/runs/${encodeURIComponent(runId)}/pause`, { method: "POST" }),
  resumeRun: (runId: string) =>
    req<RunSummary>(`/runs/${encodeURIComponent(runId)}/resume`, { method: "POST" }),
  injectMessage: (runId: string, content: string) =>
    req<{ status: string }>(`/runs/${encodeURIComponent(runId)}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),
  listCheckpoints: (runId: string) =>
    req<CheckpointSummary[]>(`/runs/${encodeURIComponent(runId)}/checkpoints`),
  listMcpServers: () => req<MCPServer[]>("/mcp/servers"),
  createMcpServer: (body: MCPServerInput) =>
    req<MCPServer>("/mcp/servers", { method: "POST", body: JSON.stringify(body) }),
  updateMcpServer: (name: string, body: MCPServerInput) =>
    req<MCPServer>(`/mcp/servers/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  deleteMcpServer: (name: string) =>
    req<void>(`/mcp/servers/${encodeURIComponent(name)}`, { method: "DELETE" }),
  refreshMcpServer: (name: string) =>
    req<MCPServer>(`/mcp/servers/${encodeURIComponent(name)}/refresh`, { method: "POST" }),
  forkRun: (runId: string, checkpointId: string) =>
    req<RunSummary>(`/runs/${encodeURIComponent(runId)}/fork`, {
      method: "POST",
      body: JSON.stringify({ checkpoint_id: checkpointId }),
    }),
  // Agents
  listAgents: () => req<AgentSummary[]>("/agents"),
  getAgent: (name: string) => req<AgentDetail>(`/agents/${encodeURIComponent(name)}`),
  createAgent: (yaml: string) =>
    req<AgentDetail>("/agents", { method: "POST", body: JSON.stringify({ yaml }) }),
  updateAgent: (name: string, yaml: string) =>
    req<AgentDetail>(`/agents/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify({ yaml }),
    }),
  deleteAgent: (name: string) =>
    req<void>(`/agents/${encodeURIComponent(name)}`, { method: "DELETE" }),
  agentReferences: (name: string) =>
    req<ReferencesOut>(`/agents/${encodeURIComponent(name)}/references`),
  // AgentSets
  listAgentSets: () => req<AgentSetSummary[]>("/agentsets"),
  getAgentSet: (name: string) => req<AgentSetDetail>(`/agentsets/${encodeURIComponent(name)}`),
  createAgentSet: (yaml: string) =>
    req<AgentSetDetail>("/agentsets", { method: "POST", body: JSON.stringify({ yaml }) }),
  updateAgentSet: (name: string, yaml: string) =>
    req<AgentSetDetail>(`/agentsets/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify({ yaml }),
    }),
  deleteAgentSet: (name: string) =>
    req<void>(`/agentsets/${encodeURIComponent(name)}`, { method: "DELETE" }),
  agentSetReferences: (name: string) =>
    req<ReferencesOut>(`/agentsets/${encodeURIComponent(name)}/references`),
  // Workflows + tools
  deleteWorkflow: (name: string) =>
    req<void>(`/workflows/${encodeURIComponent(name)}`, { method: "DELETE" }),
  createWorkflow: (yaml: string) =>
    req<WorkflowDetail>("/workflows", { method: "POST", body: JSON.stringify({ yaml }) }),
  validateWorkflow: (yaml: string) =>
    req<{ ok: boolean; issues: string[] }>("/workflows/validate", {
      method: "POST",
      body: JSON.stringify({ yaml }),
    }),
  listTools: () => req<ToolInfo[]>("/tools"),
};
