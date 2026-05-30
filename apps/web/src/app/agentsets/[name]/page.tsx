"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { api, type AgentSetDetail, type ReferencesOut } from "@/lib/api";
import { AgentSetForm, previewAgentSetYaml } from "@/components/agentset-form";
import { YamlEditor } from "@/components/yaml-tab";
import { type AgentEntry, loadYaml } from "@/lib/yaml";

export default function AgentSetEditorPage() {
  const params = useParams<{ name: string }>();
  const router = useRouter();
  const name = params.name;

  const [doc, setDoc] = useState<AgentSetDetail | null>(null);
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [agents, setAgents] = useState<AgentEntry[]>([]);
  const [desc, setDesc] = useState("");
  const [yamlText, setYamlText] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [refs, setRefs] = useState<ReferencesOut | null>(null);

  useEffect(() => {
    api
      .getAgentSet(name)
      .then((d) => {
        setDoc(d);
        setDesc(d.parsed.metadata.description ?? "");
        setYamlText(d.yaml);
        // Convert raw spec.agents to entries (preserving $ref)
        const raw = (d.raw ?? {}) as { spec?: { agents?: unknown[] } };
        const list = raw?.spec?.agents ?? [];
        const entries: AgentEntry[] = [];
        for (const item of list) {
          if (item && typeof item === "object" && "$ref" in (item as any)) {
            entries.push({ kind: "ref", ref: (item as { $ref: string }).$ref });
          } else if (item && typeof item === "object") {
            entries.push({ kind: "inline", spec: item as never });
          }
        }
        setAgents(entries);
      })
      .catch((e) => setLoadError(String(e)));
    api.agentSetReferences(name).then(setRefs).catch(() => {});
  }, [name]);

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
      const updated = await api.updateAgentSet(name, yamlToSubmit);
      setDoc(updated);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!confirm(`Delete agent set '${name}'? This will fail if any workflow references it.`))
      return;
    setError(null);
    try {
      await api.deleteAgentSet(name);
      router.push("/agentsets");
    } catch (e) {
      setError(String(e));
    }
  }

  if (loadError) {
    return (
      <section className="space-y-4">
        <div className="card border-err/40 p-3 text-sm text-err">{loadError}</div>
        <Link href="/agentsets" className="btn">Back</Link>
      </section>
    );
  }
  if (!doc) return <section className="text-sm text-muted">loading…</section>;

  return (
    <section className="space-y-4 max-w-3xl">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">{name}</h1>
          <p className="text-xs font-mono text-muted">{doc.path}</p>
        </div>
        <div className="flex gap-2">
          <button className="btn" onClick={remove}>Delete</button>
          <Link href="/agentsets" className="btn">Back</Link>
        </div>
      </header>

      {refs && refs.workflows.length > 0 ? (
        <div className="card p-3 text-xs">
          <div className="label mb-1">Referenced by workflows</div>
          <p>{refs.workflows.join(", ")}</p>
        </div>
      ) : null}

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
          nameLocked
          onChange={(next) => {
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
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </section>
  );
}
