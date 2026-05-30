import Link from "next/link";
import type { AgentSetSummary } from "@/lib/api";

async function getAgentSets(): Promise<AgentSetSummary[]> {
  const res = await fetch("http://127.0.0.1:8000/api/agentsets", { cache: "no-store" });
  if (!res.ok) return [];
  return res.json();
}

export default async function AgentSetsPage() {
  const sets = await getAgentSets();
  return (
    <section className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Agent sets</h1>
          <p className="text-sm text-muted">
            Reusable groups of agents. Workflows can pull a whole set in via{" "}
            <code className="font-mono">agentSet: {"{ $ref: ... }"}</code>.
          </p>
        </div>
        <Link href="/agentsets/new" className="btn btn-primary">New agent set</Link>
      </div>

      {sets.length === 0 ? (
        <div className="card p-6 text-sm text-muted">
          No agent sets yet. <Link className="underline" href="/agentsets/new">Create one</Link>.
        </div>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {sets.map((s) => (
            <li key={s.name} className="card p-4">
              <h2 className="font-medium">{s.name}</h2>
              {s.description ? (
                <p className="mt-1 text-sm text-muted line-clamp-2">{s.description}</p>
              ) : null}
              <div className="mt-3 flex gap-1.5">
                <span className="badge text-xs">{s.agent_count} agents</span>
              </div>
              <div className="mt-4 flex gap-2">
                <Link
                  href={`/agentsets/${encodeURIComponent(s.name)}`}
                  className="btn text-xs"
                >
                  Edit
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
