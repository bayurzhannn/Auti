"""Shared call contract for configured AI and speech adapters."""

from dataclasses import dataclass
from typing import Callable
from time import monotonic


@dataclass(frozen=True)
class Adapter:
    stage: str
    name: str
    invoke: Callable
    retry: bool = False
    cost: float = 0

    def call(self, *args, **kwargs):
        import billing

        billing.reserve(self.cost)
        started = monotonic()
        try:
            result = self.invoke(*args, **kwargs)
        except Exception:
            self.record(started, False)
            raise
        self.record(started, True)
        return result

    def record(self, started, success):
        import events

        events.diagnostic(self.stage, self.name, monotonic() - started, success, self.retry, self.cost)
