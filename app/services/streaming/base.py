"""Message-broker interface used by the transaction pipeline."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable


@dataclass
class Delivery:
    """Where a published message landed."""

    backend: str
    topic: str
    partition: int | None = None
    offset: int | None = None


Handler = Callable[[dict], None]


class Broker(ABC):
    name = "base"

    @abstractmethod
    def publish(self, topic: str, key: str, value: dict) -> Delivery:
        """Publish a JSON-serialisable message and return its delivery metadata."""

    @abstractmethod
    def start_consumer(self, topic: str, handler: Handler) -> None:
        """Start a background consumer that calls ``handler`` for every message."""

    @abstractmethod
    def health(self) -> dict:
        """Describe the broker for the admin stream page."""

    def close(self) -> None:  # pragma: no cover - trivial default
        pass
