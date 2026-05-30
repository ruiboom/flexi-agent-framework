# Flexi-Agent Framework

A general-purpose agentic framework. Local Ollama models. YAML-defined workflows. Web UI to launch, watch, and inject into runs.

> **Phase 2** ships: builtin tools (filesystem / shell / web), multi-agent topologies, conditional edges, `$ref` resolution + AgentSet libraries, and a live DAG mini-map in the UI. Phase 1 still works (single-agent workflows are unchanged).

## Stack

- **Engine:** Python 3.11+ / LangGraph / `AsyncSqliteSaver` checkpointer
- **LLMs:** local via Ollama (`langchain-ollama`)
- **API:** FastAPI + WebSockets (`/ws/runs/{id}/events`)
- **UI:** Next.js 16 (App Router) + Tailwind + `@xyflow/react` for the DAG mini-map
- **Storage:** one SQLite file at `data/flexi.db` (app tables + LangGraph checkpoints)

## Layout

```
packages/flexi-core/   # engine: schemas, graph builder, runtime, persistence, tools/
packages/flexi-api/    # FastAPI service
apps/web/              # Next.js UI
workflows/
├── agents/            # reusable Agent files
├── agentsets/         # reusable AgentSet libraries
└── examples/          # workflows that ship with the repo
data/                  # SQLite DB + per-run workspaces (gitignored)
scripts/dev.sh         # run API + UI together
```

## Quickstart

```bash
# 1. Install Python deps (workspace)
uv sync

# 2. Pull at least one model
ollama pull llama3:latest          # for non-tool workflows (hello-world, planner-writer)
ollama pull llama3.1:8b            # for tool-using workflows (file-saver)

# 3. Run API + UI
./scripts/dev.sh
# port 8000 already taken? set API_PORT=8765 ./scripts/dev.sh
```

Open <http://localhost:3000>.

## Shipped examples

| Workflow | Demonstrates | Model required |
|---|---|---|
| `hello-world` | Single agent, no tools | any chat model |
| `planner-writer` | Multi-agent linear pipeline, AgentSet via `$ref` | any chat model |
| `file-saver` | Single agent that calls a `filesystem_write` tool | tool-capable model (llama3.1+, qwen2.5+, mistral 0.3+) |

## YAML schema

### Single-agent (Phase 1, still works)

```yaml
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: hello-world
spec:
  agents:
    - name: greeter
      model: { provider: ollama, name: llama3:latest, options: { temperature: 0.6 } }
      systemPrompt: "You are concise."
  entry: greeter
  inputs:
    - { name: question, type: string, required: true }
```

### Multi-agent + AgentSet via `$ref` (Phase 2)

```yaml
# workflows/agents/planner.agent.yaml
apiVersion: flexi/v1
kind: Agent
metadata: { name: planner }
spec:
  name: planner
  model: { provider: ollama, name: llama3:latest }
  systemPrompt: "Outline in 3 bullets."

# workflows/agentsets/writer-team.agentset.yaml
apiVersion: flexi/v1
kind: AgentSet
metadata: { name: writer-team }
spec:
  agents:
    - $ref: ../agents/planner.agent.yaml
    - $ref: ../agents/writer.agent.yaml

# workflows/examples/planner-writer.workflow.yaml
apiVersion: flexi/v1
kind: Workflow
metadata: { name: planner-writer }
spec:
  agentSet: { $ref: ../agentsets/writer-team.agentset.yaml }
  entry: planner
  edges:
    - { from: planner, to: writer }
  inputs:
    - { name: topic, type: string, required: true }
```

### Tools

```yaml
agents:
  - name: librarian
    model: { provider: ollama, name: llama3.1:8b }
    systemPrompt: "Save the answer to disk."
    tools:
      - filesystem_write
      - filesystem_list
```

Available builtin tools (Phase 2): `filesystem_read`, `filesystem_write`, `filesystem_list`, `shell_run` (allowlisted), `web_search`, `web_fetch`. Each agent's filesystem operations are sandboxed to `data/workspaces/{run_id}`.

