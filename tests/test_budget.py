from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
import pytest

import accounts
import billing
import guard
from providers import Adapter
import workspace
from tests.test_platform import Client, temporary_site  # noqa: F401


def test_concurrent_budget_and_hook(monkeypatch):
    Client().register("costtest")
    owner = accounts.lookup("costtest")["id"]
    hook = Mock()
    monkeypatch.setattr(billing, "billing_hook", hook)
    monkeypatch.setenv("DAILY_USD_LIMIT", "0.10")
    fake = Mock(return_value=True)
    action = Adapter("image", "example", fake, cost=0.05)
    with ThreadPoolExecutor(4) as executor, workspace.bind(owner, {}):
        token = billing.batch.set("example")
        try:
            futures = [workspace.WorkerPool(executor).submit(action.call) for _ in range(4)]
            assert sum(isinstance(f.exception(), accounts.Problem) for f in futures) == 2
            assert fake.call_count == 2 and hook.call_count == 2
            assert billing.daily() == dict(total=0.10, count=1, largest=0.10)
            assert Adapter("vision", "local", lambda: True).call()
        finally:
            billing.batch.reset(token)


def test_price_and_replay_quota(monkeypatch):
    with pytest.raises(ValueError):
        billing.micros(-1)
    assert billing.micros(0.0000005) == 1
    monkeypatch.setenv("LIMIT_REDRAW", "1")
    Client().register("limitcase")
    owner = accounts.lookup("limitcase")["id"]
    guard.quota(owner, "redraw")
    with pytest.raises(accounts.Problem):
        guard.quota(owner, "replay_frame")
