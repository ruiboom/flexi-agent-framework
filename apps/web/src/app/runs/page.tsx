import Link from "next/link";
import type { RunSummary } from "@/lib/api";

async function getRuns(): Promise<RunSummary[]> {
  const res = await fetch("http://127.0.0.1:8000/api/runs", { cache: "no-store" });
  if (!res.ok) return [];
  return res.json();
}

function statusBadgeClass(s: RunSummary["status"]) {
  return {
    running: "badge-running",
    completed: "badge-completed",
    error: "badge-error",
    cancelled: "badge-cancelled",
    pending: "badge-pending",
    warming: "badge-warming",
    awaiting_human: "badge-pending",
  }[s];
}

export default async function RunsPage() {
  const runs = await getRuns();
  return (
    <section className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Runs</h1>
          <p className="text-sm text-muted">History from <code className="font-mono">data/flexi.db</code></p>
        </div>
        <Link href="/runs/new" className="btn btn-primary">New run</Link>
      </div>

      {runs.length === 0 ? (
        <div className="card p-6 text-sm text-muted">No runs yet.</div>
      ) : (
        <div className="card overflow-hidden">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-muted">
              <tr>
                <th className="px-4 py-2 font-medium">Started</th>
                <th className="px-4 py-2 font-medium">Workflow</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Run ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {runs.map((r) => (
                <tr key={r.run_id} className="hover:bg-bg/50">
                  <td className="px-4 py-2 text-muted">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="px-4 py-2">
                    <Link href={`/runs/${r.run_id}`} className="hover:underline">{r.workflow_name}</Link>
                  </td>
                  <td className="px-4 py-2">
                    <span className={`badge ${statusBadgeClass(r.status)}`}>{r.status}</span>
                  </td>
                  <td className="px-4 py-2 text-xs font-mono text-muted">{r.run_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
