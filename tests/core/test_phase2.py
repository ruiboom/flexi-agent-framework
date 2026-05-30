from __future__ import annotations

from pathlib import Path

import pytest

from flexi_core.config import load_workflow_file, parse_workflow_yaml, validate_workflow
from flexi_core.config.loader import _resolve_refs
from flexi_core.graph.routing import make_router
from flexi_core.config.schemas import ConditionalSpec
from flexi_core.tools import ToolContext, resolve_tools


def test_static_and_conditional_edges_parse():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: pipeline }
spec:
  agents:
    - name: a
      model: { provider: ollama, name: llama3:latest }
    - name: b
      model: { provider: ollama, name: llama3:latest }
    - name: c
      model: { provider: ollama, name: llama3:latest }
  entry: a
  edges:
    - { from: a, to: b }
    - from: b
      conditional:
        when: 'get("scratchpad.b.verdict") == "ok"'
        then: __end__
        else: c
    - { from: c, to: a }
"""
    wf = parse_workflow_yaml(yaml_text)
    assert validate_workflow(wf) == []
    assert len(wf.spec.edges) == 3


def test_validator_catches_bad_targets():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: bad }
spec:
  agents:
    - name: a
      model: { provider: ollama, name: llama3:latest }
  entry: a
  edges:
    - { from: a, to: nope }
"""
    wf = parse_workflow_yaml(yaml_text)
    issues = validate_workflow(wf)
    assert any("nope" in i for i in issues)


def test_ref_resolver_substitutes_agent_specs(tmp_path: Path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "alpha.agent.yaml").write_text(
        """
apiVersion: flexi/v1
kind: Agent
metadata: { name: alpha }
spec:
  name: alpha
  model: { provider: ollama, name: llama3:latest }
  systemPrompt: "I am alpha."
"""
    )
    (tmp_path / "team.workflow.yaml").write_text(
        """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: team }
spec:
  agents:
    - $ref: ./agents/alpha.agent.yaml
    - name: beta
      model: { provider: ollama, name: llama3:latest }
  entry: alpha
  edges:
    - { from: alpha, to: beta }
"""
    )
    wf = load_workflow_file(tmp_path / "team.workflow.yaml")
    names = [a.name for a in wf.spec.all_agents]
    assert names == ["alpha", "beta"]
    assert wf.spec.all_agents[0].systemPrompt == "I am alpha."


def test_ref_resolver_loads_agentset(tmp_path: Path):
    (tmp_path / "team.agentset.yaml").write_text(
        """
apiVersion: flexi/v1
kind: AgentSet
metadata: { name: team }
spec:
  agents:
    - name: x
      model: { provider: ollama, name: llama3:latest }
    - name: y
      model: { provider: ollama, name: llama3:latest }
"""
    )
    (tmp_path / "wf.workflow.yaml").write_text(
        """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: w }
spec:
  agentSet: { $ref: ./team.agentset.yaml }
  entry: x
  edges:
    - { from: x, to: y }
"""
    )
    wf = load_workflow_file(tmp_path / "wf.workflow.yaml")
    names = [a.name for a in wf.spec.all_agents]
    assert names == ["x", "y"]


def test_conditional_router_evaluates_state():
    cond = ConditionalSpec(
        when='get("scratchpad.critic.verdict") == "approved"',
        then="done",
        else_="redo",
    )
    router = make_router(cond)
    assert router({"scratchpad": {"critic": {"verdict": "approved"}}}) == "done"
    assert router({"scratchpad": {"critic": {"verdict": "rejected"}}}) == "redo"
    assert router({}) == "redo"


def test_conditional_router_handles_attr_access():
    cond = ConditionalSpec(
        when='state.iteration > 3',
        then="end",
        else_="loop",
    )
    router = make_router(cond)
    assert router({"iteration": 5}) == "end"
    assert router({"iteration": 1}) == "loop"


def test_tool_registry_rejects_unknown(tmp_path: Path):
    ctx = ToolContext(run_id="r", workspace_dir=tmp_path)
    with pytest.raises(ValueError):
        resolve_tools(["nope_tool"], ctx)


def test_tool_filesystem_sandbox(tmp_path: Path):
    ws = tmp_path / "ws"
    ctx = ToolContext(run_id="r", workspace_dir=ws)
    tools = {t.name: t for t in resolve_tools(["filesystem_read", "filesystem_write"], ctx)}
    assert tools["filesystem_write"].invoke({"path": "hello.txt", "content": "hi"}) == "wrote 2 chars to hello.txt"
    assert tools["filesystem_read"].invoke({"path": "hello.txt"}) == "hi"

    # Path traversal must be rejected.
    with pytest.raises(ValueError):
        tools["filesystem_write"].invoke({"path": "../escape.txt", "content": "boom"})


def test_shell_default_allowlist_rejects_extras(tmp_path: Path):
    import asyncio

    ws = tmp_path / "ws"
    ctx = ToolContext(run_id="r", workspace_dir=ws)
    (tool,) = resolve_tools(["shell_run"], ctx)
    # echo is on the default allowlist
    assert "hi" in asyncio.run(tool.ainvoke({"command": "echo hi"}))
    # python is not — must be rejected without executing
    out = asyncio.run(tool.ainvoke({"command": "python --version"}))
    assert "refusing to run 'python'" in out
    assert "not in allowlist" in out


def test_shell_workflow_allowlist_extension(tmp_path: Path):
    import asyncio

    ws = tmp_path / "ws"
    ctx = ToolContext(
        run_id="r",
        workspace_dir=ws,
        shell_allowlist=frozenset({"python"}),
    )
    (tool,) = resolve_tools(["shell_run"], ctx)
    out = asyncio.run(tool.ainvoke({"command": "python --version"}))
    # Either Python is installed and we get its version, or the binary lookup
    # fails — either way, the allowlist gate should NOT have rejected it.
    assert "refusing to run" not in out
