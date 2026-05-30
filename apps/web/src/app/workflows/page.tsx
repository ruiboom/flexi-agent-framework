import Link from "next/link";
import type { WorkflowSummary } from "@/lib/api";

async function getWorkflows(): Promise<WorkflowSummary[]> {
  const res = await fetch("http://127.0.0.1:8000/api/workflows", { cache: "no-store" });
  if (!res.ok) return [];
  return res.json();
}

export default async function WorkflowsPage() {
  const workflows = await getWorkflows();

  return (
    <section className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Workflows</h1>
          <p className="text-sm text-muted">YAML files discovered under <code className="font-mono">workflows/</code></p>
        </div>
        <div className="flex gap-2">
          <Link href="/workflows/new" className="btn">New workflow</Link>
          <Link href="/runs/new" className="btn btn-primary">Start a run</Link>
        </div>
      </div>

      {workflows.length === 0 ? (
        <div className="card p-6 text-sm text-muted">
          No workflows yet. Drop a <code className="font-mono">*.workflow.yaml</code> in
          {" "}<code className="font-mono">workflows/examples/</code>.
        </div>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {workflows.map((wf) => (
            <li key={wf.name} className="card p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="font-medium">{wf.name}</h2>
                  {wf.description ? (
                    <p className="mt-1 text-sm text-muted">{wf.description}</p>
                  ) : null}
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <span className="badge">entry: {wf.entry}</span>
                {wf.inputs.map((i) => (
                  <span key={i.name} className="badge">{i.name}</span>
                ))}
              </div>
              <div className="mt-4 flex gap-2">
                <Link href={`/runs/new?workflow=${encodeURIComponent(wf.name)}`} className="btn btn-primary text-xs">
                  Run
                </Link>
                <Link href={`/workflows/${encodeURIComponent(wf.name)}`} className="btn text-xs">
                  View YAML
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
