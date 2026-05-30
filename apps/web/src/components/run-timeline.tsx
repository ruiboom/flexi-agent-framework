"use client";

import { useState } from "react";
import type { FlexiEvent } from "@/lib/api";
import type { AgentTurn, ToolCall } from "@/lib/ws";

export function RunTimeline({
  turns,
  events,
}: {
  turns: AgentTurn[];
  events: FlexiEvent[];
}) {
  const lifecycle = events.filter(
    (e) =>
      e.kind === "run.started" ||
      e.kind === "run.paused" ||
      e.kind === "run.resumed" ||
      e.kind === "run.completed" ||
      e.kind === "run.error" ||
      e.kind === "run.cancelled" ||
      e.kind === "run.warming_models" ||
      e.kind === "human.message.injected",
  );

  const items: { sortKey: number; node: React.ReactNode; key: string }[] = [];
  for (const e of lifecycle) {
    items.push({ sortKey: e.seq, key: e.event_id, node: <LifecycleRow event={e} /> });
  }
  for (const t of turns) {
    const seq = events.find((e) => e.created_at === t.startedAt)?.seq ?? 0;
    items.push({
      sortKey: seq,
      key: `${t.agent}-${t.startedAt}`,
      node: <TurnCard turn={t} />,
    });
  }
  items.sort((a, b) => a.sortKey - b.sortKey);

  return (
    <div className="space-y-3">
      {items.length === 0 ? (
        <div className="card p-6 text-sm text-muted">Waiting for events…</div>
      ) : (
        items.map((it) => <div key={it.key}>{it.node}</div>)
      )}
    </div>
  );
}

const LIFECYCLE_ICONS: Record<string, string> = {
  "run.started": "▶",
  "run.completed": "✓",
  "run.error": "✗",
  "run.cancelled": "■",
  "human.message.injected": "✎",
};
const LIFECYCLE_COLORS: Record<string, string> = {
  "run.started": "text-accent2",
  "run.completed": "text-ok",
  "run.error": "text-err",
  "run.cancelled": "text-muted",
  "human.message.injected": "text-warn",
};

function LifecycleRow({ event }: { event: FlexiEvent }) {
  const icon = LIFECYCLE_ICONS[event.kind] ?? "·";
  const color = LIFECYCLE_COLORS[event.kind] ?? "text-muted";
  return (
    <div className={`flex items-center gap-3 rounded-md border border-border bg-surface px-3 py-2 text-sm ${color}`}>
      <span className="font-mono">{icon}</span>
      <span className="font-medium">{event.kind}</span>
      <span className="ml-auto text-xs text-muted">{new Date(event.created_at).toLocaleTimeString()}</span>
      {event.kind === "run.error" && typeof event.payload.error === "string" ? (
        <span className="ml-2 text-xs">{event.payload.error}</span>
      ) : null}
      {event.kind === "human.message.injected" && typeof event.payload.content === "string" ? (
        <span className="ml-2 text-xs italic text-text">"{event.payload.content}"</span>
      ) : null}
      {event.kind === "run.warming_models" ? (
        <span className="ml-2 text-xs text-muted">
          {(event.payload.stage as string) ?? ""}{" "}
          {Array.isArray(event.payload.models)
            ? `(${(event.payload.models as string[]).join(", ")})`
            : ""}
        </span>
      ) : null}
    </div>
  );
}

function TurnCard({ turn }: { turn: AgentTurn }) {
  const inProgress = turn.finalContent === null && !turn.exited && !turn.errorMessage;
  const body = turn.finalContent ?? turn.thinking;
  return (
    <div className={`card p-4 ${turn.errorMessage ? "border-err/40" : ""}`}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={`badge ${turn.errorMessage ? "badge-error" : "badge-running"}`}>
            {turn.agent}
          </span>
          <span className="text-xs text-muted">
            {turn.errorMessage
              ? "errored"
              : turn.exited
              ? "exited"
              : turn.finalContent !== null
              ? "complete"
              : turn.thinking
              ? "thinking…"
              : "starting…"}
          </span>
          {turn.usage ? (
            <span className="badge text-[10px] text-muted">
              {turn.usage.input}+{turn.usage.output}={turn.usage.total} tok
            </span>
          ) : null}
        </div>
        <span className="text-xs text-muted">{new Date(turn.startedAt).toLocaleTimeString()}</span>
      </div>
      {turn.errorMessage ? (
        <p className="mb-2 text-xs text-err">{turn.errorMessage}</p>
      ) : null}
      {body ? (
        <pre className="whitespace-pre-wrap break-words text-sm leading-relaxed">
          {body}
          {inProgress && !turn.finalContent ? (
            <span className="ml-1 inline-block h-3 w-1.5 animate-pulse bg-accent" />
          ) : null}
        </pre>
      ) : null}
      {turn.toolCalls.length > 0 ? (
        <div className="mt-3 space-y-2">
          {turn.toolCalls.map((tc) => (
            <ToolCallBlock key={tc.callId} call={tc} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ToolCallBlock({ call }: { call: ToolCall }) {
  const [open, setOpen] = useState(false);
  const status = call.error ? "error" : call.result !== null ? "done" : "running";
  const statusColor =
    status === "error" ? "text-err border-err/40" : status === "done" ? "text-ok border-ok/40" : "text-accent2 border-accent2/40";

  return (
    <div className={`rounded-md border bg-bg px-3 py-2 text-xs ${statusColor}`}>
      <button
        className="flex w-full items-center gap-2 text-left"
        onClick={() => setOpen((o) => !o)}
      >
        <span className="font-mono">{open ? "▼" : "▶"}</span>
        <span className="font-medium">tool · {call.tool}</span>
        <span className="ml-auto text-muted">
          {status === "running"
            ? "calling…"
            : status === "error"
            ? "error"
            : "ok"}
        </span>
      </button>
      {open ? (
        <div className="mt-2 space-y-1.5 text-text">
          <Section label="args">
            <pre className="overflow-auto rounded bg-surface p-2 font-mono">
              {JSON.stringify(call.args, null, 2)}
            </pre>
          </Section>
          {call.result !== null ? (
            <Section label="result">
              <pre className="overflow-auto whitespace-pre-wrap rounded bg-surface p-2 font-mono">
                {call.result}
              </pre>
            </Section>
          ) : null}
          {call.error ? (
            <Section label="error">
              <pre className="overflow-auto rounded bg-surface p-2 font-mono text-err">{call.error}</pre>
            </Section>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="label mb-0.5">{label}</div>
      {children}
    </div>
  );
}
