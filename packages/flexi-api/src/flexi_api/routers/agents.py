"""CRUD endpoints for reusable Agent files (workflows/agents/*.agent.yaml)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from flexi_core.config import (
    AgentFile,
    discover_agents,
    discover_agentsets,
    find_agentset_refs_to,
    find_workflow_refs_to,
    load_agent_file,
    parse_agent_yaml,
    save_agent_file,
)
from flexi_core.config.loader import (
    parse_agentset_yaml,
)

from flexi_api.deps import get_settings_dep
from flexi_api.settings import Settings

router = APIRouter()


class AgentSummary(BaseModel):
    name: str
    description: str | None = None
    model: str
    tool_count: int = 0
    path: str


class AgentDetail(AgentSummary):
    yaml: str
    parsed: AgentFile


class AgentWriteBody(BaseModel):
    yaml: str


class ReferencesOut(BaseModel):
    workflows: list[str] = Field(default_factory=list)
    agentsets: list[str] = Field(default_factory=list)


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-").lower()


def _agent_path(name: str, settings: Settings) -> Path:
    return settings.WORKFLOWS_DIR / "agents" / f"{_slug(name)}.agent.yaml"


def _summary(path: Path, file: AgentFile) -> AgentSummary:
    return AgentSummary(
        name=file.spec.name,
        description=file.spec.description or file.metadata.description,
        model=f"{file.spec.model.provider}:{file.spec.model.name}",
        tool_count=len(file.spec.tools),
        path=str(path),
    )


def _find_agent_path(name: str, settings: Settings) -> tuple[Path, AgentFile] | None:
    for p in discover_agents(settings.WORKFLOWS_DIR):
        try:
            f = load_agent_file(p)
        except Exception:
            continue
        if f.spec.name == name or f.metadata.name == name:
            return p, f
    return None


def _find_agentset_path(name: str, settings: Settings) -> Path | None:
    """Find an agentset file by metadata.name."""
    for p in discover_agentsets(settings.WORKFLOWS_DIR):
        try:
            text = p.read_text(encoding="utf-8")
            f = parse_agentset_yaml(text)
        except Exception:
            continue
        if f.metadata.name == name:
            return p
    return None


@router.get("/agents", response_model=list[AgentSummary])
async def list_agents(settings: Settings = Depends(get_settings_dep)):
    out: list[AgentSummary] = []
    for p in discover_agents(settings.WORKFLOWS_DIR):
        try:
            f = load_agent_file(p)
        except Exception:
            continue
        out.append(_summary(p, f))
    return out


@router.get("/agents/{name}", response_model=AgentDetail)
async def get_agent(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find_agent_path(name, settings)
    if not found:
        raise HTTPException(404, f"agent '{name}' not found")
    path, file = found
    return AgentDetail(
        **_summary(path, file).model_dump(),
        yaml=path.read_text(encoding="utf-8"),
        parsed=file,
    )


@router.post("/agents", response_model=AgentDetail, status_code=201)
async def create_agent(body: AgentWriteBody, settings: Settings = Depends(get_settings_dep)):
    try:
        af = parse_agent_yaml(body.yaml)
    except Exception as e:
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    if _find_agent_path(af.spec.name, settings):
        raise HTTPException(409, f"agent '{af.spec.name}' already exists")
    target = _agent_path(af.spec.name, settings)
    save_agent_file(target, af)
    return AgentDetail(
        **_summary(target, af).model_dump(),
        yaml=target.read_text(encoding="utf-8"),
        parsed=af,
    )


@router.put("/agents/{name}", response_model=AgentDetail)
async def update_agent(
    name: str,
    body: AgentWriteBody,
    settings: Settings = Depends(get_settings_dep),
):
    found = _find_agent_path(name, settings)
    if not found:
        raise HTTPException(404, f"agent '{name}' not found")
    path, _ = found
    try:
        af = parse_agent_yaml(body.yaml)
    except Exception as e:
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    if af.spec.name != name:
        raise HTTPException(400, f"renaming via PUT is not supported (was '{name}', got '{af.spec.name}')")
    save_agent_file(path, af)
    return AgentDetail(
        **_summary(path, af).model_dump(),
        yaml=path.read_text(encoding="utf-8"),
        parsed=af,
    )


@router.get("/agents/{name}/references", response_model=ReferencesOut)
async def get_references(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find_agent_path(name, settings)
    if not found:
        raise HTTPException(404, f"agent '{name}' not found")
    path, _ = found
    workflows = [
        wf.stem.replace(".workflow", "")
        for wf in find_workflow_refs_to(path, settings.WORKFLOWS_DIR)
    ]
    # Resolve agentset names by loading each
    agentsets = []
    for asp in find_agentset_refs_to(path, settings.WORKFLOWS_DIR):
        try:
            text = asp.read_text(encoding="utf-8")
            f = parse_agentset_yaml(text)
            agentsets.append(f.metadata.name)
        except Exception:
            agentsets.append(asp.stem.replace(".agentset", ""))
    return ReferencesOut(workflows=sorted(set(workflows)), agentsets=sorted(set(agentsets)))


@router.delete("/agents/{name}", status_code=204)
async def delete_agent(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find_agent_path(name, settings)
    if not found:
        raise HTTPException(404, f"agent '{name}' not found")
    path, _ = found

    wf_refs = find_workflow_refs_to(path, settings.WORKFLOWS_DIR)
    as_refs = find_agentset_refs_to(path, settings.WORKFLOWS_DIR)
    if wf_refs or as_refs:
        # Surface what blocks the delete.
        wf_names = []
        for wf in wf_refs:
            try:
                from flexi_core.config import load_workflow_file

                wf_names.append(load_workflow_file(wf).metadata.name)
            except Exception:
                wf_names.append(wf.stem.replace(".workflow", ""))
        as_names = []
        for asp in as_refs:
            try:
                f = parse_agentset_yaml(asp.read_text(encoding="utf-8"))
                as_names.append(f.metadata.name)
            except Exception:
                as_names.append(asp.stem.replace(".agentset", ""))
        raise HTTPException(
            409,
            {
                "detail": f"agent '{name}' is referenced by other configs; remove those references first",
                "workflows": sorted(set(wf_names)),
                "agentsets": sorted(set(as_names)),
            },
        )

    path.unlink()
    return None
