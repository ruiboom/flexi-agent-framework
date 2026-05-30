"use client";

import { useEffect, useReducer, useRef } from "react";
import type { FlexiEvent } from "./api";

type WsEnvelope =
  | {
      type: "event";
      event_id: string;
      run_id: string;
      seq: number;
      kind: FlexiEvent["kind"];
      payload: Record<string, unknown>;
      created_at: string;
    }
  | { type: "end"; status: string }
  | { type: "error"; message: string };

export type ToolCall = {
  callId: string;
  tool: string;
  args: unknown;
  result: string | null;
  error: string | null;
  startedAt: string;
};

export type AgentTurn = {
  agent: string;
  thinking: string;
  finalContent: string | null;
  toolCalls: ToolCall[];
  startedAt: string;
  exited: boolean;
  errorMessage: string | null;
  usage: { input: number; output: number; total: number } | null;
};

export type RunStreamState = {
  events: FlexiEvent[];
  turns: AgentTurn[];
  currentAgent: string | null;
  status: "connecting" | "live" | "ended" | "error";
  endStatus: string | null;
  errorMessage: string | null;
  lastSeq: number;
  totalTokens: { input: number; output: number; total: number };
};

type Action =
  | { type: "wsOpen" }
  | { type: "event"; event: FlexiEvent }
  | { type: "end"; status: string }
  | { type: "error"; message: string }
  | { type: "reset" }
  | { type: "reconnecting" };

const initial: RunStreamState = {
  events: [],
  turns: [],
  currentAgent: null,
  status: "connecting",
  endStatus: null,
  errorMessage: null,
  lastSeq: -1,
  totalTokens: { input: 0, output: 0, total: 0 },
};

function reduce(state: RunStreamState, action: Action): RunStreamState {
  switch (action.type) {
    case "reset":
      return initial;
    case "wsOpen":
      return state.status === "ended" ? state : { ...state, status: "live", errorMessage: null };
    case "reconnecting":
      return state.status === "ended" ? state : { ...state, status: "connecting", errorMessage: null };
    case "end":
      if (state.status === "ended" && state.endStatus && action.status === "closed") return state;
      return { ...state, status: "ended", endStatus: action.status };
    case "error":
      return { ...state, status: "error", errorMessage: action.message };
    case "event": {
      const { event } = action;
      if (state.events.some((e) => e.event_id === event.event_id)) return state;
      const events = [...state.events, event];
      const lastSeq = Math.max(state.lastSeq, event.seq);
      const next = applyEvent(state, event);
      return { ...next, events, lastSeq };
    }
  }
}

function applyEvent(state: RunStreamState, event: FlexiEvent): RunStreamState {
  const agent = (event.payload.agent as string | null) ?? null;
  const turns = [...state.turns];

  function patchLastTurn(matcher: (t: AgentTurn) => boolean, patch: (t: AgentTurn) => AgentTurn) {
    for (let i = turns.length - 1; i >= 0; i--) {
      if (matcher(turns[i])) {
        turns[i] = patch(turns[i]);
        return true;
      }
    }
    return false;
  }

  switch (event.kind) {
    case "agent.entered": {
      if (!agent) return state;
      turns.push({
        agent,
        thinking: "",
        finalContent: null,
        toolCalls: [],
        startedAt: event.created_at,
        exited: false,
        errorMessage: null,
        usage: null,
      });
      return { ...state, turns, currentAgent: agent };
    }
    case "agent.exited": {
      if (!agent) return state;
      patchLastTurn(
        (t) => t.agent === agent && !t.exited,
        (t) => ({ ...t, exited: true }),
      );
      return { ...state, turns, currentAgent: null };
    }
    case "agent.thinking": {
      const delta = (event.payload.delta as string) ?? "";
      if (!agent || !delta) return state;
      const matched = patchLastTurn(
        (t) => t.agent === agent && !t.exited && t.finalContent === null,
        (t) => ({ ...t, thinking: t.thinking + delta }),
      );
      if (!matched) {
        turns.push({
          agent,
          thinking: delta,
          finalContent: null,
          toolCalls: [],
          startedAt: event.created_at,
          exited: false,
          errorMessage: null,
          usage: null,
        });
      }
      return { ...state, turns, currentAgent: agent };
    }
    case "agent.message": {
      const content = (event.payload.content as string) ?? "";
      if (!agent) return state;
      const usageRaw = event.payload.usage as
        | { input_tokens?: number; output_tokens?: number; total_tokens?: number }
        | null
        | undefined;
      const usage = usageRaw
        ? {
            input: usageRaw.input_tokens ?? 0,
            output: usageRaw.output_tokens ?? 0,
            total:
              usageRaw.total_tokens ??
              (usageRaw.input_tokens ?? 0) + (usageRaw.output_tokens ?? 0),
          }
        : null;
      const matched = patchLastTurn(
        (t) => t.agent === agent && !t.exited && t.finalContent === null,
        (t) => ({ ...t, finalContent: content, thinking: "", usage }),
      );
      if (!matched) {
        turns.push({
          agent,
          thinking: "",
          finalContent: content,
          toolCalls: [],
          startedAt: event.created_at,
          exited: false,
          errorMessage: null,
          usage,
        });
      }
      const total = state.totalTokens;
      const newTotal = usage
        ? {
            input: total.input + usage.input,
            output: total.output + usage.output,
            total: total.total + usage.total,
          }
        : total;
      return { ...state, turns, totalTokens: newTotal };
    }
    case "agent.error": {
      if (!agent) return state;
      const errStr = (event.payload.error as string) ?? "error";
      patchLastTurn(
        (t) => t.agent === agent && !t.exited,
        (t) => ({ ...t, errorMessage: errStr }),
      );
      return { ...state, turns };
    }
    case "tool.call.started": {
      if (!agent) return state;
      const callId = (event.payload.call_id as string) ?? "";
      const tool = (event.payload.tool as string) ?? "";
      const args = event.payload.args;
      patchLastTurn(
        (t) => t.agent === agent && !t.exited,
        (t) => ({
          ...t,
          toolCalls: [
            ...t.toolCalls,
            { callId, tool, args, result: null, error: null, startedAt: event.created_at },
          ],
        }),
      );
      return { ...state, turns };
    }
    case "tool.call.completed":
    case "tool.call.error": {
      if (!agent) return state;
      const callId = (event.payload.call_id as string) ?? "";
      const result = (event.payload.result as string) ?? null;
      const error = (event.payload.error as string) ?? null;
      patchLastTurn(
        (t) => t.toolCalls.some((c) => c.callId === callId),
        (t) => ({
          ...t,
          toolCalls: t.toolCalls.map((c) =>
            c.callId === callId
              ? { ...c, result, error: event.kind === "tool.call.error" ? (error ?? "error") : null }
              : c,
          ),
        }),
      );
      return { ...state, turns };
    }
    default:
      return state;
  }
}

