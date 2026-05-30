import Link from "next/link";
import { notFound } from "next/navigation";
import type { WorkflowDetail } from "@/lib/api";

async function getWorkflow(name: string): Promise<WorkflowDetail | null> {
  const res = await fetch(`http://127.0.0.1:8000/api/workflows/${encodeURIComponent(name)}`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export default async function WorkflowDetailPage({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  const { name } = await params;
  const wf = await getWorkflow(name);
  if (!wf) notFound();

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">{wf.name}</h1>
          <p className="text-xs text-muted font-mono">{wf.path}</p>
        </div>
        <div className="flex gap-2">
          <Link href={`/runs/new?workflow=${encodeURIComponent(wf.name)}`} className="btn btn-primary">
            Run
          </Link>
          <Link href={`/workflows/${encodeURIComponent(wf.name)}/edit`} className="btn">Edit</Link>
          <Link href="/workflows" className="btn">Back</Link>
        </div>
      </div>

      {wf.issues.length > 0 ? (
        <div className="card border-warn/40 bg-warn/5 p-4 text-sm text-warn">
          <strong>Validation issues:</strong>
          <ul className="mt-1 list-disc pl-5">
            {wf.issues.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {wf.parsed.spec.security?.shell &&
      (wf.parsed.spec.security.shell.additionalAllowlist.length > 0 ||
        wf.parsed.spec.security.shell.timeoutSeconds !== 20) ? (
        <div className="card border-err/40 bg-err/5 p-4 text-sm text-err">
          <strong>⚠ Extended shell allowlist.</strong>{" "}
          This workflow opts into shell commands beyond the default read-only set.
          Run only if you trust the workflow author.
          <ul className="mt-2 list-disc pl-5 text-xs">
            {wf.parsed.spec.security.shell.additionalAllowlist.length > 0 ? (
              <li>
                added: <code className="font-mono">{wf.parsed.spec.security.shell.additionalAllowlist.join(", ")}</code>
              </li>
            ) : null}
            <li>timeout: {wf.parsed.spec.security.shell.timeoutSeconds}s</li>
          </ul>
        </div>
      ) : null}

      <div className="card p-0 overflow-hidden">
        <pre className="overflow-auto p-4 text-xs font-mono whitespace-pre">{wf.yaml}</pre>
      </div>
    </section>
  );
}
