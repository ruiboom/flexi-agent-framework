"""Pydantic schemas for the Flexi-Agent YAML config format.

The loader resolves all `$ref` directives before handing data to these schemas,
so the schemas themselves never see Refs — they always see fully-expanded specs.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---- Models ----------------------------------------------------------------


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["ollama"] = "ollama"
    name: str
    options: dict[str, Any] = Field(default_factory=dict)


# ---- Agents ----------------------------------------------------------------


class AgentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    systemPrompt: str = ""
    model: ModelSpec
    tools: list[str] = Field(default_factory=list)
    maxIterations: int = 8
    onError: Literal["stop", "continue"] = "stop"


class AgentSetMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    description: str | None = None


class AgentSetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agents: list[AgentSpec]


class AgentSetFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apiVersion: Literal["flexi/v1"] = "flexi/v1"
    kind: Literal["AgentSet"] = "AgentSet"
    metadata: AgentSetMetadata
    spec: AgentSetSpec


class AgentFile(BaseModel):
    """A standalone Agent definition (kind: Agent) that can be `$ref`'d."""

    model_config = ConfigDict(extra="forbid")

    apiVersion: Literal["flexi/v1"] = "flexi/v1"
    kind: Literal["Agent"] = "Agent"
    metadata: AgentSetMetadata
    spec: AgentSpec


# ---- Edges -----------------------------------------------------------------


class StaticEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    from_: str = Field(alias="from")
    to: str


class ConditionalSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    when: str
    then: str
    else_: str = Field(alias="else")


class ConditionalEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    from_: str = Field(alias="from")
    conditional: ConditionalSpec


Edge = StaticEdge | ConditionalEdge


# ---- Workflow --------------------------------------------------------------


class WorkflowInputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    type: Literal["string"] = "string"
    required: bool = True
    description: str | None = None
    default: Any = None


class WorkflowLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    maxSteps: int = 30
    maxWallClockSeconds: int = 600


class WorkflowHIL(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowMessageInjection: bool = True


class ShellSecuritySpec(BaseModel):
    """Per-workflow extensions to the shell tool's default safety posture."""

    model_config = ConfigDict(extra="forbid")

    additionalAllowlist: list[str] = Field(default_factory=list)
    timeoutSeconds: int = 20


class SecuritySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shell: ShellSecuritySpec | None = None


class WorkflowSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agents: list[AgentSpec] = Field(default_factory=list)
    agentSet: AgentSetSpec | None = None
    entry: str
    edges: list[Edge] = Field(default_factory=list)
    inputs: list[WorkflowInputSpec] = Field(default_factory=list)
    limits: WorkflowLimits = Field(default_factory=WorkflowLimits)
    humanInTheLoop: WorkflowHIL = Field(default_factory=WorkflowHIL)
    security: SecuritySpec | None = None

    @property
    def all_agents(self) -> list[AgentSpec]:
        """Merged inline + agentSet agents, deduplicated by name (last wins)."""
        out: dict[str, AgentSpec] = {}
        if self.agentSet is not None:
            for a in self.agentSet.agents:
                out[a.name] = a
        for a in self.agents:
            out[a.name] = a
        return list(out.values())

    @model_validator(mode="after")
    def _at_least_one_agent(self) -> "WorkflowSpec":
        if not self.all_agents:
            raise ValueError("workflow must define at least one agent (inline or via agentSet)")
        return self


class WorkflowMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    description: str | None = None


class WorkflowFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apiVersion: Literal["flexi/v1"] = "flexi/v1"
    kind: Literal["Workflow"] = "Workflow"
    metadata: WorkflowMetadata
    spec: WorkflowSpec