const DEFAULT_API_PORT = 8000;
const RECONNECT_DELAYS_MS = [500, 1000, 2000, 4000, 8000];
// Server signals that close the WS for a non-resumable reason — don't reconnect for these.
const TERMINAL_END_STATUSES = new Set(["completed", "error", "cancelled"]);

export function useRunStream(
  runId: string | null,
  opts?: { enabled?: boolean; apiPort?: number },
) {
  const [state, dispatch] = useReducer(reduce, initial);
  const port = opts?.apiPort ?? DEFAULT_API_PORT;
  const lastSeqRef = useRef<number>(-1);
  const wsRef = useRef<WebSocket | null>(null);
  const cancelledRef = useRef(false);
  const attemptRef = useRef(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const endedRef = useRef(false);

  // Mirror lastSeq into a ref so reconnect logic doesn't depend on stale closures.
  useEffect(() => {
    lastSeqRef.current = state.lastSeq;
  }, [state.lastSeq]);

  useEffect(() => {
    if (!runId || opts?.enabled === false) return;
    cancelledRef.current = false;
    endedRef.current = false;
    attemptRef.current = 0;
    dispatch({ type: "reset" });

    const connect = () => {
      if (cancelledRef.current || endedRef.current) return;
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const since = lastSeqRef.current;
      const wsUrl = `${proto}//${window.location.hostname}:${port}/ws/runs/${encodeURIComponent(runId)}/events?since=${since}`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        attemptRef.current = 0;
        dispatch({ type: "wsOpen" });
      };
      ws.onmessage = (msg) => {
        let env: WsEnvelope;
        try {
          env = JSON.parse(msg.data) as WsEnvelope;
        } catch {
          return;
        }
        if (env.type === "event") {
          dispatch({
            type: "event",
            event: {
              event_id: env.event_id,
              run_id: env.run_id,
              seq: env.seq,
              kind: env.kind,
              payload: env.payload,
              created_at: env.created_at,
            },
          });
        } else if (env.type === "end") {
          // Pause/awaiting_human aren't terminal — keep the door open.
          if (TERMINAL_END_STATUSES.has(env.status)) {
            endedRef.current = true;
            dispatch({ type: "end", status: env.status });
          } else {
            // server closed but the run can resume; reconnect after a short delay.
            scheduleReconnect();
          }
        } else if (env.type === "error") {
          dispatch({ type: "error", message: env.message });
        }
      };
      ws.onerror = () => {
        // onclose fires right after; reconnect logic lives there.
      };
      ws.onclose = () => {
        if (endedRef.current || cancelledRef.current) return;
        scheduleReconnect();
      };
    };

    const scheduleReconnect = () => {
      if (cancelledRef.current || endedRef.current) return;
      const idx = Math.min(attemptRef.current, RECONNECT_DELAYS_MS.length - 1);
      const delay = RECONNECT_DELAYS_MS[idx];
      attemptRef.current += 1;
      dispatch({ type: "reconnecting" });
      reconnectTimerRef.current = setTimeout(connect, delay);
    };

    connect();

    return () => {
      cancelledRef.current = true;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      try {
        wsRef.current?.close();
      } catch {}
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, opts?.enabled, port]);

  return state;
}
