from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from aco.errors import CancellationError, ExecutionError
from aco.models import AgentConfig, AgentResult, LLMMessage
from aco.providers.registry import ProviderRegistry
from aco.tools.base import ToolRegistry, validate_json_schema


def compact_context(text: str, *, max_chars: int = 12000) -> str:
    """Compact long execution context while preserving both lead instructions and latest turn outputs."""
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped
    head_len = max(500, int(max_chars * 0.4))
    tail_len = max(500, max_chars - head_len - 48)
    omitted = len(stripped) - (head_len + tail_len)
    return (
        stripped[:head_len].rstrip()
        + f"\n\n[... {omitted} chars compacted for context window ...]\n\n"
        + stripped[-tail_len:].lstrip()
    )


@dataclass
class AgentMessage:
    id: str = field(default_factory=lambda: uuid4().hex)
    sender: str = ""
    recipient: str = ""
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class AgentMailbox:
    """In-process async mailbox for inter-agent coordination and delegation messages."""

    def __init__(self) -> None:
        self._queues: dict[str, list[AgentMessage]] = {}

    def send(self, *, sender: str, recipient: str, content: str, metadata: dict[str, Any] | None = None) -> AgentMessage:
        msg = AgentMessage(sender=sender, recipient=recipient, content=content, metadata=dict(metadata or {}))
        self._queues.setdefault(recipient, []).append(msg)
        return msg

    def receive(self, agent_name: str, *, clear: bool = True) -> list[AgentMessage]:
        msgs = list(self._queues.get(agent_name, []))
        if clear and agent_name in self._queues:
            self._queues[agent_name] = []
        return msgs


class Agent:
    """ACO Agent runtime handling instructions, provider invocation, tool loops, and output validation."""

    def __init__(
        self,
        name: str,
        role: str = "General assistant",
        instructions: str = "Complete the assigned task accurately and concisely.",
        model: str = "mock-model",
        provider: str = "mock",
        temperature: float = 0.2,
        tools: list[str] | None = None,
        permissions: list[str] | None = None,
        max_tool_calls: int = 5,
        timeout_seconds: float = 60.0,
        max_retries: int = 1,
        memory_enabled: bool = True,
        output_schema: dict[str, Any] | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.config = AgentConfig(
            id=agent_id or str(uuid4()),
            name=name,
            role=role,
            instructions=instructions,
            model=model,
            provider=provider,
            temperature=temperature,
            allowed_tools=tools or [],
            permissions=permissions or ["tool:execute"],
            max_tool_calls=max_tool_calls,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            memory_enabled=memory_enabled,
            output_schema=output_schema,
        )

    @classmethod
    def from_config(cls, config: AgentConfig) -> "Agent":
        agent = cls.__new__(cls)
        agent.config = config
        return agent

    async def run(
        self,
        task: str,
        *,
        providers: ProviderRegistry,
        tools: ToolRegistry,
        context: str = "",
        permissions: set[str] | None = None,
        output_schema: dict[str, Any] | None = None,
        mailbox: AgentMailbox | None = None,
        cancel_event: asyncio.Event | None = None,
        on_token: Callable[[str], Awaitable[None]] | None = None,
    ) -> AgentResult:
        started = datetime.now(timezone.utc)
        provider = providers.get(self.config.provider)
        inbox_notes = ""
        if mailbox is not None:
            incoming = mailbox.receive(self.config.name)
            if incoming:
                inbox_notes = "\n\nMessages from peer agents:\n" + "\n".join(
                    f"[{m.sender}] {m.content}" for m in incoming
                )

        system = f"You are {self.config.name}, acting as {self.config.role}.\n{self.config.instructions}"
        combined_context = (context + inbox_notes).strip()
        if combined_context:
            system += f"\n\nRelevant execution context:\n{compact_context(combined_context, max_chars=12000)}"

        messages = [LLMMessage(role="system", content=system), LLMMessage(role="user", content=task)]
        tool_count = 0
        input_tokens = 0
        output_tokens = 0
        total_cost = 0.0
        has_cost = False
        permission_set = permissions or set(self.config.permissions)
        effective_schema = output_schema or self.config.output_schema

        if on_token is not None and not self.config.allowed_tools and effective_schema is None:
            chunks: list[str] = []
            async for delta in provider.stream(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
                tools=None,
            ):
                if cancel_event is not None and cancel_event.is_set():
                    raise CancellationError(f"Agent '{self.config.name}' cancelled")
                if delta:
                    chunks.append(delta)
                    await on_token(delta)
            final_text = "".join(chunks)
            est_in = max(1, (len(system) + len(task)) // 4)
            est_out = max(1, len(final_text) // 4) if final_text else 0
            finished = datetime.now(timezone.utc)
            return AgentResult(
                agent_id=self.config.id,
                agent_name=self.config.name,
                output=final_text,
                tool_calls=0,
                input_tokens=est_in,
                output_tokens=est_out,
                estimated_cost_usd=provider.estimate_cost(self.config.model, est_in, est_out),
                started_at=started,
                finished_at=finished,
            )

        for _ in range(self.config.max_tool_calls + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise CancellationError(f"Agent '{self.config.name}' cancelled")

            schemas = tools.schemas(self.config.allowed_tools)
            response = await provider.generate(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
                tools=schemas or None,
                response_schema=effective_schema,
            )
            input_tokens += response.input_tokens or 0
            output_tokens += response.output_tokens or 0
            if response.estimated_cost_usd is not None:
                total_cost += response.estimated_cost_usd
                has_cost = True

            if not response.tool_calls:
                structured: dict[str, Any] | None = None
                if effective_schema is not None:
                    try:
                        parsed = json.loads(response.content)
                        validate_json_schema(effective_schema, parsed, label="output")
                        if isinstance(parsed, dict):
                            structured = parsed
                    except Exception as exc:
                        raise ExecutionError(f"Agent '{self.config.name}' failed output validation: {exc}") from exc

                if on_token is not None and response.content:
                    await on_token(response.content)
                finished = datetime.now(timezone.utc)
                return AgentResult(
                    agent_id=self.config.id,
                    agent_name=self.config.name,
                    output=response.content,
                    structured_output=structured,
                    tool_calls=tool_count,
                    input_tokens=input_tokens or None,
                    output_tokens=output_tokens or None,
                    estimated_cost_usd=round(total_cost, 8) if has_cost else None,
                    started_at=started,
                    finished_at=finished,
                )

            if tool_count + len(response.tool_calls) > self.config.max_tool_calls:
                raise ExecutionError(f"Agent '{self.config.name}' exceeded its tool-call limit")

            messages.append(LLMMessage(role="assistant", content=response.content or "", tool_calls=response.tool_calls))
            for call in response.tool_calls:
                if cancel_event is not None and cancel_event.is_set():
                    raise CancellationError(f"Agent '{self.config.name}' cancelled prior to tool call")
                if call.name not in self.config.allowed_tools:
                    raise ExecutionError(f"Agent '{self.config.name}' is not allowed to call '{call.name}'")
                result: Any = await tools.invoke(call.name, call.arguments, permission_set)
                messages.append(LLMMessage(role="tool", content=json.dumps(result, default=str), tool_call_id=call.id))
                tool_count += 1

        raise ExecutionError(f"Agent '{self.config.name}' did not finish within the tool-call limit")
