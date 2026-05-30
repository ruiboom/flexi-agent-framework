import Link from "next/link";
import type { AgentSummary } from "@/lib/api";

async function getAgents(): Promise<AgentSummary[]> {
  const res = await fetch("http://127.0.0.1:8000/api/agents", { cache: "no-store" });
  if (!res.ok) return [];
  return res.json();
}

export default async function AgentsPage() {
  const agents = await getAgents();
  return (
    <section className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold">Agents</h1>
          <p className="text-sm text-muted">
            Reusable agent definitions in <code className="font-mono">workflows/agents/</code>.
            They can be referenced by workflows or agent sets via <code className="font-mono">$ref</code>.
          </p>
        </div>
        <Link href="/agents/new" className="btn btn-primary">New agent</Link>
      </div>

      {agents.length === 0 ? (
        <div className="card p-6 text-sm text-muted">
          No agents yet. <Link className="underline" href="/agents/new">Create one</Link>.
        </div>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {agents.map((a) => (
            <li key={a.name} className="card p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="font-medium">{a.name}</h2>
                  {a.description ? (
                    <p className="mt-1 text-sm text-muted line-clamp-2">{a.description}</p>
                  ) : null}
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <span className="badge text-xs">{a.model}</span>
                {a.tool_count > 0 ? (
                  <span className="badge text-xs">{a.tool_count} tools</span>
                ) : null}
              </div>
              <div className="mt-4 flex gap-2">
                <Link
                  href={`/agents/${encodeURIComponent(a.name)}`}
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
