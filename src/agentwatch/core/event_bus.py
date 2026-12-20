from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any, Awaitable, Callable


EventCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]


class EventBus:
    """Lightweight async event bus decoupling collectors, guards, actions, and SSE clients."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventCallback]] = defaultdict(list)
        self._sse_queues: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self, event_type: str, callback: EventCallback) -> None:
        self._subscribers[event_type].append(callback)

    def add_sse_client(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._sse_queues.add(q)
        return q

    def remove_sse_client(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._sse_queues.discard(q)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        callbacks = list(self._subscribers.get(event_type, [])) + list(self._subscribers.get("*", []))
        for cb in callbacks:
            try:
                res = cb(event_type, payload)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                pass

        envelope = {"type": event_type, "data": payload}
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(self._sse_queues):
            try:
                if q.full():
                    q.get_nowait()
                q.put_nowait(envelope)
            except Exception:
                dead.append(q)
        for q in dead:
            self._sse_queues.discard(q)
