"""Bind paths and state only for the duration of one authenticated request."""
from contextlib import contextmanager
from contextvars import ContextVar

import accounts

family_id = ContextVar("family_id", default=None)
_state: ContextVar[dict] = ContextVar("state")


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
        from common import request_id
        owner = family_id.get()
        request = request_id.get()
        import billing
        batch = billing.batch.get()

        def run():
            job_id = request_id.set(request)
            job_batch = billing.batch.set(batch)
            token = family_id.set(owner)
            try:
                return func(*args, **kwargs)
            finally:
                billing.batch.reset(job_batch)
                request_id.reset(job_id)
                family_id.reset(token)
        return self.executor.submit(run)
