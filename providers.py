"""Shared call contract for configured AI and speech adapters."""
from dataclasses import dataclass
from typing import Callable
from time import monotonic


@dataclass(frozen=True)
class Adapter:
    stage: str
    name: str
    invoke: Callable

    def call(self, *args, **kwargs):
        started = monotonic()
        try:
            result = self.invoke(*args, **kwargs)
        except Exception:
            self.record(started, False)
            raise
        self.record(started, True)
        return result

    def record(self, started, success):
        from common import log
        log.info("provider %s %s %s %dms", self.stage, self.name, success, (monotonic()-started)*1000)
