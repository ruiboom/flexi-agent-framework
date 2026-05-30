# Flexi-Agent — User Guide

A friendly, end-to-end tour of the framework: from "what is this" to "I just shipped a multi-agent automation that pauses for human review."

---

## Table of contents

1. [What is Flexi-Agent?](#1-what-is-flexi-agent)
2. [Get it running](#2-get-it-running)
3. [The mental model](#3-the-mental-model)
4. [The run lifecycle](#4-the-run-lifecycle)
5. [Tour of the web UI](#5-tour-of-the-web-ui)
6. [Build your first workflow from scratch](#6-build-your-first-workflow-from-scratch)
7. [Adding a tool](#7-adding-a-tool)
8. [Going multi-agent](#8-going-multi-agent)
9. [Conditional edges & critic loops](#9-conditional-edges--critic-loops)
10. [Reusable agents with `$ref` and AgentSets](#10-reusable-agents-with-ref-and-agentsets)
11. [Tools deep-dive](#11-tools-deep-dive)
12. [Pause, resume, fork](#12-pause-resume-fork)
13. [Troubleshooting](#13-troubleshooting)
14. [Where to look in the source](#14-where-to-look-in-the-source)

---

## 1. What is Flexi-Agent?

Flexi-Agent is a **local-first multi-agent framework** built on [LangGraph](https://github.com/langchain-ai/langgraph). You define automations as YAML — a graph of agents connected by edges. The engine executes the graph, streams every step over WebSocket, and lets you pause runs, inject messages, fork from checkpoints, and resume — all from a web UI.

Three things make it different:

- **Everything runs on your machine.** Models live in [Ollama](https://ollama.com/), checkpoints land in SQLite, the web UI is Next.js. Nothing phones home.
- **YAML is the contract.** No Python required to author a workflow. Edit a `.workflow.yaml` file, refresh the UI, run it.
- **Human-in-the-loop is first-class.** Pause any run, inject a message, resume. Useful for agents that should ask before doing something destructive.

If you've used LangGraph directly, think of Flexi-Agent as a YAML-driven authoring layer plus a web cockpit. If you've used n8n or Zapier, think of it as those, but for LLM agents and with a real graph compiler underneath.

---

## 2. Get it running

### Prerequisites

| What | Why | Install |
|---|---|---|
| **Python 3.11+** with [uv](https://docs.astral.sh/uv/) | runs the engine + API | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **Node 20+** | runs the web UI | [nodejs.org](https://nodejs.org/) |
| **[Ollama](https://ollama.com/)** | hosts the LLM | download from ollama.com, then `ollama serve` |
| At least one model | something for agents to call | `ollama pull llama3.1:8b` |

> The `llama3.1:8b` model (~5 GB) is the smallest model that supports tool calling. Use it for any workflow with `tools:` declared. For chat-only workflows, `llama3:latest` is fine.

### One command to start everything

```bash
./scripts/start.sh
```

That script:

1. Verifies `uv`, `node`, and Ollama are reachable
2. Confirms at least one model is pulled
3. Bootstraps Python and web deps if missing
4. Starts the API on port 8000 and the web UI on port 3000
5. Cleans up both on Ctrl-C

When it's healthy, open **http://localhost:3000** in your browser. Backend is at **http://localhost:8000** (Swagger UI at `/docs`).

### Common environment overrides

```bash
API_PORT=8765 WEB_PORT=3030 ./scripts/start.sh   # different ports
SKIP_OLLAMA_CHECK=1 ./scripts/start.sh           # skip ollama preflight
OLLAMA_HOST=http://192.168.1.5:11434 ./scripts/start.sh  # remote ollama
```

---

## 3. The mental model

Five concepts. Learn these and the YAML reads itself.

```mermaid
graph LR
    W[Workflow] -->|contains| A1[Agent: planner]
    W -->|contains| A2[Agent: writer]
    A1 -->|edge| A2
    A1 -.->|reads/writes| S[(Shared State)]
    A2 -.->|reads/writes| S
    A2 -->|may invoke| T[Tool: filesystem_write]
    T -.->|sandboxed to| WS[Workspace]
    R[Run] -.->|instance of| W
    R -.->|persists in| DB[(SQLite)]
```

### Workflow

A graph definition. Lives in a `.workflow.yaml` file. Has agents, edges between them, an entry point, and the inputs it expects.

### Agent

A single LLM-powered node in the graph. Has a model, a system prompt, an optional tool list, and an iteration limit. Agents read/write a shared state object as they execute.

### Tool

A function an agent can call. Built-ins: `filesystem_read/write/list`, `shell_run`, `web_search`, `web_fetch`. You can also bring your own via [MCP](https://modelcontextprotocol.io/).

### Edge

A connection from one agent to the next. Static (`from: a, to: b`) or conditional (`from: a, conditional: { when, then, else }`). The conditional `when` is a small Python expression evaluated in a sandboxed evaluator over the run state.

### State & Run

**State** is the shared object every agent reads from and writes to during a run. It carries the conversation history, a `scratchpad` for cross-agent communication, and metadata.

**Run** is one execution of a workflow. Each run gets a UUID, a SQLite checkpoint stream, and a workspace directory at `data/workspaces/{run_id}` that scopes filesystem access.

---

## 4. The run lifecycle

Every run moves through a small state machine:

```mermaid
stateDiagram-v2
    [*] --> pending : POST /api/runs
    pending --> warming : engine wakes up
    warming --> running : models warmed (Ollama)
    running --> awaiting_human : pause / human-in-the-loop
    awaiting_human --> warming : resume (re-warm if cold)
    running --> completed : graph finished
    running --> error : unhandled exception
    running --> cancelled : stop_run
    awaiting_human --> cancelled : stop_run
    completed --> [*]
    error --> [*]
    cancelled --> [*]
```

**Why warming exists.** The first call to any Ollama model takes 10–30 seconds while weights are loaded into RAM. The engine pre-warms every unique model in your workflow before the first agent fires, so you don't see your run sitting at "running" doing nothing for 30s. The UI shows a pulsing badge during this window. On resume after a long pause, models that were unloaded get re-warmed for the same reason.

**What "checkpointed between supersteps" means.** LangGraph saves a checkpoint after each node completes. If the API process crashes mid-node (during an LLM call or tool call), that node's in-flight work is lost. On resume, the run picks up at the last completed checkpoint and re-runs the failed node from scratch. Tool calls with side effects (writing a file, sending an email) may therefore execute twice — design accordingly.

---

## 5. Tour of the web UI

Open http://localhost:3000.

### `/workflows` — your library

Every YAML file under `workflows/` is auto-discovered and listed here. Click a workflow to see its YAML, its inputs, and an auto-rendered DAG mini-map. If a workflow opts into [extended shell capability](#11-tools-deep-dive), you'll see a red ⚠ banner here so you know what you're agreeing to before you launch.

### `/runs/new` — launch a run

Pick a workflow, fill in the input fields, hit **Start**. You'll be redirected to the run viewer.

### `/runs/{run_id}` — the run cockpit

The most-used page. You see:

- **Status badge.** `pending` → `warming` (pulsing) → `running` → `completed`.
- **Live timeline.** Every event the engine emits, attributed to the agent that produced it. Tool calls collapse into expandable blocks showing arguments + result.
- **Token meter.** Running input/output/total for the run.
- **Buttons:** Pause, Resume, Stop, Inject message, Fork from checkpoint.
- **DAG mini-map.** Highlights the currently active agent.

### `/runs` — history

Every run that's ever executed, newest first, with status badges and timestamps.

### `/mcp` — MCP servers

Configure external tool servers (Slack, GitHub, custom) via the [Model Context Protocol](https://modelcontextprotocol.io/). Persisted to SQLite; tools become available as `mcp.{server}.{tool}` in agent `tools:` lists.

---

## 6. Build your first workflow from scratch

We'll build an automation that takes a topic and writes a tweet about it. No tools yet — just a single agent. This is the "Hello World" of LLM workflows.

### Step 1 — create the file

In the project root:

```bash
mkdir -p workflows/mine
touch workflows/mine/tweet-writer.workflow.yaml
```

Open the new file and paste:

```yaml
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: tweet-writer
  description: Writes a single tweet on a given topic.
spec:
  agents:
    - name: writer
      model:
        provider: ollama
        name: llama3:latest
        options:
          temperature: 0.8
      systemPrompt: |
        You write concise, witty tweets. 280 characters max.
        Output ONLY the tweet text — no quotes, no preamble.
  entry: writer
  inputs:
    - name: topic
      type: string
      required: true
      description: What to tweet about
```

### Step 2 — refresh and launch

The web UI watches the `workflows/` directory.

1. Go to http://localhost:3000/workflows — your `tweet-writer` should appear.
2. Click it to verify the DAG renders (a single node).
3. Click **Run**, type a topic ("the slow death of RSS"), hit **Start**.
4. Watch the writer agent stream tokens into the timeline.

When it finishes, you'll see the final tweet under the writer's turn.

### What just happened?

```mermaid
sequenceDiagram
    participant U as You
    participant API as Flexi API
    participant E as Engine
    participant O as Ollama
    U->>API: POST /api/runs (workflow=tweet-writer, inputs={topic: "..."})
    API->>E: start_run(...)
    E->>E: save_run(status=pending)
    E->>O: warm_ollama_models([llama3:latest])
    Note over E: status flips to warming, then running
    E->>O: chat completion with system prompt + topic
    O-->>E: streamed tokens
    E-->>API: FlexiEvent(agent.message)
    API-->>U: WebSocket frame per token
    E->>E: save_run(status=completed)
```

Every event is also persisted to SQLite, so you can navigate to `/runs/{id}` later and replay the whole thing.

---

## 7. Adding a tool

Let's give the writer the ability to save the tweet to disk.

### Step 1 — declare the tool on the agent

Edit `tweet-writer.workflow.yaml`:

```yaml
spec:
  agents:
    - name: writer
      model:
        provider: ollama
        name: llama3.1:8b   # SWAP — tools need a tool-capable model
        options:
          temperature: 0.8
      systemPrompt: |
        You write concise, witty tweets. 280 characters max.
        After composing the tweet, call the filesystem_write tool with
        path="tweet.md" and the tweet text as content.
        Then reply with one short sentence confirming the save.
      tools:
        - filesystem_write
  entry: writer
  inputs:
    - name: topic
      type: string
      required: true
```

> **Important:** `llama3:latest` does NOT support tool calling. You need a tool-capable model: `llama3.1:8b`, `qwen2.5:7b+`, `mistral-nemo`, or similar. If your agent declares tools but never invokes them, the model is the suspect.

### Step 2 — run it again

Launch a fresh run. In the timeline you'll now see:

```
agent.entered: writer
agent.thinking: (the model deciding to use the tool)
tool.call.started: filesystem_write({"path": "tweet.md", "content": "..."})
tool.call.completed: "wrote 142 chars to tweet.md"
agent.message: "Saved!"
agent.exited: writer
run.completed
```

Then check `data/workspaces/{run_id}/tweet.md` — there's your tweet, written to a sandboxed directory unique to that run.

### How sandboxing works

```mermaid
graph TB
    A[writer agent] -->|filesystem_write path=tweet.md| T[tool factory]
    T -->|resolved against ctx.workspace_dir| FS[data/workspaces/run_abc/tweet.md]
    A -.->|filesystem_write path=../escape.txt| T
    T -->|path traversal rejected| X[ValueError]
```

Every run gets its own workspace at `data/workspaces/{run_id}/`. Filesystem tool calls are normalized and jailed there — `../escape.txt` is rejected at the tool layer before the OS ever sees it. The `shell_run` tool also `cd`s into this directory, so even allowlisted commands can't roam.

---

## 8. Going multi-agent

Single-agent workflows are easy. Real automation usually has steps: research, draft, critique, polish. Each step is its own agent with its own prompt.

Let's evolve the tweet writer into a **planner → writer** pipeline.

```yaml
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: tweet-planner-writer
  description: Plan three angles, then write the strongest one.
spec:
  agents:
    - name: planner
      model: { provider: ollama, name: llama3.1:8b, options: { temperature: 0.4 } }
      systemPrompt: |
        Given a topic, write three distinct tweet angles, one per line.
        Be specific. No preamble.

    - name: writer
      model: { provider: ollama, name: llama3.1:8b, options: { temperature: 0.7 } }
      systemPrompt: |
        You'll receive three tweet angles. Pick the strongest one and write
        the actual tweet. 280 characters max. Output only the tweet.

  entry: planner
  edges:
    - { from: planner, to: writer }
  inputs:
    - { name: topic, type: string, required: true }
```

The execution looks like:

```mermaid
graph LR
    Start((start)) --> P[planner]
    P --> W[writer]
    W --> End((end))
```

The shared state carries the planner's output forward to the writer automatically — that's the "messages" channel that LangGraph maintains for you. The writer sees the planner's reply as part of its conversation history.

> **Where does the input go?** The `task` field in state gets formatted from your `inputs` and presented to the entry agent as the initial human message. Subsequent agents see the full conversation history.

---

## 9. Conditional edges & critic loops

Static edges always go from A to B. Conditional edges branch based on state.

Suppose we want a critic loop: writer drafts, critic scores it, if "bad" go back to writer, if "good" exit.

```yaml
spec:
  agents:
    - name: writer
      model: { provider: ollama, name: llama3.1:8b }
      systemPrompt: "Write a tweet. Output only the tweet text."

    - name: critic
      model: { provider: ollama, name: llama3.1:8b }
      systemPrompt: |
        Read the latest tweet. Score it.
        Reply with EXACTLY one of:
          VERDICT: approved
          VERDICT: revise
        Then a one-sentence reason.

  entry: writer
  edges:
    - { from: writer, to: critic }
    - from: critic
      conditional:
        when: '"approved" in get("messages.-1.content", "")'
        then: __end__
        else: writer
```

Visualized:

```mermaid
graph LR
    Start((start)) --> W[writer]
    W --> C[critic]
    C -->|approved| End((end))
    C -->|revise| W
```

### The `when` expression

The `when` string is evaluated in a sandboxed evaluator with these helpers:

- `state` — the full state object, dot or bracket access
- `get(path, default=None)` — dotted-path getter, e.g. `get("scratchpad.critic.verdict")`
- `len`, `any`, `all`, `True`, `False`, `None`

If the expression raises (missing key, type error), the edge falls through to `else`. **No arbitrary Python.** No imports, no attribute lookups beyond the helpers above. This is intentional — workflow YAML must be safe to share.

> Avoid infinite loops by setting `spec.limits.maxSteps` (default 30) and `spec.limits.maxWallClockSeconds` (default 600).

---

## 10. Reusable agents with `$ref` and AgentSets

Once you write the same agent definition into three workflows, factor it out.

### A reusable agent file

`workflows/agents/critic.agent.yaml`:

```yaml
apiVersion: flexi/v1
kind: Agent
metadata:
  name: critic
spec:
  name: critic
  model: { provider: ollama, name: llama3.1:8b }
  systemPrompt: |
    Read the latest content. Reply with VERDICT: approved or VERDICT: revise.
```

### Reference it from a workflow

```yaml
spec:
  agents:
    - $ref: ../agents/critic.agent.yaml
    - name: writer
      model: { provider: ollama, name: llama3.1:8b }
      systemPrompt: "Write a tweet."
```

The loader resolves `$ref` recursively before validation, so the schema itself never sees Refs — it always sees fully-expanded agents. Edit the `.agent.yaml` once, every workflow that references it picks up the change.

### AgentSets — bundle multiple agents

`workflows/agentsets/writer-team.agentset.yaml`:

```yaml
apiVersion: flexi/v1
kind: AgentSet
metadata: { name: writer-team }
spec:
  agents:
    - $ref: ../agents/planner.agent.yaml
    - $ref: ../agents/writer.agent.yaml
    - $ref: ../agents/critic.agent.yaml
```

Then in a workflow:

```yaml
spec:
  agentSet: { $ref: ../agentsets/writer-team.agentset.yaml }
  entry: planner
  edges:
    - { from: planner, to: writer }
    - { from: writer, to: critic }
```

---

## 11. Tools deep-dive

### Built-in catalog

| Tool | What it does | Sandbox |
|---|---|---|
| `filesystem_read` | reads a file from the run's workspace | path-jailed to `data/workspaces/{run_id}/` |
| `filesystem_write` | writes a file (creates dirs as needed) | same; 200 KB cap per file |
| `filesystem_list` | lists directory contents | same |
| `shell_run` | runs an allowlisted shell command in the workspace | deny-all default; `ls cat head tail wc grep find echo pwd stat file tree sort uniq diff` allowed; 20s timeout, 50 KB output cap |
| `web_search` | DuckDuckGo HTML search | network egress; results truncated |
| `web_fetch` | fetches a URL, returns text content | network egress; size-capped |

### Per-workflow shell extension

The default shell allowlist is intentionally read-only. Workflows that need more declare it explicitly:

```yaml
spec:
  agents: [...]
  security:
    shell:
      additionalAllowlist: [npm, git, pytest]
      timeoutSeconds: 120
```

When this is set, the run viewer and workflow page both render a red ⚠ "extended shell" badge. Allowlist-extension only — there's no unrestricted "danger mode." If you need that, fork the tool.

### MCP (Model Context Protocol)

For tools that don't ship as built-ins, attach an MCP server via the `/mcp` page in the UI. Once registered, its tools appear as `mcp.{server}.{tool}` and can be added to any agent's `tools:` list.

```yaml
agents:
  - name: github_bot
    tools:
      - mcp.github.create_issue
      - mcp.github.add_comment
```

---

## 12. Pause, resume, fork

Long-running automations need human supervision. The cockpit gives you three controls.

### Pause + inject

Click **Pause** on a running run. The current node finishes (LangGraph doesn't preempt mid-node) and the run lands in `awaiting_human`. While paused you can:

- **Inject a message** — appends a `HumanMessage` to the conversation. The next agent to run will see your text alongside the prior context.
- **Resume** — picks up at the next node. If models were unloaded during a long pause, they get re-warmed first.

This is gold for "are you sure?" gates. Have the agent ask a question, pause, you answer in the chat box, resume.

### Fork from checkpoint

Every superstep produces a checkpoint. From the run viewer, **List checkpoints** shows them in order. **Fork** creates a brand-new run that starts from that checkpoint's state. Useful for:

- "What if the writer had been more terse?" — fork from before the writer ran, change the prompt, replay
- A/B testing two variations from the same intermediate state

```mermaid
graph LR
    A[planner cp] --> B[writer cp] --> C[critic cp] --> D[completed]
    B -.fork.-> B2[writer cp']  --> C2[critic cp']  --> D2[completed]
```

### Stop

Hard cancel. The run task is killed; status flips to `cancelled`; nothing replays.

---

## 13. Troubleshooting

### "My agent declared tools but never called them"

The model isn't tool-capable. Swap to `llama3.1:8b`, `qwen2.5:7b+`, or `mistral-nemo`. Models verified ❌ (will quietly ignore tools): `llama3:latest`, `llama3:70b`, "thinking"-style reasoners that emit `<think>` tokens.

### "Run sat at warming for 60 seconds"

First-load tax for big models. `llama3.1:8b` warms in ~5–10s on a modern Mac; `llama3.3` (~42 GB) can take 30s+ and may OOM smaller machines. The warming step times out gracefully — if it fails, you'll see the error in the `run.warming_models` event with `stage: completed`.

### "Ollama not reachable"

`./scripts/start.sh` aborts with this message if `OLLAMA_HOST` doesn't respond. Check:

```bash
ollama serve   # start the server
ollama list    # list installed models
curl http://localhost:11434/api/tags   # raw health check
```

If your shell has `OLLAMA_HOST=0.0.0.0` (a bind address, not a URL), the start script normalizes it. If you need to point at a remote: `OLLAMA_HOST=http://host:11434 ./scripts/start.sh`.

### "Two agents share a model and seem to run in series"

They are. A single Ollama model serves requests serially unless `OLLAMA_NUM_PARALLEL > 1` is set on the Ollama server. Either bump that env var or assign different models to parallel agents.

### "Port already in use"

```bash
API_PORT=8765 WEB_PORT=3030 ./scripts/start.sh
```

Or find and kill the existing process: `lsof -nP -iTCP:8000 -sTCP:LISTEN`.

### "I edited a workflow YAML but the UI shows the old version"

Refresh the page. The workflow library is read on each request, so a hard refresh always shows the disk state.

### "Run errored partway through"

Check the `run.error` event payload in the run timeline for the traceback. Most common causes:

- Tool name typo (`filesystem_writes` vs `filesystem_write`) — schema validates these on workflow load
- Conditional `when` expression references a missing key — falls through to `else`, but if `else` also misroutes, the run can loop until `maxSteps` triggers
- Network failure in `web_fetch` — currently surfaces as an error; the `onError: continue` agent option (default `stop`) lets the next agent see the error message instead of aborting

---

## 14. Where to look in the source

The architecture is small enough to read in an afternoon. Annotated map:

```
packages/flexi-core/src/flexi_core/
├── config/
│   ├── schemas.py      # Pydantic models — the YAML contract
│   ├── loader.py       # YAML parser + $ref resolution
│   └── validator.py    # workflow-level structural checks
├── graph/
│   ├── builder.py      # YAML → CompiledGraph (sub-graph per agent)
│   ├── routing.py      # safe expression evaluator for conditional edges
│   └── state.py        # FlexiState shape
├── llm/
│   ├── ollama.py       # ChatOllama factory
│   └── warmup.py       # pre-load Ollama models
├── runtime/
│   ├── engine.py       # run lifecycle, _warm_and_flip, _build_tool_ctx
│   ├── stream.py       # LangGraph events → FlexiEvent translator
│   ├── events.py       # FlexiEvent + EventKind enum
│   └── pubsub.py       # in-process event bus for the WebSocket
├── persistence/
│   └── db.py           # SQLite schema + _connect chokepoint
└── tools/
    ├── registry.py     # ToolContext, register_tool, resolve_tools
    └── builtin/
        ├── filesystem.py
        ├── shell.py
        └── web.py

packages/flexi-api/src/flexi_api/
├── main.py             # FastAPI app + lifespan
├── routers/
│   ├── runs.py         # POST /runs, lifecycle controls
│   ├── workflows.py    # CRUD on .workflow.yaml files
│   ├── agents.py       # CRUD on .agent.yaml files
│   ├── agentsets.py
│   ├── tools.py        # tool catalog
│   ├── mcp.py          # MCP server CRUD
│   └── stream.py       # WebSocket /ws/runs/{run_id}/events

apps/web/src/
├── app/
│   ├── workflows/[name]/page.tsx     # workflow detail
│   ├── runs/[runId]/page.tsx         # the cockpit
│   ├── runs/page.tsx                 # history
│   └── mcp/page.tsx
├── components/
│   ├── run-timeline.tsx              # turns + tool-call blocks
│   └── workflow-graph.tsx            # @xyflow/react DAG
└── lib/
    ├── api.ts                        # REST client + types
    └── ws.ts                         # WebSocket reducer
```

If you only read three files, read these:

1. `packages/flexi-core/src/flexi_core/runtime/engine.py` — the heart of the runtime
2. `packages/flexi-core/src/flexi_core/graph/builder.py` — how YAML becomes a LangGraph graph
3. `apps/web/src/lib/ws.ts` — how streamed events become UI state

---

## Quick reference card

```yaml
# Minimal workflow skeleton — copy this and adapt.
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: my-workflow
  description: One-line summary.
spec:
  agents:
    - name: my_agent
      model: { provider: ollama, name: llama3.1:8b }
      systemPrompt: |
        Multi-line prompt here.
      tools: []          # add tool names from /tools endpoint
      maxIterations: 8   # max ReAct loops per turn
      onError: stop      # or "continue"
  entry: my_agent
  edges: []              # static + conditional edges
  inputs:
    - { name: topic, type: string, required: true, description: "..." }
  limits:
    maxSteps: 30
    maxWallClockSeconds: 600
  humanInTheLoop:
    allowMessageInjection: true
  security:              # optional
    shell:
      additionalAllowlist: []
      timeoutSeconds: 20
```

Happy building. When you find rough edges or wish for features, open an issue or send a PR — the framework is small on purpose so contributions land fast.
