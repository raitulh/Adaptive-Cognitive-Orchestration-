from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)
    confirm_password: str | None = None
    accept_terms: bool = True


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False
    mfa_code: str | None = None


class UserOut(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    is_verified: bool
    mfa_enabled: bool = False
    model_config = ConfigDict(from_attributes=True)


class AuthOut(BaseModel):
    user: UserOut
    organization_id: str | None = None
    message: str
    verification_token: str | None = None


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    display_name: str | None = Field(default=None, max_length=160)
    timezone_name: str | None = Field(default=None, max_length=64)
    bio: str | None = Field(default=None, max_length=1000)


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    settings: dict[str, Any] | None = None


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str = Field(default="developer", pattern="^(owner|admin|developer|viewer)$")


class MemberRoleUpdate(BaseModel):
    role: str = Field(pattern="^(owner|admin|developer|viewer)$")


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    environment: str = Field(default="development", pattern="^(development|staging|production)$")


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    environment: str | None = Field(default=None, pattern="^(development|staging|production)$")


class ProjectSettingsUpdate(BaseModel):
    default_model_connection_id: str | None = None
    max_concurrency: int | None = Field(default=None, ge=1, le=256)
    budget_limit_usd: float | None = Field(default=None, gt=0)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    require_approval_high_risk: bool | None = None


class ConfigCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    role: str | None = Field(default=None, max_length=180)
    strategy: str | None = Field(
        default=None,
        pattern="^(adaptive|sequential|parallel|hierarchical|supervisor|collaborative|event_driven)$",
    )
    parent_orchestrator_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class ConfigUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: str | None = Field(default=None, max_length=180)
    strategy: str | None = Field(
        default=None,
        pattern="^(adaptive|sequential|parallel|hierarchical|supervisor|collaborative|event_driven)$",
    )
    parent_orchestrator_id: str | None = None
    config: dict[str, Any] | None = None


class AgentTestIn(BaseModel):
    input: str = Field(min_length=1, max_length=8000)
    context: str = Field(default="", max_length=4000)


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    definition: dict[str, Any] = Field(default_factory=dict)


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    definition: dict[str, Any] | None = None


class WorkflowExecuteIn(BaseModel):
    input: str = Field(default="", max_length=20000)


class ExecutionCreate(BaseModel):
    project_id: str
    orchestrator_id: str | None = None
    workflow_id: str | None = None
    input: str = Field(min_length=1, max_length=20000)


class ExecutionApproveIn(BaseModel):
    node_id: str
    approved: bool = True


class SDKExecutionCreate(BaseModel):
    orchestrator_id: str | None = None
    workflow_id: str | None = None
    input: str = Field(min_length=1, max_length=20000)


class ApiKeyCreate(BaseModel):
    project_id: str
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["executions:read", "executions:write"])
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class MemoryCreate(BaseModel):
    project_id: str | None = None
    agent_id: str | None = None
    scope: str = Field(default="default", max_length=160)
    memory_type: str = Field(
        default="episodic",
        pattern="^(short_term|long_term|episodic|semantic|procedural|project|agent|shared)$",
    )
    content: str = Field(min_length=1, max_length=20000)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    ttl_seconds: int | None = Field(default=None, ge=1)
    supersedes_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemorySearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    project_id: str | None = None
    scope: str | None = None
    memory_type: str | None = None
    agent_id: str | None = None
    limit: int = Field(default=10, ge=1, le=100)


class ToolCreate(BaseModel):
    project_id: str | None = None
    name: str = Field(min_length=2, max_length=120, pattern="^[a-zA-Z0-9_-]+$")
    description: str = Field(min_length=2, max_length=1000)
    kind: str = Field(default="http", pattern="^(http|json_transform|mcp|custom)$")
    version: str = Field(default="1.0.0", max_length=32)
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    output_schema: dict[str, Any] | None = None
    permission_scope: str = Field(default="tool:execute", max_length=80)
    requires_approval: bool = False
    config: dict[str, Any] = Field(default_factory=dict)


class ToolTestIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    permissions: list[str] = Field(default_factory=lambda: ["tool:execute", "network:http"])
    approved: bool = True


class ModelConnectionCreate(BaseModel):
    project_id: str | None = None
    name: str = Field(min_length=2, max_length=120)
    provider: str = Field(pattern="^(mock|openai|anthropic|gemini|ollama|openai_compatible)$")
    model: str = Field(min_length=1, max_length=160)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    is_default: bool = False
    config: dict[str, Any] = Field(default_factory=dict)


class ProviderTestIn(BaseModel):
    connection_id: str | None = None
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None


class EvaluationRunIn(BaseModel):
    project_id: str
    name: str = Field(min_length=2, max_length=160)
    baseline_strategy: str = Field(default="sequential")
    candidate_strategy: str = Field(default="adaptive")
    cases: list[dict[str, Any]] = Field(min_length=1, max_length=50)


class WebhookCreate(BaseModel):
    project_id: str | None = None
    url: str = Field(min_length=8, max_length=500)
    events: list[str] = Field(default_factory=lambda: ["execution.completed", "execution.failed"])
