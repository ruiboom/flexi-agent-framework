"""In-process asyncio pubsub for live run events.

Each run_id has a topic. A subscriber registers synchronously to get a queue,
which is critical: the WS handler must register *before* any subsequent
DB-backlog read so events emitted between those two points aren't dropped on
the floor. Iteration over the queue is async and yields FlexiEvents until the
engine calls `close_topic`, which enqueues a `None` sentinel.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict

from flexi_core.runtime.events import FlexiEvent


class PubSub:
    def __init__(self) -> None:
        self._topics: dict[str, list[asyncio.Queue[FlexiEvent | None]]] = defaultdict(list)
        self._closed: set[str] = set()

    def register(self, run_id: str) -> asyncio.Queue[FlexiEvent | None]:
        """Synchronously register a subscriber and return its queue.

        If the topic is already closed (run already finished), the queue is
        returned with an immediate end-of-stream sentinel.
        """
        q: asyncio.Queue[FlexiEvent | None] = asyncio.Queue()
        if run_id in self._closed:
            q.put_nowait(None)
        else:
            self._topics[run_id].append(q)
        return q

    def unregister(self, run_id: str, q: asyncio.Queue[FlexiEvent | None]) -> None:
        if run_id in self._topics:
            try:
                self._topics[run_id].remove(q)
            except ValueError:
                pass
            if not self._topics[run_id]:
                del self._topics[run_id]

    async def publish(self, run_id: str, event: FlexiEvent) -> None:
        for q in self._topics.get(run_id, ()):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def close_topic(self, run_id: str) -> None:
        self._closed.add(run_id)
        for q in self._topics.pop(run_id, ()):
            try:
                q.put_nowait(None)
            except asyncio.QueueFull:
                pass
