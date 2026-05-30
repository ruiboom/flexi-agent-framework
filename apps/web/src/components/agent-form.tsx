"use client";

import { useEffect, useState } from "react";
import { api, type AgentSpec, type ToolInfo } from "@/lib/api";

const EMPTY: AgentSpec = {
  name: "",
  description: null,
  systemPrompt: "",
  model: { provider: "ollama", name: "llama3:latest", options: {} },
  tools: [],
  maxIterations: 8,
};

type Props = {
  initial?: AgentSpec;
  /** When true, the name field is locked (editing an existing agent). */
  nameLocked?: boolean;
  /** Optional description (for AgentFile.metadata.description) */
  description?: string | null;
  onChange: (spec: AgentSpec, description: string | null) => void;
};

export function AgentForm({ initial, nameLocked, description, onChange }: Props) {
  const [spec, setSpec] = useState<AgentSpec>(initial ?? EMPTY);
  const [desc, setDesc] = useState<string>(description ?? "");
  const [tempStr, setTempStr] = useState<string>(
    String(initial?.model?.options?.["temperature"] ?? "0.6"),
  );
  const [tools, setTools] = useState<ToolInfo[] | null>(null);

  useEffect(() => {
    api.listTools().then(setTools).catch(() => setTools([]));
  }, []);

  // Push changes upward whenever spec or desc updates.
  useEffect(() => {
    onChange(spec, desc.trim() || null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [spec, desc]);

  function set<K extends keyof AgentSpec>(k: K, v: AgentSpec[K]) {
    setSpec((s) => ({ ...s, [k]: v }));
  }

  function setModelName(v: string) {
    setSpec((s) => ({ ...s, model: { ...s.model, name: v } }));
  }

  function applyTemperature(v: string) {
    setTempStr(v);
    const n = Number(v);
    setSpec((s) => {
      const opts = { ...(s.model.options || {}) };
      if (Number.isFinite(n)) opts.temperature = n;
      else delete opts.temperature;
      return { ...s, model: { ...s.model, options: opts } };
    });
  }

  function toggleTool(name: string) {
    setSpec((s) => {
      const has = s.tools.includes(name);
      return { ...s, tools: has ? s.tools.filter((t) => t !== name) : [...s.tools, name] };
    });
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label mb-1 block">Name (slug)</label>
          <input
            className="input font-mono"
            value={spec.name}
            disabled={nameLocked}
            onChange={(e) => set("name", e.target.value)}
            placeholder="planner"
          />
        </div>
        <div>
          <label className="label mb-1 block">Model</label>
          <input
            className="input font-mono"
            value={spec.model.name}
            onChange={(e) => setModelName(e.target.value)}
            placeholder="llama3:latest"
          />
        </div>
        <div>
          <label className="label mb-1 block">Description</label>
          <input
            className="input"
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="Short note about what this agent does"
          />
        </div>
        <div>
          <label className="label mb-1 block">Temperature</label>
          <input
            className="input font-mono"
            value={tempStr}
            onChange={(e) => applyTemperature(e.target.value)}
            placeholder="0.6"
          />
        </div>
      </div>

      <div>
        <label className="label mb-1 block">System prompt</label>
        <textarea
          className="input min-h-[140px] font-mono"
          value={spec.systemPrompt}
          onChange={(e) => set("systemPrompt", e.target.value)}
          placeholder="You are a helpful assistant…"
        />
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label mb-1 block">On error</label>
          <select
            className="input"
            value={spec.onError ?? "stop"}
            onChange={(e) => set("onError", e.target.value as "stop" | "continue")}
          >
            <option value="stop">stop (terminate the run)</option>
            <option value="continue">
              continue (insert a placeholder message and keep running)
            </option>
          </select>
        </div>
        <div>
          <label className="label mb-1 block">Max iterations (tool loops)</label>
          <input
            className="input font-mono"
            type="number"
            min={1}
            max={50}
            value={spec.maxIterations}
            onChange={(e) => set("maxIterations", Number(e.target.value) || 8)}
          />
        </div>
      </div>

      <div>
        <label className="label mb-1 block">Tools</label>
        {tools === null ? (
          <div className="text-xs text-muted">loading tools…</div>
        ) : tools.length === 0 ? (
          <div className="text-xs text-muted">no tools registered</div>
        ) : (
          <div className="grid gap-1.5 sm:grid-cols-2">
            {tools.map((t) => (
              <label
                key={t.name}
                className="flex items-start gap-2 rounded border border-border bg-bg p-2 text-xs"
              >
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={spec.tools.includes(t.name)}
                  onChange={() => toggleTool(t.name)}
                />
                <div className="flex-1">
                  <div className="flex items-center gap-2">
                    <code className="font-mono">{t.name}</code>
                    <span className={`badge text-[10px] ${t.kind === "mcp" ? "badge-running" : ""}`}>
                      {t.kind}
                    </span>
                  </div>
                  {t.description ? <p className="mt-1 text-muted">{t.description}</p> : null}
                </div>
              </label>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
