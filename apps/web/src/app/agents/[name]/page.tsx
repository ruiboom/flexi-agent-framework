"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { api, type AgentDetail, type AgentSpec, type ReferencesOut } from "@/lib/api";
import { AgentForm } from "@/components/agent-form";
import { YamlEditor } from "@/components/yaml-tab";
import { agentFileToYaml, loadYaml } from "@/lib/yaml";

export default function AgentEditorPage() {
  const params = useParams<{ name: string }>();
  const router = useRouter();
  const name = params.name;

  const [agent, setAgent] = useState<AgentDetail | null>(null);
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [spec, setSpec] = useState<AgentSpec | null>(null);
  const [desc, setDesc] = useState<string | null>(null);
  const [yamlText, setYamlText] = useState<string>("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [refs, setRefs] = useState<ReferencesOut | null>(null);

  useEffect(() => {
    api
      .getAgent(name)
      .then((a) => {
        setAgent(a);
        setSpec(a.parsed.spec);
        setDesc(a.parsed.metadata.description ?? null);
        setYamlText(a.yaml);
      })
      .catch((e) => setLoadError(String(e)));
    api.agentReferences(name).then(setRefs).catch(() => {});
  }, [name]);

  const formYaml = useMemo(() => (spec ? agentFileToYaml(spec, desc) : ""), [spec, desc]);
  useEffect(() => {
    if (tab === "form" && spec) setYamlText(formYaml);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formYaml]);

  function switchToForm() {
    try {
      const parsed = loadYaml<{ metadata?: { name: string; description?: string }; spec?: AgentSpec }>(yamlText);
      if (parsed?.spec) {
        setSpec({
          ...(spec ?? ({} as AgentSpec)),
          ...parsed.spec,
          model: { ...(spec?.model ?? { provider: "ollama", name: "" }), ...(parsed.spec.model ?? {}) },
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
      const updated = await api.updateAgent(name, yamlToSubmit);
      setAgent(updated);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!confirm(`Delete agent '${name}'? This will fail if any workflow uses it.`)) return;
    setError(null);
    try {
      await api.deleteAgent(name);
      router.push("/agents");
    } catch (e) {
      setError(String(e));
    }
  }

  if (loadError) {
    return (
      <section className="space-y-4">
        <div className="card border-err/40 p-3 text-sm text-err">{loadError}</div>
        <Link href="/agents" className="btn">Back</Link>
      </section>
    );
  }
  if (!agent || !spec) {
    return <section className="text-sm text-muted">loading…</section>;
  }

  return (
    <section className="space-y-4 max-w-3xl">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">{name}</h1>
          <p className="text-xs font-mono text-muted">{agent.path}</p>
        </div>
        <div className="flex gap-2">
          <button className="btn" onClick={remove}>Delete</button>
          <Link href="/agents" className="btn">Back</Link>
        </div>
      </header>

      {refs && (refs.workflows.length > 0 || (refs.agentsets ?? []).length > 0) ? (
        <div className="card p-3 text-xs">
          <div className="label mb-1">References</div>
          {refs.workflows.length > 0 ? (
            <p>workflows: {refs.workflows.join(", ")}</p>
          ) : null}
          {(refs.agentsets ?? []).length > 0 ? (
            <p>agent sets: {(refs.agentsets ?? []).join(", ")}</p>
          ) : null}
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
        <AgentForm
          initial={spec}
          nameLocked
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
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </section>
  );
}
