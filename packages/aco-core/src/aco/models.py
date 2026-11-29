from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExecutionStatus(StrEnum):
    CREATED = "created"
    PENDING = "pending"
    PLANNING = "planning"
    VALIDATED = "validated"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    RETRYING = "retrying"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class TaskStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    CLAIMED = "claimed"
    RUNNING = "running"
    WAITING = "waiting"
    WAITING_APPROVAL = "waiting_approval"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class MemoryKind(StrEnum):
    WORKING = "working"
    SHORT_TERM = "short_term"
    LONG_TERM = "long_term"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    PROJECT = "project"
    AGENT = "agent"
    SHARED = "shared"
    STRATEGY = "strategy"
    EXECUTION_HISTORY = "execution_history"


class FailureCategory(StrEnum):
    TRANSIENT_NETWORK = "transient_network"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    VALIDATION_ERROR = "validation_error"
    PERMISSION_DENIED = "permission_denied"
    WORKER_LOST = "worker_lost"
    APPROVAL_REJECTED = "approval_rejected"
    PERMANENT_ERROR = "permanent_error"


class Policy(BaseModel):
    """Runtime execution, resource, and safety policy."""

    model_config = ConfigDict(extra="forbid")

    name: str = "default-policy"
    max_concurrency: int = Field(default=8, ge=1, le=256)
    max_retries: int = Field(default=2, ge=0, le=10)
    timeout_seconds: float = Field(default=300.0, gt=0, le=86400)
    max_hierarchy_depth: int = Field(default=4, ge=1, le=16)
    max_graph_nodes: int = Field(default=128, ge=1, le=2048)
    require_human_approval_for_high_risk: bool = True
    require_approval_for_policy_promotion: bool = True
    allowed_strategies: list[str] = Field(
        default_factory=lambda: [
            "sequential",
            "parallel",
            "supervisor",
            "collaborative",
            "hierarchical",
            "event_driven",
            "reviewer_loop",
        ]
    )
    fallback_strategy: str = "sequential"
    budget_max_tokens: int | None = Field(default=None, ge=1)
    budget_max_cost_usd: float | None = Field(default=None, gt=0)


class ProviderPricing(BaseModel):
    input_per_1m_usd: float = Field(ge=0)
    output_per_1m_usd: float = Field(ge=0)


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    role: str = "General assistant"
    instructions: str = "Complete the assigned task accurately and concisely."
    provider: str = "mock"
    model: str = "mock-model"
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tool_calls: int = Field(default=5, ge=0, le=32)
    allowed_tools: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=lambda: ["tool:execute"])
    timeout_seconds: float = Field(default=60.0, gt=0, le=3600)
    max_retries: int = Field(default=1, ge=0, le=5)
    memory_enabled: bool = True
    output_schema: dict[str, Any] | None = None


class ToolCall(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMMessage(BaseModel):
    role: str
    content: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] | None = None


class LLMResponse(BaseModel):
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    provider_request_id: str | None = None
    model: str | None = None


class AgentResult(BaseModel):
    agent_id: str
    agent_name: str
    output: str
    structured_output: dict[str, Any] | None = None
    tool_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    attempts: int = 1
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime = Field(default_factory=utcnow)


class EdgeCondition(BaseModel):
    source_node_id: str
    target_node_id: str
    operator: Literal["always", "contains", "equals", "not_empty", "on_failure"] = "always"
    value: str = ""


