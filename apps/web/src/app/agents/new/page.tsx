"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api, type AgentSpec } from "@/lib/api";
import { AgentForm } from "@/components/agent-form";
import { YamlEditor } from "@/components/yaml-tab";
import { agentFileToYaml, loadYaml } from "@/lib/yaml";

const EMPTY: AgentSpec = {
  name: "",
  description: null,
  systemPrompt: "",
  model: { provider: "ollama", name: "llama3:latest", options: { temperature: 0.6 } },
  tools: [],
  maxIterations: 8,
};

export default function NewAgentPage() {
  const router = useRouter();
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [spec, setSpec] = useState<AgentSpec>(EMPTY);
  const [desc, setDesc] = useState<string | null>(null);
  const [yamlText, setYamlText] = useState<string>(() => agentFileToYaml(EMPTY, null));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Form -> YAML sync
  const formYaml = useMemo(() => agentFileToYaml(spec, desc), [spec, desc]);
  useEffect(() => {
    if (tab === "form") setYamlText(formYaml);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formYaml]);

  // YAML -> form sync (parse on tab switch)
  function switchToForm() {
    try {
      const parsed = loadYaml<{ metadata?: { name: string; description?: string }; spec?: AgentSpec }>(yamlText);
      if (parsed?.spec) {
        setSpec({
          ...EMPTY,
          ...parsed.spec,
          model: { ...EMPTY.model, ...(parsed.spec.model ?? {}) },
        });
        setDesc(parsed.metadata?.description ?? null);
        setError(null);
      }
    } catch (e) {
      setError(`YAML parse error (form not updated): ${e}`);
    }
    setTab("form");
  }

  async function save() {
    setError(null);
    setSaving(true);
    const yamlToSubmit = tab === "form" ? formYaml : yamlText;
    try {
      const created = await api.createAgent(yamlToSubmit);
      router.push(`/agents/${encodeURIComponent(created.name)}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="space-y-4 max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">New agent</h1>
        <Link href="/agents" className="btn">Back</Link>
      </div>

      <Tabs tab={tab} onForm={switchToForm} onYaml={() => setTab("yaml")} />

      {tab === "form" ? (
        <AgentForm
          initial={spec}
          description={desc}
          onChange={(s, d) => {
            setSpec(s);
            setDesc(d);
          }}
        />
      ) : (
        <YamlEditor yaml={yamlText} onChange={setYamlText} />
      )}

      {error ? <div className="card border-err/40 p-3 text-sm text-err">{error}</div> : null}

      <div className="flex justify-end">
        <button className="btn btn-primary" disabled={saving} onClick={save}>
          {saving ? "Saving…" : "Create"}
        </button>
      </div>
    </section>
  );
}

function Tabs({
  tab,
  onForm,
  onYaml,
}: {
  tab: "form" | "yaml";
  onForm: () => void;
  onYaml: () => void;
}) {
  return (
    <div className="flex gap-2 border-b border-border">
      <button
        className={`px-3 py-1.5 text-sm ${tab === "form" ? "border-b-2 border-accent text-text" : "text-muted hover:text-text"}`}
        onClick={onForm}
      >
        Form
      </button>
      <button
        className={`px-3 py-1.5 text-sm ${tab === "yaml" ? "border-b-2 border-accent text-text" : "text-muted hover:text-text"}`}
        onClick={onYaml}
      >
        YAML
      </button>
    </div>
  );
}
