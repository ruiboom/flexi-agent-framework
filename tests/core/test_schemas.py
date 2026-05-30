from pathlib import Path

from flexi_core.config import load_workflow_file, validate_workflow
from flexi_core.config.loader import parse_workflow_yaml, serialize_workflow_yaml


def test_hello_world_loads_and_validates():
    repo_root = Path(__file__).resolve().parents[2]
    wf = load_workflow_file(repo_root / "workflows" / "examples" / "hello-world.workflow.yaml")
    assert wf.metadata.name == "hello-world"
    assert wf.spec.entry == "greeter"
    assert wf.spec.agents[0].name == "greeter"
    assert wf.spec.agents[0].model.provider == "ollama"
    assert validate_workflow(wf) == []


def test_validator_catches_missing_entry():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: bad
spec:
  agents:
    - name: a1
      model: { provider: ollama, name: llama3:latest }
  entry: nope
  inputs: []
"""
    wf = parse_workflow_yaml(yaml_text)
    issues = validate_workflow(wf)
    assert any("entry" in i for i in issues)


def test_yaml_round_trip_preserves_shape():
    repo_root = Path(__file__).resolve().parents[2]
    wf = load_workflow_file(repo_root / "workflows" / "examples" / "hello-world.workflow.yaml")
    text = serialize_workflow_yaml(wf)
    wf2 = parse_workflow_yaml(text)
    assert wf2.metadata.name == wf.metadata.name
    assert wf2.spec.entry == wf.spec.entry
    assert len(wf2.spec.agents) == len(wf.spec.agents)


def test_security_shell_block_parses():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata:
  name: extended-shell
spec:
  agents:
    - name: a1
      model: { provider: ollama, name: llama3:latest }
      tools: [shell_run]
  entry: a1
  security:
    shell:
      additionalAllowlist: [npm, git]
      timeoutSeconds: 90
"""
    wf = parse_workflow_yaml(yaml_text)
    assert wf.spec.security is not None
    assert wf.spec.security.shell is not None
    assert wf.spec.security.shell.additionalAllowlist == ["npm", "git"]
    assert wf.spec.security.shell.timeoutSeconds == 90


def test_security_block_optional():
    repo_root = Path(__file__).resolve().parents[2]
    wf = load_workflow_file(repo_root / "workflows" / "examples" / "hello-world.workflow.yaml")
    assert wf.spec.security is None
