"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { AgentSetForm, previewAgentSetYaml } from "@/components/agentset-form";
import { YamlEditor } from "@/components/yaml-tab";
import { type AgentEntry, loadYaml } from "@/lib/yaml";

export default function NewAgentSetPage() {
  const router = useRouter();
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [agents, setAgents] = useState<AgentEntry[]>([]);
  const [yamlText, setYamlText] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const formYaml = useMemo(
    () => previewAgentSetYaml({ name, description: desc, agents }),
    [name, desc, agents],
  );
  useEffect(() => {
    if (tab === "form") setYamlText(formYaml);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formYaml]);

  function switchToForm() {
    try {
      const parsed = loadYaml<{
        metadata?: { name: string; description?: string };
        spec?: { agents?: unknown[] };
      }>(yamlText);
      if (parsed?.metadata?.name) setName(parsed.metadata.name);
      setDesc(parsed?.metadata?.description ?? "");
      const list = parsed?.spec?.agents ?? [];
      const entries: AgentEntry[] = [];
      for (const item of list) {
        if (item && typeof item === "object" && "$ref" in (item as any)) {
          entries.push({ kind: "ref", ref: (item as { $ref: string }).$ref });
        } else if (item && typeof item === "object") {
          entries.push({ kind: "inline", spec: item as never });
        }
      }
      setAgents(entries);
      setError(null);
    } catch (e) {
      setError(`YAML parse error: ${e}`);
    }
    setTab("form");
  }

  async function save() {
    setError(null);
    setSaving(true);
    const yamlToSubmit = tab === "form" ? formYaml : yamlText;
    try {
      const created = await api.createAgentSet(yamlToSubmit);
      router.push(`/agentsets/${encodeURIComponent(created.name)}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="space-y-4 max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">New agent set</h1>
        <Link href="/agentsets" className="btn">Back</Link>
      </div>

      <div className="flex gap-2 border-b border-border">
        <button
          className={`px-3 py-1.5 text-sm ${tab === "form" ? "border-b-2 border-accent text-text" : "text-muted hover:text-text"}`}
          onClick={switchToForm}
        >
          Form
        </button>
        <button
          className={`px-3 py-1.5 text-sm ${tab === "yaml" ? "border-b-2 border-accent text-text" : "text-muted hover:text-text"}`}
          onClick={() => setTab("yaml")}
        >
          YAML
        </button>
      </div>

      {tab === "form" ? (
        <AgentSetForm
          name={name}
          description={desc}
          agents={agents}
          onChange={(next) => {
            setName(next.name);
            setDesc(next.description);
            setAgents(next.agents);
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
