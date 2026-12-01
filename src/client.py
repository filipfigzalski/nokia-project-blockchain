from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Message:
    sender: str
    recipient: str
    payload: str


class DisconnectedError(Exception):
    pass


class Client(Protocol):
    @property
    def node_id(self) -> str:
        """Return this node's identifier."""
        ...

    async def send(self, to: str, payload: str) -> None:
        """Send message to other client."""
        ...

    async def receive(self) -> Message:
        """Wait for message from other client."""
        ...


NodeEntry = Callable[[Client, set[str]], Coroutine]
