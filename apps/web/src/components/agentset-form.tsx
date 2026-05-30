"use client";

import { type AgentEntry, agentSetFileToYaml } from "@/lib/yaml";
import { AgentPicker, refPathForAgent } from "@/components/agent-picker";

type Props = {
  name: string;
  description: string;
  agents: AgentEntry[];
  nameLocked?: boolean;
  onChange: (next: { name: string; description: string; agents: AgentEntry[] }) => void;
};

export function AgentSetForm({ name, description, agents, nameLocked, onChange }: Props) {
  const selectedNames = agents
    .map((e) => (e.kind === "ref" ? refToName(e.ref) : e.spec.name))
    .filter((n): n is string => !!n);

  function update(patch: Partial<{ name: string; description: string; agents: AgentEntry[] }>) {
    onChange({ name, description, agents, ...patch });
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label mb-1 block">Name (slug)</label>
          <input
            className="input font-mono"
            disabled={nameLocked}
            value={name}
            onChange={(e) => update({ name: e.target.value })}
            placeholder="research-team"
          />
        </div>
        <div>
          <label className="label mb-1 block">Description</label>
          <input
            className="input"
            value={description}
            onChange={(e) => update({ description: e.target.value })}
            placeholder="Two-agent set for outline + draft pipelines"
          />
        </div>
      </div>

      <div>
        <label className="label mb-1 block">Agents</label>
        {agents.length === 0 ? (
          <div className="rounded border border-dashed border-border bg-bg p-3 text-xs text-muted">
            No agents in this set yet — pick one below.
          </div>
        ) : (
          <ul className="space-y-2">
            {agents.map((e, i) => (
              <li
                key={i}
                className="flex items-center gap-2 rounded border border-border bg-bg p-2 text-xs"
              >
                <span className={`badge text-[10px] ${e.kind === "ref" ? "" : "badge-running"}`}>
                  {e.kind}
                </span>
                <code className="flex-1 font-mono">
                  {e.kind === "ref" ? e.ref : e.spec.name}
                </code>
                <button
                  className="text-muted hover:text-err"
                  onClick={() =>
                    update({ agents: agents.filter((_, idx) => idx !== i) })
                  }
                >
                  remove
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-3">
          <AgentPicker
            selectedNames={selectedNames}
            onAdd={(refPath, a) =>
              update({
                agents: [...agents, { kind: "ref", ref: refPath } as AgentEntry],
              })
            }
          />
          <p className="mt-1 text-xs text-muted">
            Adding picks an existing agent and stores it as a <code className="font-mono">$ref</code>.
            Switch to the YAML tab to define agents inline.
          </p>
        </div>
      </div>
    </div>
  );
}

function refToName(ref: string): string | null {
  const m = ref.match(/([^/]+)\.agent\.yaml$/);
  return m ? m[1] : null;
}

export function previewAgentSetYaml(input: {
  name: string;
  description: string;
  agents: AgentEntry[];
}): string {
  return agentSetFileToYaml(input.name, input.description.trim() || null, input.agents);
}
