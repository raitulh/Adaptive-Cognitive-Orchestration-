from collections.abc import Awaitable, Callable

from aco.models import ExecutionEvent

EventHandler = Callable[[ExecutionEvent], Awaitable[None]]


class EventBus:
    """Small async event bus; persistence adapters can subscribe to runtime events."""

    def __init__(self) -> None:
        self._handlers: list[EventHandler] = []

    def subscribe(self, handler: EventHandler) -> None:
        self._handlers.append(handler)

    async def publish(self, event: ExecutionEvent) -> None:
        for handler in tuple(self._handlers):
            await handler(event)
