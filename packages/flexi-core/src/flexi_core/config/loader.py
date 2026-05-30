"""YAML loaders for workflow files, including $ref resolution.

`$ref` is resolved recursively at load time. Each ref points at another YAML
file (relative to the containing file). The referenced file's `spec:` is the
substituted value:
  - kind=Agent     -> spec is an AgentSpec dict, suitable for an `agents` list element
  - kind=AgentSet  -> spec is an AgentSetSpec dict, suitable for the `agentSet` field
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from flexi_core.config.schemas import AgentFile, AgentSetFile, WorkflowFile  # noqa: F401

_yaml = YAML(typ="safe")
_yaml_rt = YAML(typ="rt")


def _yaml_load_path(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return _yaml.load(f)


def _resolve_refs(node: Any, base_dir: Path) -> Any:
    if isinstance(node, dict):
        # Treat a dict that has only the `$ref` key (and maybe nothing else) as a ref.
        if "$ref" in node and len(node) == 1:
            target = (base_dir / node["$ref"]).resolve()
            sub = _yaml_load_path(target)
            sub = _resolve_refs(sub, target.parent)
            return _spec_of(sub, str(target))
        return {k: _resolve_refs(v, base_dir) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_refs(x, base_dir) for x in node]
    return node


def _spec_of(loaded: Any, source: str) -> Any:
    """For an Agent or AgentSet file, return its `spec` dict as the substituted value."""
    if isinstance(loaded, dict):
        kind = loaded.get("kind")
        spec = loaded.get("spec")
        if kind in ("Agent", "AgentSet") and isinstance(spec, dict):
            return spec
        # Otherwise return as-is — caller may have $ref'd raw structured data.
    return loaded


def load_workflow_file(path: str | Path) -> WorkflowFile:
    """Load a workflow YAML file with all $refs resolved."""
    p = Path(path)
    raw = _yaml_load_path(p)
    resolved = _resolve_refs(raw, p.parent)
    return WorkflowFile.model_validate(resolved)


def parse_workflow_yaml(text: str, base_dir: str | Path | None = None) -> WorkflowFile:
    """Parse YAML text. If `base_dir` is given, $refs are resolved relative to it."""
    raw = _yaml.load(text)
    if base_dir is not None:
        raw = _resolve_refs(raw, Path(base_dir))
    return WorkflowFile.model_validate(raw)


def load_agent_file(path: str | Path) -> AgentFile:
    p = Path(path)
    raw = _yaml_load_path(p)
    resolved = _resolve_refs(raw, p.parent)
    return AgentFile.model_validate(resolved)


def load_agentset_file(path: str | Path) -> AgentSetFile:
    p = Path(path)
    raw = _yaml_load_path(p)
    resolved = _resolve_refs(raw, p.parent)
    return AgentSetFile.model_validate(resolved)


def save_workflow_file(path: str | Path, workflow: WorkflowFile) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        _yaml_rt.dump(workflow.model_dump(mode="python", by_alias=True), f)


def serialize_workflow_yaml(workflow: WorkflowFile) -> str:
    import io

    buf = io.StringIO()
    _yaml_rt.dump(workflow.model_dump(mode="python", by_alias=True), buf)
    return buf.getvalue()


def discover_workflows(workflows_dir: str | Path) -> list[Path]:
    """Find every *.workflow.yaml or .yml under workflows_dir (recursively)."""
    workflows_dir = Path(workflows_dir)
    if not workflows_dir.exists():
        return []
    paths: list[Path] = []
    for pattern in ("*.workflow.yaml", "*.workflow.yml"):
        paths.extend(workflows_dir.rglob(pattern))
    # Be lenient: also discover plain *.yaml files at the root and /examples,
    # but only if they parse as workflows.
    for pattern in ("*.yaml", "*.yml"):
        for p in workflows_dir.rglob(pattern):
            if p.name.endswith(".agent.yaml") or p.name.endswith(".agentset.yaml"):
                continue
            if p.name.endswith(".agent.yml") or p.name.endswith(".agentset.yml"):
                continue
            paths.append(p)

    seen: set[Path] = set()
    unique: list[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(p)
    return sorted(unique)


def discover_agents(workflows_dir: str | Path) -> list[Path]:
    """Find every *.agent.yaml file."""
    workflows_dir = Path(workflows_dir)
    if not workflows_dir.exists():
        return []
    paths: list[Path] = []
    for pattern in ("*.agent.yaml", "*.agent.yml"):
        paths.extend(workflows_dir.rglob(pattern))
    return sorted(set(paths))


def discover_agentsets(workflows_dir: str | Path) -> list[Path]:
    """Find every *.agentset.yaml file."""
    workflows_dir = Path(workflows_dir)
    if not workflows_dir.exists():
        return []
    paths: list[Path] = []
    for pattern in ("*.agentset.yaml", "*.agentset.yml"):
        paths.extend(workflows_dir.rglob(pattern))
    return sorted(set(paths))


def save_agent_file(path: str | Path, agent_file) -> None:
    """Persist an AgentFile to YAML."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        _yaml_rt.dump(agent_file.model_dump(mode="python", by_alias=True), f)


