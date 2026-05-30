"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { api, type WorkflowDetail } from "@/lib/api";
import { WorkflowForm, previewWorkflowYaml, type WorkflowFormState } from "@/components/workflow-form";
import { YamlEditor } from "@/components/yaml-tab";
import { emptyWorkflow, workflowFromYaml } from "@/lib/workflow-form";

export default function WorkflowEditorPage() {
  const params = useParams<{ name: string }>();
  const router = useRouter();
  const name = params.name;

  const [doc, setDoc] = useState<WorkflowDetail | null>(null);
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [state, setState] = useState<WorkflowFormState>(emptyWorkflow());
  const [yamlText, setYamlText] = useState<string>("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [issues, setIssues] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api
      .getWorkflow(name)
      .then((d) => {
        setDoc(d);
        setYamlText(d.yaml);
        // Seed externalAgentNames from the backend-resolved agentSet so edge
        // dropdowns and the "Entry" picker include agentSet members. The form
        // YAML only carries a $ref; the resolved names live in d.parsed.
        const externals = d.parsed.spec.agentSet?.agents.map((a) => a.name) ?? [];
        setState({ ...workflowFromYaml(d.yaml), externalAgentNames: externals });
        setIssues(d.issues);
      })
      .catch((e) => setLoadError(String(e)));
  }, [name]);

  // If the user edits the agentSetRef path in the form, refetch to learn the
  // new member list. Skipped if the ref equals the doc's current ref (avoids
  // refetch on every render and on the initial load handled above).
  useEffect(() => {
    if (!doc) return;
    const currentRef = doc.parsed.spec.agentSet ? extractAgentSetRef(doc.yaml) : null;
    const formRef = state.agentSetRef;
    if (formRef === currentRef) return;
    if (!formRef) {
      setState((s) => ({ ...s, externalAgentNames: [] }));
      return;
    }
    const setName = agentSetNameFromRef(formRef);
    if (!setName) return;
    let cancelled = false;
    api
      .getAgentSet(setName)
      .then((as) => {
        if (cancelled) return;
        setState((s) => ({
          ...s,
          externalAgentNames: as.parsed.spec.agents.map((a) => a.name),
        }));
      })
      .catch(() => {
        if (!cancelled) setState((s) => ({ ...s, externalAgentNames: [] }));
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.agentSetRef]);

  const formYaml = useMemo(() => previewWorkflowYaml(state), [state]);
  useEffect(() => {
    if (tab === "form") setYamlText(formYaml);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formYaml]);

  function switchToForm() {
    try {
      setState(workflowFromYaml(yamlText));
      setError(null);
    } catch (e) {
      setError(`YAML parse error (form not updated): ${e}`);
    }
    setTab("form");
  }

  async function validate() {
    setError(null);
    setIssues([]);
    const yamlToCheck = tab === "form" ? formYaml : yamlText;
    try {
      const r = await api.validateWorkflow(yamlToCheck);
      setIssues(r.issues);
    } catch (e) {
      setError(String(e));
    }
  }

  async function save() {
    setError(null);
    setSaving(true);
    const yamlToSubmit = tab === "form" ? formYaml : yamlText;
    try {
      const updated = await api.putWorkflow(name, yamlToSubmit);
      setDoc(updated);
      setIssues(updated.issues);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!confirm(`Delete workflow '${name}'?`)) return;
    try {
      await api.deleteWorkflow(name);
      router.push("/workflows");
    } catch (e) {
      setError(String(e));
    }
  }

  if (loadError) {
    return (
      <section className="space-y-4">
        <div className="card border-err/40 p-3 text-sm text-err">{loadError}</div>
        <Link href="/workflows" className="btn">Back</Link>
      </section>
    );
  }
  if (!doc) return <section className="text-sm text-muted">loading…</section>;

  return (
    <section className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">{name}</h1>
          <p className="text-xs font-mono text-muted">{doc.path}</p>
        </div>
        <div className="flex gap-2">
          <Link href={`/runs/new?workflow=${encodeURIComponent(name)}`} className="btn btn-primary">
            Run
          </Link>
          <button className="btn" onClick={remove}>Delete</button>
          <Link href="/workflows" className="btn">Back</Link>
        </div>
      </header>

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
        <WorkflowForm state={state} nameLocked onChange={setState} />
      ) : (
        <YamlEditor yaml={yamlText} onChange={setYamlText} rows={30} />
      )}

      {issues.length > 0 ? (
        <div className="card border-warn/40 p-3 text-xs text-warn">
          <strong>Validation issues:</strong>
          <ul className="mt-1 list-disc pl-5">
            {issues.map((i) => <li key={i}>{i}</li>)}
          </ul>
        </div>
      ) : null}

      {error ? <div className="card border-err/40 p-3 text-sm text-err">{error}</div> : null}

      <div className="flex justify-end gap-2">
        <button className="btn" onClick={validate}>Validate</button>
        <button className="btn btn-primary" disabled={saving} onClick={save}>
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </section>
  );
}

function agentSetNameFromRef(ref: string): string | null {
  const m = ref.match(/([^/]+)\.agentset\.yaml$/);
  return m ? m[1] : null;
}

// Best-effort: scrape the $ref string out of the YAML so we can compare
// against the form's current agentSetRef and skip needless refetches.
function extractAgentSetRef(yaml: string): string | null {
  const m = yaml.match(/agentSet:\s*\n?\s*\$ref:\s*([^\n]+)/) ||
    yaml.match(/agentSet:\s*\{\s*\$ref:\s*([^}]+)\}/);
  return m ? m[1].trim().replace(/^['"]|['"]$/g, "") : null;
}
