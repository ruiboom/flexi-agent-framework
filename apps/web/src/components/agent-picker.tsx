"use client";

import { useEffect, useState } from "react";
import { api, type AgentSummary } from "@/lib/api";

type Props = {
  /** Agents already added (by name) — to avoid duplicates and to drive the layout. */
  selectedNames: string[];
  onAdd: (refPath: string, agent: AgentSummary) => void;
};

export function AgentPicker({ selectedNames, onAdd }: Props) {
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [picked, setPicked] = useState<string>("");

  useEffect(() => {
    api.listAgents().then(setAgents).catch(() => setAgents([]));
  }, []);

  const remaining = agents.filter((a) => !selectedNames.includes(a.name));

  return (
    <div className="flex items-center gap-2">
      <select
        className="input flex-1"
        value={picked}
        onChange={(e) => setPicked(e.target.value)}
      >
        <option value="">{remaining.length ? "Pick an agent…" : "(no more agents available)"}</option>
        {remaining.map((a) => (
          <option key={a.name} value={a.name}>
            {a.name} — {a.model}
          </option>
        ))}
      </select>
      <button
        className="btn"
        disabled={!picked}
        onClick={() => {
          const a = agents.find((x) => x.name === picked);
          if (!a) return;
          onAdd(refPathForAgent(a), a);
          setPicked("");
        }}
      >
        Add link
      </button>
    </div>
  );
}

/** Produce a relative `$ref` path from an agent's absolute file path.
 * The convention is "../agents/<name>.agent.yaml" (workflows live in /examples). */
export function refPathForAgent(a: AgentSummary): string {
  const m = a.path.match(/agents\/[^/]+\.agent\.yaml$/);
  if (m) return `../${m[0]}`;
  return a.path; // fall back to absolute (won't $ref-resolve unless the file is co-located)
}
