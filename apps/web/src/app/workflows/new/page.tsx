"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { WorkflowForm, previewWorkflowYaml, type WorkflowFormState } from "@/components/workflow-form";
import { YamlEditor } from "@/components/yaml-tab";
import { emptyWorkflow, workflowFromYaml } from "@/lib/workflow-form";

export default function NewWorkflowPage() {
  const router = useRouter();
  const [tab, setTab] = useState<"form" | "yaml">("form");
  const [state, setState] = useState<WorkflowFormState>(emptyWorkflow());
  const [yamlText, setYamlText] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [issues, setIssues] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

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
      const created = await api.createWorkflow(yamlToSubmit);
      router.push(`/workflows/${encodeURIComponent(created.name)}`);
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">New workflow</h1>
        <Link href="/workflows" className="btn">Back</Link>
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
        <WorkflowForm state={state} onChange={setState} />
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
          {saving ? "Saving…" : "Create"}
        </button>
      </div>
    </section>
  );
}