### Conditional edges

```yaml
edges:
  - { from: planner, to: writer }
  - { from: writer, to: critic }
  - from: critic
    conditional:
      when: 'get("scratchpad.critic.verdict") == "approved"'
      then: __end__
      else: writer
```

The expression runs in a sandboxed `simpleeval` evaluator with access to:
- `state` — read-only view of `FlexiState` (dot or bracket access)
- `get(path, default=None)` — dotted-path getter, e.g. `get("scratchpad.critic.verdict")`
- `len`, `any`, `all`, `True`/`False`/`None`

If the expression raises, the edge falls through to `else`.

## Event taxonomy

The WebSocket stream emits these kinds:

```
run.{started, completed, error, cancelled}
agent.{entered, exited, thinking, message}
tool.call.{started, completed, error}
state.updated
human.message.injected
```

Each event carries `agent` (the OUTER agent in scope, derived from LangGraph's `checkpoint_ns`) so the UI can attribute streamed tokens, tool calls, and state diffs to the right agent even when they originate from a nested sub-graph.

## Tool-capable models

A model needs OpenAI-style native tool calling for `tools:` to actually fire. Verified-good options on Ollama:

- ✅ `llama3.1:8b` (5 GB) — small, recommended for the file-saver example
- ✅ `llama3.3:latest` (42 GB) — large but capable; OOMs on smaller machines
- ✅ `qwen2.5:7b` and up — tool-capable
- ✅ `mistral-nemo` and `mistral:7b-instruct-v0.3` — tool-capable
- ❌ `llama3:latest` and `llama3:70b` — no native tool calling
- ❌ Reasoning models that emit `<think>` tokens but ignore tool definitions

If your agent declares tools but never invokes them in a run, swap to one of the ✅ models.

## Concurrency & performance

A single Ollama model serves requests **serially** unless the Ollama server is launched with `OLLAMA_NUM_PARALLEL > 1`. That means a multi-agent workflow whose agents share one model name will queue at the LLM tier — the framework can fan out, the model can't.

Two ways around it:

- Set `OLLAMA_NUM_PARALLEL=4` (or higher) in the environment that launches `ollama serve`. Each parallel slot pins memory, so size to your machine.
- Give heavy parallel agents distinct model names via per-agent override — the YAML schema already supports this:

  ```yaml
  agents:
    - name: planner
      model: { provider: ollama, name: llama3.1:8b }
    - name: writer
      model: { provider: ollama, name: qwen2.5:7b }
  ```

  Each model name is a separate Ollama process, so they don't contend.

### Cold-start latency

The first call to any model costs 10–30s while Ollama loads weights. The engine warms every unique model at run start (and again on resume after a long pause), reflected as a `warming` run status and a `run.warming_models` event with `stage: started` / `stage: completed`. Failures during warming are reported but non-fatal — the first real agent call will surface a clearer error if the model is truly broken.

### Recovery semantics

LangGraph's `AsyncSqliteSaver` checkpoints **between supersteps**, not within a node. Concretely: each agent node executes, finishes, then a checkpoint is written. If the API process crashes mid-node — during an LLM call or a tool call — that node's in-flight work is lost. On resume, the run picks up at the **last completed checkpoint** and re-executes the failed node from its starting state. This is acceptable for v1; longer-running tool calls (downloads, builds) will repeat after a crash.

## Safety

Every run lives in its own sandbox at `data/workspaces/{run_id}`. **No VM, no container** — the safety boundary is process-level only.

- **Filesystem tool:** all paths are normalized and jailed to the workspace dir; path traversal (`../escape.txt`) is rejected at the tool layer.
- **Shell tool:** deny-all by default. The default allowlist is read-only utilities (`ls, cat, head, tail, wc, grep, find, echo, pwd, stat, file, tree, sort, uniq, diff`). Any other command is refused without execution. Shell commands run inside the workspace dir with a 20s default timeout and 50 KB output cap.
- **Per-workflow opt-in:** a workflow can extend the shell allowlist and timeout via:

  ```yaml
  spec:
    security:
      shell:
        additionalAllowlist: [npm, git, pytest]
        timeoutSeconds: 120
  ```

  This is allowlist-extension only — there is no unrestricted "danger mode." Workflows that opt into extensions render a ⚠ badge in the UI so anyone running them sees the elevated capability.

If you intend to run untrusted workflows, host the API inside a container or VM. The in-process sandbox is for trusted-author workflows on a single-user machine.

## Configuration

| var | default | meaning |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server URL |
| `DEFAULT_MODEL` | `llama3.1:8b-instruct` | suggested default (overridable per agent) |
| `DB_PATH` | `./data/flexi.db` | SQLite file (app tables + LangGraph checkpoints) |
| `WORKSPACE_DIR` | `./data/workspaces` | per-run filesystem sandbox root |
| `WORKFLOWS_DIR` | `./workflows` | YAML discovery root |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | FastAPI bind |
| `WEB_PORT` | `3000` | Next.js dev port |

## Critical files

- [packages/flexi-core/src/flexi_core/graph/builder.py](packages/flexi-core/src/flexi_core/graph/builder.py) — YAML → CompiledGraph compiler (sub-graph per agent, ToolNode wiring, edges)
- [packages/flexi-core/src/flexi_core/graph/routing.py](packages/flexi-core/src/flexi_core/graph/routing.py) — safe expression evaluator for conditional edges
- [packages/flexi-core/src/flexi_core/config/schemas.py](packages/flexi-core/src/flexi_core/config/schemas.py) — Pydantic schemas (the YAML contract)
- [packages/flexi-core/src/flexi_core/config/loader.py](packages/flexi-core/src/flexi_core/config/loader.py) — `$ref` resolver
- [packages/flexi-core/src/flexi_core/runtime/engine.py](packages/flexi-core/src/flexi_core/runtime/engine.py) — run lifecycle (start/stop/inject) + checkpointer
- [packages/flexi-core/src/flexi_core/runtime/stream.py](packages/flexi-core/src/flexi_core/runtime/stream.py) — LangGraph events → FlexiEvent translator (resolves outer agent via `checkpoint_ns`)
- [packages/flexi-core/src/flexi_core/tools/](packages/flexi-core/src/flexi_core/tools/) — tool registry and builtins
- [apps/web/src/components/run-timeline.tsx](apps/web/src/components/run-timeline.tsx) — live timeline with tool-call blocks
- [apps/web/src/components/workflow-graph.tsx](apps/web/src/components/workflow-graph.tsx) — DAG mini-map
- [apps/web/src/lib/ws.ts](apps/web/src/lib/ws.ts) — WebSocket reducer (turns + tool calls)

## Tests

```bash
uv run pytest tests/core
```

14 tests covering: schemas, persistence, `$ref` resolution, conditional routing, tool registry sandboxing, and a fake-LLM tool loop end-to-end (verifies the full graph + ToolNode + translator path without needing a real tool-capable model).

## What's next (Phase 3+)

- Pause / Resume / Stop API + UI controls
- Run history page with replay mode
- WS reconnect-with-replay (`?since={last_event_id}`)
- Checkpoint listing + fork-from-checkpoint

### Intentionally deferred

- **Visual graph editor.** v1 ships YAML + read-only auto-rendered DAG. A drag-and-drop editor is deferred to v3+ to avoid over-investing in UI before the YAML model stabilizes.
- **Multi-user / auth.** The DB schema reserves a nullable `runs.user_id` column so a future auth layer doesn't require a data migration, but no auth, no users table, no per-user filtering today.
- **Postgres backend.** `persistence/db.py` keeps a single `_connect()` chokepoint so swapping `aiosqlite` for `asyncpg` is a focused change. Ship SQLite + WAL until ~10 concurrent runs is no longer enough.

## License

TBD.
