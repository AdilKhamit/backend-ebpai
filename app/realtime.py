import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass
class RealtimeEvent:
    type: str
    payload: dict[str, Any]


class RealtimeBroker:
    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[RealtimeEvent]] = set()

    def subscribe(self) -> asyncio.Queue[RealtimeEvent]:
        queue: asyncio.Queue[RealtimeEvent] = asyncio.Queue(maxsize=100)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[RealtimeEvent]) -> None:
        self._queues.discard(queue)

    async def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        event = RealtimeEvent(type=event_type, payload={"type": event_type, **payload})
        stale: list[asyncio.Queue[RealtimeEvent]] = []
        for queue in self._queues:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                stale.append(queue)
        for queue in stale:
            self.unsubscribe(queue)


broker = RealtimeBroker()
