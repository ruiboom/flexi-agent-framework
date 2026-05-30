"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { api, type CheckpointSummary, type RunDetail, type WorkflowDetail } from "@/lib/api";
import { useRunStream } from "@/lib/ws";
import { RunTimeline } from "@/components/run-timeline";
import { WorkflowGraph } from "@/components/workflow-graph";

function statusClass(s: string) {
  return (
    {
      running: "badge-running",
      completed: "badge-completed",
      error: "badge-error",
      cancelled: "badge-cancelled",
      pending: "badge-pending",
      warming: "badge-warming",
      awaiting_human: "badge-pending",
    } as Record<string, string>
  )[s] ?? "";
}

export default function RunViewerPage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;
  const [run, setRun] = useState<RunDetail | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [injection, setInjection] = useState("");
  const [actionPending, setActionPending] = useState(false);
  const [checkpoints, setCheckpoints] = useState<CheckpointSummary[] | null>(null);
  const [showCheckpoints, setShowCheckpoints] = useState(false);

  const stream = useRunStream(runId);

  const refreshRun = () => api.getRun(runId).then(setRun).catch(() => {});

  useEffect(() => {
    if (!runId) return;
    api.getRun(runId).then(setRun).catch((e) => setLoadError(String(e)));
  }, [runId]);

  useEffect(() => {
    if (!run?.workflow_name) return;
    api.getWorkflow(run.workflow_name).then(setWorkflow).catch(() => {});
  }, [run?.workflow_name]);

  // When the live stream's status changes, sync the run record.
  useEffect(() => {
    if (!runId) return;
    refreshRun();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stream.status, stream.endStatus]);

  // Effective lifecycle status used by the UI buttons.
  // While a `run.warming_models` "started" event is the latest seen, the
  // engine is in the warming step — show that explicitly so the user knows
  // the 10-30s wait is the cold-start tax, not a stuck run.
  const lastEvent = stream.events[stream.events.length - 1];
  const isWarming =
    lastEvent?.kind === "run.warming_models" &&
    (lastEvent.payload as { stage?: string } | undefined)?.stage === "started";
  const effective: string = isWarming
    ? "warming"
    : stream.status === "live"
    ? "running"
    : run?.status === "awaiting_human"
    ? "awaiting_human"
    : stream.status === "connecting" && !run?.status
    ? "pending"
    : run?.status ?? "pending";

  async function send() {
    if (!injection.trim()) return;
    setActionPending(true);
    try {
      await api.injectMessage(runId, injection);
      setInjection("");
    } catch (e) {
      console.error(e);
    } finally {
      setActionPending(false);
    }
  }

  async function withAction(fn: () => Promise<unknown>) {
    setActionPending(true);
    try {
      await fn();
      await refreshRun();
    } catch (e) {
      console.error(e);
    } finally {
      setActionPending(false);
    }
  }

  async function loadCheckpoints() {
    setShowCheckpoints(true);
    try {
      const cps = await api.listCheckpoints(runId);
      setCheckpoints(cps);
    } catch (e) {
      console.error(e);
      setCheckpoints([]);
    }
  }

  const allAgents = workflow
    ? [...(workflow.parsed.spec.agentSet?.agents ?? []), ...workflow.parsed.spec.agents]
    : [];

  const canPause = effective === "running";
  const canResume = effective === "awaiting_human";
  const canStop = effective === "running" || effective === "awaiting_human";
  const canInject = effective === "running" || effective === "awaiting_human";

  return (
    <section className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_380px]">
      <div className="space-y-4">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">{run?.workflow_name ?? "…"}</h1>
            <p className="text-xs font-mono text-muted">{runId}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className={`badge ${statusClass(effective)}`}>{effective}</span>
            {workflow?.parsed.spec.security?.shell &&
            (workflow.parsed.spec.security.shell.additionalAllowlist.length > 0 ||
              workflow.parsed.spec.security.shell.timeoutSeconds !== 20) ? (
              <span
                className="badge badge-error"
                title={
                  "This workflow has expanded the shell allowlist. Extra commands: " +
                  (workflow.parsed.spec.security.shell.additionalAllowlist.join(", ") ||
                    "(none)") +
                  ` · timeout: ${workflow.parsed.spec.security.shell.timeoutSeconds}s`
                }
              >
                ⚠ extended shell
              </span>
            ) : null}
            {stream.totalTokens.total > 0 ? (
              <span className="badge text-xs text-muted">
                {stream.totalTokens.input}+{stream.totalTokens.output}={stream.totalTokens.total} tokens
              </span>
            ) : null}
            {canPause ? (
              <button
                className="btn"
                disabled={actionPending}
                onClick={() => withAction(() => api.pauseRun(runId))}
              >
                Pause
              </button>
            ) : null}
            {canResume ? (
              <button
                className="btn btn-primary"
                disabled={actionPending}
                onClick={() => withAction(() => api.resumeRun(runId))}
              >
                Resume
              </button>
            ) : null}
            {canStop ? (
              <button
                className="btn"
                disabled={actionPending}
                onClick={() => withAction(() => api.stopRun(runId))}
              >
                Stop
              </button>
            ) : null}
            <Link href="/runs" className="btn">All runs</Link>
          </div>
        </header>

        {loadError ? <div className="card border-err/40 p-3 text-sm text-err">{loadError}</div> : null}
        {stream.errorMessage ? (
          <div className="card border-err/40 p-3 text-sm text-err">{stream.errorMessage}</div>
        ) : null}
        {run?.error ? (
          <div className="card border-err/40 p-3 text-sm text-err">
            <strong className="mr-2">error:</strong>
            {run.error}
          </div>
        ) : null}

        <RunTimeline turns={stream.turns} events={stream.events} />
      </div>

      <aside className="space-y-4">
        {workflow ? (
          <div className="card p-3">
            <div className="label mb-2">Workflow</div>
            <WorkflowGraph workflow={workflow.parsed} currentAgent={stream.currentAgent} />
            {allAgents.length > 0 ? (
              <div className="mt-3 space-y-1.5 text-xs">
                {allAgents.map((a) => (
                  <div key={a.name} className="flex items-center gap-2">
                    <span
                      className={`inline-block h-2 w-2 rounded-full ${
                        stream.currentAgent === a.name ? "bg-accent" : "bg-border"
                      }`}
                    />
                    <span className="font-mono">{a.name}</span>
                    <span className="text-muted">{a.model.name}</span>
                    {a.tools.length > 0 ? (
                      <span className="ml-auto text-muted">tools: {a.tools.length}</span>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="card p-4">
          <div className="label mb-2">Inputs</div>
          {run ? (
            <pre className="overflow-auto rounded bg-bg p-2 text-xs font-mono">
              {JSON.stringify(run.inputs, null, 2)}
            </pre>
          ) : (
            <div className="text-xs text-muted">loading…</div>
          )}
        </div>

        <div className="card p-4">
          <div className="label mb-2">Inject a human message</div>
          <textarea
            className="input min-h-[100px] font-mono"
            placeholder={
              canInject
                ? "agents will see this on their next turn"
                : "available while a run is running or paused"
            }
            value={injection}
            onChange={(e) => setInjection(e.target.value)}
          />
          <button
            className="btn btn-primary mt-2 w-full"
            onClick={send}
            disabled={actionPending || !injection.trim() || !canInject}
          >
            {actionPending ? "Sending…" : "Send"}
          </button>
        </div>

        <div className="card p-4">
          <button
            className="label w-full text-left hover:text-text"
            onClick={() => (showCheckpoints ? setShowCheckpoints(false) : loadCheckpoints())}
          >
            {showCheckpoints ? "▼" : "▶"} LangGraph checkpoints
          </button>
          {showCheckpoints ? (
            <div className="mt-3 space-y-2 text-xs">
              {checkpoints === null ? (
                <div className="text-muted">loading…</div>
              ) : checkpoints.length === 0 ? (
                <div className="text-muted">no checkpoints yet</div>
              ) : (
                checkpoints.map((c) => (
                  <div key={c.checkpoint_id} className="rounded border border-border p-2">
                    <div className="flex items-center justify-between gap-2">
                      <code className="truncate font-mono text-[10px] text-muted">
                        {c.checkpoint_id.slice(0, 12)}…
                      </code>
                      {c.next_nodes.length > 0 ? (
                        <span className="badge text-[10px]">next: {c.next_nodes.join(",")}</span>
                      ) : (
                        <span className="badge text-[10px]">terminal</span>
                      )}
                      <button
                        className="ml-auto text-[10px] text-muted hover:text-text"
                        onClick={async () => {
                          try {
                            const r = await api.forkRun(runId, c.checkpoint_id);
                            window.location.href = `/runs/${r.run_id}`;
                          } catch (e) {
                            alert(`Fork failed: ${e}`);
                          }
                        }}
                      >
                        ⎘ fork
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          ) : null}
        </div>
      </aside>
    </section>
  );
}
