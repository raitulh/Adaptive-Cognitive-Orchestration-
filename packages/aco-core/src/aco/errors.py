class ACOError(Exception):
    """Base class for expected ACO runtime errors."""


class ConfigurationError(ACOError):
    """Invalid runtime, agent, orchestrator, or provider configuration."""


class GraphValidationError(ACOError):
    """DAG validation failure such as cycles, duplicates, or missing edges."""


class ExecutionError(ACOError):
    """Runtime execution failure during task or agent processing."""


class InvalidStateTransitionError(ExecutionError):
    """Raised when an execution or task attempts an illegal state transition."""


class CancellationError(ExecutionError):
    """Raised when an execution or task node is cooperatively cancelled."""


class TimeoutError(ExecutionError):
    """Raised when a task, agent, or execution exceeds its configured deadline."""


class ProviderError(ACOError):
    """Base error for model provider transport or response failures."""


class TransientProviderError(ProviderError):
    """Retryable model provider error (e.g. rate limit, 5xx, network timeout)."""


class PermanentProviderError(ProviderError):
    """Non-retryable model provider error (e.g. invalid key, bad model, 4xx)."""


class ToolPermissionError(ACOError):
    """Agent lacks required permission scope for a requested tool."""


class ToolValidationError(ACOError):
    """Invalid tool definition, missing tool, or invalid tool arguments/output."""


class ToolPolicyError(ACOError):
    """Tool execution blocked by sandbox or security policy."""


class ApprovalRequiredError(ACOError):
    """Execution paused pending explicit human approval for a high-risk step."""

    def __init__(self, message: str, *, node_id: str | None = None, checkpoint_id: str | None = None) -> None:
        super().__init__(message)
        self.node_id = node_id
        self.checkpoint_id = checkpoint_id


class SecurityError(ACOError):
    """Security policy violation such as SSRF, traversal, or signature failure."""


class RecoveryError(ACOError):
    """Failure during checkpoint recovery or task replanning."""


class CheckpointError(RecoveryError):
    """Failed to persist, validate, or restore an execution checkpoint."""


class ProtocolError(ACOError):
    """Error communicating over MCP or A2A protocol adapters."""
