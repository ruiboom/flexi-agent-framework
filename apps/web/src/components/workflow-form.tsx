"use client";

import { useState } from "react";
import { AgentForm } from "@/components/agent-form";
import { AgentPicker, refPathForAgent } from "@/components/agent-picker";
import type { AgentSpec } from "@/lib/api";
import {
  type AgentEntry,
  type WorkflowEdgeForm,
  type WorkflowInputForm,
  workflowFileToYaml,
} from "@/lib/yaml";

const EMPTY_AGENT: AgentSpec = {
  name: "",
  description: null,
  systemPrompt: "",
  model: { provider: "ollama", name: "llama3:latest", options: { temperature: 0.6 } },
  tools: [],
  maxIterations: 8,
};

export type WorkflowFormState = {
  name: string;
  description: string;
  agentSetRef: string | null;
  agents: AgentEntry[];
  /** Agent names contributed by an external agentSet (resolved server-side).
   * The form treats them as valid edge targets but they are NOT editable here —
   * use the AgentSet editor to add/remove members. */
  externalAgentNames: string[];
  entry: string;
  edges: WorkflowEdgeForm[];
  inputs: WorkflowInputForm[];
};

type Props = {
  state: WorkflowFormState;
  nameLocked?: boolean;
  onChange: (next: WorkflowFormState) => void;
};

