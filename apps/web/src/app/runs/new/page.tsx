"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, type WorkflowSummary } from "@/lib/api";

export default function NewRunPage() {
  return (
    <Suspense fallback={<section className="text-sm text-muted">loading…</section>}>
      <NewRunInner />
    </Suspense>
  );
}

function NewRunInner() {
  const params = useSearchParams();
  const router = useRouter();

  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([]);
  const [selected, setSelected] = useState<string>(params.get("workflow") ?? "");
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listWorkflows().then((wfs) => {
      setWorkflows(wfs);
      if (!selected && wfs.length) setSelected(wfs[0].name);
    });
  }, []);

  const current = workflows.find((w) => w.name === selected);

  useEffect(() => {
    if (!current) return;
    const seed: Record<string, string> = {};
    for (const inp of current.inputs) {
      seed[inp.name] = inputs[inp.name] ?? (typeof inp.default === "string" ? inp.default : "");
    }
    setInputs(seed);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, workflows.length]);

  async function start() {
    if (!current) return;
    setSubmitting(true);
    setError(null);
    try {
      const run = await api.startRun(current.name, inputs);
      router.push(`/runs/${run.run_id}`);
    } catch (e) {
      setError(String(e));
      setSubmitting(false);
    }
  }

  return (
    <section className="mx-auto max-w-2xl space-y-6">
      <h1 className="text-xl font-semibold">Start a run</h1>

      <div className="card space-y-4 p-5">
        <div>
          <label className="label mb-1 block">Workflow</label>
          <select
            className="input"
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
          >
            {workflows.map((w) => (
              <option key={w.name} value={w.name}>
                {w.name}
              </option>
            ))}
          </select>
          {current?.description ? (
            <p className="mt-2 text-xs text-muted">{current.description}</p>
          ) : null}
        </div>

        {current && current.inputs.length > 0 ? (
          <div className="space-y-3">
            {current.inputs.map((inp) => (
              <div key={inp.name}>
                <label className="label mb-1 block">
                  {inp.name}
                  {inp.required ? <span className="text-err"> *</span> : null}
                </label>
                <textarea
                  className="input min-h-[80px] font-mono"
                  placeholder={inp.description ?? `${inp.name}…`}
                  value={inputs[inp.name] ?? ""}
                  onChange={(e) =>
                    setInputs((prev) => ({ ...prev, [inp.name]: e.target.value }))
                  }
                />
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted">This workflow has no declared inputs.</p>
        )}

        {error ? <div className="text-sm text-err">{error}</div> : null}

        <button
          className="btn btn-primary w-full"
          onClick={start}
          disabled={!current || submitting}
        >
          {submitting ? "Starting…" : "Start run"}
        </button>
      </div>
    </section>
  );
}
