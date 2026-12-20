"""Bind paths and state only for the duration of one authenticated request."""
from contextlib import contextmanager
from contextvars import ContextVar

import accounts

family_id = ContextVar("family_id", default=None)
_state = ContextVar("state")


def directory(name, fallback):
    uid = family_id.get()
    return accounts.INSTANCE / "families" / uid / name if uid else fallback


@contextmanager
def bind(uid, state):
    if not uid:
        raise ValueError("Family required")
    owner = family_id.set(uid)
    current = _state.set(state)
    try:
        yield
    finally:
        _state.reset(current)
        family_id.reset(owner)


class Session:
    def __getattr__(self, name):
        data = _state.get()
        return data[name] if name in data else getattr(data, name)

    def __setattr__(self, name, value):
        _state.get()[name] = value

    def __getitem__(self, name):
        return _state.get()[name]

    def __setitem__(self, name, value):
        _state.get()[name] = value


class WorkerPool:
    """Copy the storage identity, never mutable controller state, into jobs."""
    def __init__(self, executor):
        self.executor = executor

    def submit(self, func, *args, **kwargs):
        owner = family_id.get()

        def run():
            token = family_id.set(owner)
            try:
                return func(*args, **kwargs)
            finally:
                family_id.reset(token)
        return self.executor.submit(run)