class TaskNode(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    description: str
    agent_id: str = ""
    node_type: Literal["agent", "orchestrator", "tool", "condition", "human_approval"] = "agent"
    orchestrator_id: str | None = None
    tool_name: str | None = None
    tool_arguments: dict[str, Any] = Field(default_factory=dict)
    condition_expr: str | None = None
    depends_on: list[str] = Field(default_factory=list)
    priority: int = Field(default=0, ge=-100, le=100)
    timeout_seconds: float = Field(default=120, gt=0)
    max_retries: int = Field(default=0, ge=0, le=10)
    idempotency_key: str | None = None
    output_schema: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


Task = TaskNode


class Workflow(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    version: int = 1
    nodes: list[TaskNode] = Field(min_length=1)
    edges: list[EdgeCondition] = Field(default_factory=list)
    max_concurrency: int = Field(default=8, ge=1, le=128)
    timeout_seconds: float = Field(default=600.0, gt=0, le=86400)
    failure_policy: Literal["fail_fast", "continue_partial", "replan", "escalate"] = "fail_fast"
    policy: Policy = Field(default_factory=Policy)


class ExecutionEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    execution_id: str
    event_type: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    trace_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


Event = ExecutionEvent


class Checkpoint(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    execution_id: str
    schema_version: int = 2
    checkpoint_type: Literal["execution", "workflow", "task", "agent_context", "orchestrator"] = "workflow"
    step_index: int = 0
    completed_nodes: list[str] = Field(default_factory=list)
    skipped_nodes: list[str] = Field(default_factory=list)
    failed_nodes: list[str] = Field(default_factory=list)
    pending_approval_node: str | None = None
    node_outputs: dict[str, AgentResult] = Field(default_factory=dict)
    state_metadata: dict[str, Any] = Field(default_factory=dict)
    expires_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class EvaluationCheck(BaseModel):
    name: str
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    detail: str = ""


class EvaluationReport(BaseModel):
    execution_id: str
    passed: bool
    quality_score: float = Field(ge=0.0, le=1.0)
    completeness_score: float = Field(ge=0.0, le=1.0)
    constraint_score: float = Field(ge=0.0, le=1.0)
    efficiency_score: float = Field(ge=0.0, le=1.0)
    checks: list[EvaluationCheck] = Field(default_factory=list)
    incomplete_reasons: list[str] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=utcnow)


Evaluation = EvaluationReport


class TaskFeatures(BaseModel):
    complexity: float = Field(ge=0.0, le=1.0)
    subtask_count: int = Field(ge=1)
    dependency_density: float = Field(ge=0.0, le=1.0)
    expected_duration_ms: float = Field(ge=0.0)
    required_capabilities: list[str] = Field(default_factory=list)
    tool_requirements: list[str] = Field(default_factory=list)
    parallelization_potential: float = Field(ge=0.0, le=1.0)
    reliability_target: float = Field(default=0.9, ge=0.0, le=1.0)
    latency_target_ms: float = Field(default=30000.0, gt=0.0)
    cost_budget_usd: float | None = None
    security_sensitivity: Literal["low", "medium", "high"] = "low"
    historical_similarity: float = Field(default=0.0, ge=0.0, le=1.0)


class ExecutionPlan(BaseModel):
    task: str
    normalized_task: str
    intent: str
    complexity: float = Field(ge=0.0, le=1.0)
    selected_strategy: str
    rationale: str
    subtasks: list[str] = Field(default_factory=list)
    estimated_steps: int = 1
    requires_approval: bool = False
    features: TaskFeatures | None = None


class ExecutionResult(BaseModel):
    execution_id: str
    status: ExecutionStatus
    output: str = ""
    strategy: str
    node_results: dict[str, AgentResult] = Field(default_factory=dict)
    checkpoints: list[Checkpoint] = Field(default_factory=list)
    evaluation: EvaluationReport | None = None
    plan: ExecutionPlan | None = None
    error: str | None = None
    failure_category: FailureCategory | None = None
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime = Field(default_factory=utcnow)
    usage: dict[str, Any] = Field(default_factory=dict)


class Execution(BaseModel):
    """Stateful execution record tracking lifecycle, version, plan, events, and outcome."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    project_name: str
    input_task: str
    status: ExecutionStatus = ExecutionStatus.CREATED
    version: int = 1
    strategy: str = "adaptive"
    plan: ExecutionPlan | None = None
    result: ExecutionResult | None = None
    events: list[ExecutionEvent] = Field(default_factory=list)
    checkpoints: list[Checkpoint] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class OrchestratorConfig(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    purpose: str = ""
    agent_ids: list[str]
    strategy: str = "adaptive"
    parent_orchestrator_id: str | None = None
    allowed_tools: list[str] = Field(default_factory=list)
    max_concurrency: int = Field(default=4, ge=1, le=64)
    max_retries: int = Field(default=1, ge=0, le=5)
    max_depth: int = Field(default=4, ge=1, le=16)
    adaptive: bool = True
    delegation_enabled: bool = True
    failure_policy: Literal["fail_fast", "continue_partial", "replan", "escalate"] = "fail_fast"
    metadata: dict[str, Any] = Field(default_factory=dict)