def save_agentset_file(path: str | Path, agentset_file) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        _yaml_rt.dump(agentset_file.model_dump(mode="python", by_alias=True), f)


def parse_agent_yaml(text: str) -> "AgentFile":
    raw = _yaml.load(text)
    return AgentFile.model_validate(raw)


def parse_agentset_yaml(text: str, base_dir: str | Path | None = None) -> "AgentSetFile":
    raw = _yaml.load(text)
    if base_dir is not None:
        raw = _resolve_refs(raw, Path(base_dir))
    return AgentSetFile.model_validate(raw)


# ---- Reference walking (for delete-safety checks) -------------------------


def find_refs_in_yaml(yaml_path: str | Path) -> list[Path]:
    """Return all `$ref`-resolved absolute paths used by a YAML file (one level)."""
    p = Path(yaml_path)
    raw = _yaml_load_path(p)
    base = p.parent
    refs: list[Path] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if list(node.keys()) == ["$ref"] and isinstance(node["$ref"], str):
                refs.append((base / node["$ref"]).resolve())
                return
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for x in node:
                walk(x)

    walk(raw)
    return refs


def find_workflow_refs_to(target: str | Path, workflows_dir: str | Path) -> list[Path]:
    """Workflows that have a direct $ref to the given file."""
    target_abs = Path(target).resolve()
    out: list[Path] = []
    for wf in discover_workflows(workflows_dir):
        try:
            if target_abs in find_refs_in_yaml(wf):
                out.append(wf)
        except Exception:  # noqa: BLE001
            continue
    return sorted(set(out))


def find_agentset_refs_to(target: str | Path, workflows_dir: str | Path) -> list[Path]:
    """AgentSet files that have a direct $ref to the given file."""
    target_abs = Path(target).resolve()
    out: list[Path] = []
    for path in discover_agentsets(workflows_dir):
        try:
            if target_abs in find_refs_in_yaml(path):
                out.append(path)
        except Exception:  # noqa: BLE001
            continue
    return sorted(set(out))


def extract_agents_meta(raw_workflow: Any) -> list[dict[str, Any]]:
    """For a raw (unresolved) workflow dict, classify each entry of spec.agents."""
    spec = raw_workflow.get("spec") or {} if isinstance(raw_workflow, dict) else {}
    agents = spec.get("agents") or []
    out: list[dict[str, Any]] = []
    for a in agents:
        if isinstance(a, dict) and list(a.keys()) == ["$ref"]:
            out.append({"kind": "ref", "ref": a["$ref"]})
        elif isinstance(a, dict) and "name" in a:
            out.append({"kind": "inline", "name": a["name"]})
        else:
            out.append({"kind": "inline", "name": "(unknown)"})
    return out


def load_workflow_raw(path: str | Path) -> Any:
    """Return the workflow's raw dict with $refs INTACT (not resolved)."""
    return _yaml_load_path(Path(path))