export function WorkflowForm({ state, nameLocked, onChange }: Props) {
  const [editingInline, setEditingInline] = useState<number | null>(null);
  const [showInlineForm, setShowInlineForm] = useState(false);

  function patch(p: Partial<WorkflowFormState>) {
    onChange({ ...state, ...p });
  }

  const knownAgentNames = state.agents
    .map((e) => (e.kind === "ref" ? refToName(e.ref) : e.spec.name))
    .filter((n): n is string => !!n);
  const validTargets = [...new Set([...knownAgentNames, ...state.externalAgentNames])];
  const validTargetsWithEnd = [...validTargets, "__end__"];

  function addRef(refPath: string) {
    patch({ agents: [...state.agents, { kind: "ref", ref: refPath }] });
  }

  function addInline(spec: AgentSpec) {
    patch({ agents: [...state.agents, { kind: "inline", spec }] });
  }

  function updateInlineAt(idx: number, spec: AgentSpec) {
    const next = state.agents.slice();
    next[idx] = { kind: "inline", spec };
    patch({ agents: next });
  }

  function removeAgentAt(idx: number) {
    patch({ agents: state.agents.filter((_, i) => i !== idx) });
  }

  return (
    <div className="space-y-6">
      <section className="card p-4 space-y-3">
        <h2 className="text-sm font-semibold">Metadata</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="label mb-1 block">Name (slug)</label>
            <input
              className="input font-mono"
              disabled={nameLocked}
              value={state.name}
              onChange={(e) => patch({ name: e.target.value })}
              placeholder="planner-writer"
            />
          </div>
          <div>
            <label className="label mb-1 block">Description</label>
            <input
              className="input"
              value={state.description}
              onChange={(e) => patch({ description: e.target.value })}
              placeholder="Two-agent linear pipeline (planner → writer)"
            />
          </div>
        </div>
      </section>

      <section className="card p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Agents</h2>
          <span className="text-xs text-muted">
            link → references a reusable agent file · inline → embedded definition
          </span>
        </div>

        {state.agents.length === 0 ? (
          <div className="rounded border border-dashed border-border bg-bg p-3 text-xs text-muted">
            No agents yet. Pick one from the library, or add an inline agent.
          </div>
        ) : (
          <ul className="space-y-2">
            {state.agents.map((e, i) => (
              <li
                key={i}
                className="flex items-center gap-2 rounded border border-border bg-bg p-2 text-sm"
              >
                <span className={`badge text-[10px] ${e.kind === "ref" ? "" : "badge-running"}`}>
                  {e.kind}
                </span>
                <code className="flex-1 font-mono text-xs">
                  {e.kind === "ref" ? e.ref : e.spec.name}
                </code>
                {e.kind === "inline" ? (
                  <button
                    className="text-xs text-muted hover:text-text"
                    onClick={() => setEditingInline(editingInline === i ? null : i)}
                  >
                    {editingInline === i ? "close" : "edit"}
                  </button>
                ) : null}
                <button
                  className="text-xs text-muted hover:text-err"
                  onClick={() => removeAgentAt(i)}
                >
                  remove
                </button>
              </li>
            ))}
          </ul>
        )}

        {editingInline !== null && state.agents[editingInline]?.kind === "inline" ? (
          <div className="rounded border border-border bg-bg p-3">
            <AgentForm
              initial={(state.agents[editingInline] as { spec: AgentSpec }).spec}
              onChange={(s) => updateInlineAt(editingInline, s)}
            />
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-start">
          <AgentPicker selectedNames={knownAgentNames} onAdd={(refPath) => addRef(refPath)} />
          <button className="btn" onClick={() => setShowInlineForm((s) => !s)}>
            {showInlineForm ? "Cancel inline" : "+ Add inline"}
          </button>
        </div>

        {showInlineForm ? (
          <InlineAgentDraft
            onCancel={() => setShowInlineForm(false)}
            onAdd={(spec) => {
              addInline(spec);
              setShowInlineForm(false);
            }}
          />
        ) : null}

        <div>
          <label className="label mb-1 block">External agent set (optional, by $ref path)</label>
          <input
            className="input font-mono text-xs"
            value={state.agentSetRef ?? ""}
            onChange={(e) =>
              patch({ agentSetRef: e.target.value.trim() || null })
            }
            placeholder="../agentsets/writer-team.agentset.yaml"
          />
          {state.externalAgentNames.length > 0 ? (
            <div className="mt-2 flex flex-wrap items-center gap-1 text-xs text-muted">
              <span>resolved from agent set:</span>
              {state.externalAgentNames.map((n) => (
                <span key={n} className="badge font-mono text-[11px]">{n}</span>
              ))}
              <span className="text-[10px]">
                (read-only here — edit in the AgentSet)
              </span>
            </div>
          ) : null}
        </div>
      </section>

      <section className="card p-4 space-y-3">
        <h2 className="text-sm font-semibold">Topology</h2>
        <div>
          <label className="label mb-1 block">Entry</label>
          <select
            className="input"
            value={state.entry}
            onChange={(e) => patch({ entry: e.target.value })}
          >
            <option value="">(pick an agent)</option>
            {validTargets.map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="label mb-1 block">Edges</label>
          {state.edges.length === 0 ? (
            <div className="rounded border border-dashed border-border bg-bg p-3 text-xs text-muted">
              No edges. The entry agent will run once and the workflow will end.
            </div>
          ) : (
            <ul className="space-y-2">
              {state.edges.map((edge, i) => (
                <EdgeRow
                  key={i}
                  edge={edge}
                  agents={validTargets}
                  targets={validTargetsWithEnd}
                  onChange={(next) =>
                    patch({
                      edges: state.edges.map((e, idx) => (idx === i ? next : e)),
                    })
                  }
                  onRemove={() =>
                    patch({ edges: state.edges.filter((_, idx) => idx !== i) })
                  }
                />
              ))}
            </ul>
          )}
          <div className="mt-2 flex gap-2">
            <button
              className="btn text-xs"
              onClick={() =>
                patch({
                  edges: [
                    ...state.edges,
                    { kind: "static", from: validTargets[0] ?? "", to: validTargets[1] ?? "__end__" },
                  ],
                })
              }
            >
              + static edge
            </button>
            <button
              className="btn text-xs"
              onClick={() =>
                patch({
                  edges: [
                    ...state.edges,
                    {
                      kind: "conditional",
                      from: validTargets[0] ?? "",
                      when: 'get("scratchpad.x.verdict") == "approved"',
                      thenT: "__end__",
                      elseT: validTargets[0] ?? "",
                    },
                  ],
                })
              }
            >
              + conditional edge
            </button>
          </div>
        </div>
      </section>

      <section className="card p-4 space-y-3">
        <h2 className="text-sm font-semibold">Inputs</h2>
        {state.inputs.length === 0 ? (
          <div className="rounded border border-dashed border-border bg-bg p-3 text-xs text-muted">
            No inputs declared.
          </div>
        ) : (
          <ul className="space-y-2">
            {state.inputs.map((inp, i) => (
              <li
                key={i}
                className="flex items-center gap-2 rounded border border-border bg-bg p-2 text-xs"
              >
                <input
                  className="input font-mono"
                  value={inp.name}
                  placeholder="name"
                  onChange={(e) =>
                    patch({
                      inputs: state.inputs.map((x, idx) =>
                        idx === i ? { ...x, name: e.target.value } : x,
                      ),
                    })
                  }
                />
                <input
                  className="input"
                  value={inp.description}
                  placeholder="description"
                  onChange={(e) =>
                    patch({
                      inputs: state.inputs.map((x, idx) =>
                        idx === i ? { ...x, description: e.target.value } : x,
                      ),
                    })
                  }
                />
                <label className="flex items-center gap-1 whitespace-nowrap">
                  <input
                    type="checkbox"
                    checked={inp.required}
                    onChange={(e) =>
                      patch({
                        inputs: state.inputs.map((x, idx) =>
                          idx === i ? { ...x, required: e.target.checked } : x,
                        ),
                      })
                    }
                  />
                  required
                </label>
                <button
                  className="text-muted hover:text-err"
                  onClick={() =>
                    patch({ inputs: state.inputs.filter((_, idx) => idx !== i) })
                  }
                >
                  remove
                </button>
              </li>
            ))}
          </ul>
        )}
        <button
          className="btn text-xs"
          onClick={() =>
            patch({
              inputs: [
                ...state.inputs,
                { name: "input", required: true, description: "" },
              ],
            })
          }
        >
          + input
        </button>
      </section>
    </div>
  );
}

function refToName(ref: string): string | null {
  const m = ref.match(/([^/]+)\.agent\.yaml$/);
  return m ? m[1] : null;
}

function EdgeRow({
  edge,
  agents,
  targets,
  onChange,
  onRemove,
}: {
  edge: WorkflowEdgeForm;
  agents: string[];
  targets: string[];
  onChange: (next: WorkflowEdgeForm) => void;
  onRemove: () => void;
}) {
  if (edge.kind === "static") {
    return (
      <li className="flex flex-wrap items-center gap-2 rounded border border-border bg-bg p-2 text-xs">
        <span className="badge text-[10px]">static</span>
        <select
          className="input"
          value={edge.from}
          onChange={(e) => onChange({ ...edge, from: e.target.value })}
        >
          {agents.map((n) => (
            <option key={n} value={n}>{n}</option>
          ))}
        </select>
        <span className="text-muted">→</span>
        <select
          className="input"
          value={edge.to}
          onChange={(e) => onChange({ ...edge, to: e.target.value })}
        >
          {targets.map((n) => (
            <option key={n} value={n}>{n}</option>
          ))}
        </select>
        <button className="ml-auto text-muted hover:text-err" onClick={onRemove}>remove</button>
      </li>
    );
  }
  return (
    <li className="space-y-2 rounded border border-border bg-bg p-2 text-xs">
      <div className="flex items-center gap-2">
        <span className="badge text-[10px] badge-running">conditional</span>
        <select
          className="input"
          value={edge.from}
          onChange={(e) => onChange({ ...edge, from: e.target.value })}
        >
          {agents.map((n) => (
            <option key={n} value={n}>{n}</option>
          ))}
        </select>
        <button className="ml-auto text-muted hover:text-err" onClick={onRemove}>remove</button>
      </div>
      <div>
        <label className="label mb-1 block">when (simpleeval expression)</label>
        <input
          className="input font-mono"
          value={edge.when}
          onChange={(e) => onChange({ ...edge, when: e.target.value })}
        />
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <div>
          <label className="label mb-1 block">then →</label>
          <select
            className="input"
            value={edge.thenT}
            onChange={(e) => onChange({ ...edge, thenT: e.target.value })}
          >
            {targets.map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label mb-1 block">else →</label>
          <select
            className="input"
            value={edge.elseT}
            onChange={(e) => onChange({ ...edge, elseT: e.target.value })}
          >
            {targets.map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
      </div>
    </li>
  );
}

function InlineAgentDraft({
  onCancel,
  onAdd,
}: {
  onCancel: () => void;
  onAdd: (spec: AgentSpec) => void;
}) {
  const [draft, setDraft] = useState<AgentSpec>(EMPTY_AGENT);
  return (
    <div className="rounded border border-border bg-bg p-3 space-y-3">
      <AgentForm initial={draft} onChange={(s) => setDraft(s)} />
      <div className="flex justify-end gap-2">
        <button className="btn" onClick={onCancel}>Cancel</button>
        <button
          className="btn btn-primary"
          disabled={!draft.name.trim()}
          onClick={() => onAdd(draft)}
        >
          Add agent
        </button>
      </div>
    </div>
  );
}

export function previewWorkflowYaml(state: WorkflowFormState): string {
  return workflowFileToYaml({
    name: state.name,
    description: state.description.trim() || null,
    agents: state.agents,
    agentSetRef: state.agentSetRef,
    entry: state.entry,
    edges: state.edges,
    inputs: state.inputs,
  });
}
