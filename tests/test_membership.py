"""Isolated families and a fake terminal. No network or real credentials."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hmac
import json
import os
from urllib.parse import urlencode
from uuid import uuid4

import pytest

import accounts
import family
import routines
import subscriptions as plans
import tiptop
import webapp
import workspace
from tests.test_platform import Client, SECRET, temporary_site  # noqa: F401


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setenv("NEUROSTEP_STAGE", "dev")
    monkeypatch.delenv("NEUROSTEP_ORIGIN", raising=False)
    monkeypatch.delenv("SUBSCRIPTION_MODE", raising=False)
    monkeypatch.setattr(tiptop, "HTTPSConnection", lambda *a, **kw: pytest.fail("external request"))


def buy(a, renew=False):
    return a.call("checkout", amount=plans.PRICE, renew=renew, password=SECRET)["order"]


def test_parent_only_price_consent_and_mode(monkeypatch):
    a = Client()
    a.call("membership", 401)
    home = a.register("parent")
    assert a.call("membership")["mode"] == "demo"
    a.call("checkout", 400, amount=plans.PRICE, password="incorrect", renew=False)
    for amount, renew in [(1, False), (1990, "false"), (1990, None)]:
        a.call("checkout", 400, amount=amount, renew=renew, password=SECRET)
    monkeypatch.setenv("NEUROSTEP_ORIGIN", "https://example.invalid")
    assert a.call("membership")["mode"] == "off"
    monkeypatch.setenv("SUBSCRIPTION_MODE", "tiptop_test")
    monkeypatch.setenv("NEUROSTEP_STAGE", "prod")
    a.call("checkout", 403, amount=1990, renew=False, password=SECRET)
    monkeypatch.setenv("NEUROSTEP_STAGE", "dev")
    monkeypatch.setenv("TIPTOP_TEST_PUBLIC_ID", "not-a-test-terminal")
    a.call("checkout", 503, amount=1990, renew=False, password=SECRET)
    state = a.act(home, "open", choice=home["cards"][0]["id"])
    player = a.act(state, "play", title=state["title"], rows=state["rows"], review=True, voice="off")
    assert player["screen"] == "player" and "planLimit" not in player
    for op in ("membership", "checkout", "demo-payment", "demo-refund", "cancel-invoice"):
        a.call(op, 403)
    a.call("action", 403, action="template_save", revision=player["revision"])


def test_demo_payment_isolated_cancel_and_purge(monkeypatch):
    a, b = Client(), Client()
    a.register("adult")
    b.register("other")
    first = buy(a)
    assert not first["url"] and not first["renew"] and first == buy(a)
    a.call("checkout", 400, amount=1990, renew=True, password=SECRET)
    for action in ("cancel-invoice", "demo-payment"):
        b.call(action, 404, order=first["id"])
    a.call("cancel-invoice", order=first["id"])
    a.call("demo-payment", 400, order=first["id"])
    key = buy(a, True)["id"]
    result = a.call("demo-payment", order=key)
    assert result["active"] and result["order"]["renew"]
    assert a.call("demo-payment", order=key) == result
    assert not b.call("membership")["active"]
    after = a.call("cancel-invoice", order=key)
    assert after["until"] == result["until"] and after["order"] is None
    a.call("checkout", 400, amount=1990, renew=True, password=SECRET)
    monkeypatch.setenv("SUBSCRIPTION_MODE", "tiptop_test")
    assert not a.call("membership")["history"]
    a.call("erase", password=SECRET, confirm="adult")
    with accounts.database() as db:
        assert not db.execute("SELECT 1 FROM membership_orders").fetchone()
        assert not db.execute("SELECT 1 FROM membership_receipts").fetchone()


def test_demo_refund_replay_cannot_end_new_subscription():
    a, b = Client(), Client()
    a.register("plan-reset")
    b.register("other")
    key = buy(a, True)["id"]
    a.call("demo-refund", 403, order=key)
    assert a.call("demo-payment", order=key)["demoId"] == key
    b.call("demo-refund", 404, order=key)
    ended = a.call("demo-refund", order=key)
    assert not ended["active"] and not ended["order"] and ended["history"][0]["returned"] == 199000
    next_id = buy(a)["id"]
    a.call("demo-payment", order=next_id)
    assert a.call("demo-refund", order=key)["demoId"] == next_id


def test_concurrent_double_tap():
    a = Client()
    a.register("tap")
    uid = accounts.lookup("tap")["id"]
    with ThreadPoolExecutor(3) as pool:
        orders = list(
            pool.map(
                lambda _: plans.operate(uid, "checkout", dict(amount=1990, renew=False))["order"]["id"],
                range(3),
            )
        )
        assert len(set(orders)) == 1
        list(pool.map(lambda k: plans.operate(uid, "demo-payment", dict(order=k)), orders))
    assert len(a.call("membership")["history"]) == 1


def test_day_slots_expiry_leap_year_and_remap(monkeypatch):
    start = int(datetime(2028, 1, 31, tzinfo=timezone.utc).timestamp())
    monkeypatch.setattr(plans, "now", lambda: start)
    a = Client()
    home = a.register("schedule")
    key = home["cards"][0]["id"]
    day = a.act(home, "home", tab="day")
    assert day["planLimit"] == 1 and not day["templates"]

    def save(slot):
        return a.act(day, "template_save", choice=slot, tab="day")

    day = save("morning")
    assert day["error"]
    day = a.act(day, "plan", tab="day", plan=[key])
    day = save("arbitrary")
    assert day["error"]
    day = save("weekday")
    assert day["templates"] == {"weekday": [key]}
    day = save("weekend")
    assert day["error"] and len(day["templates"]) == 1
    result = a.call("demo-payment", order=buy(a)["id"])
    assert result["until"] == datetime(2028, 2, 29, tzinfo=timezone.utc).timestamp()
    day = save("weekend")
    assert len(day["templates"]) == 2 and day["planLimit"] == len(routines.SLOTS)
    monkeypatch.setattr(plans, "now", lambda: result["until"])
    assert not a.call("membership")["active"]
    day = a.act(day, "plan", tab="day", plan=[])
    day = a.act(day, "template_load", tab="day", choice="weekend")
    assert day["plan"] == [key] and day["planLimit"] == 1
    day = a.act(day, "template_remove", tab="day", choice="weekend")
    assert day["templates"] == {"weekday": [key]} and day["plan"] == [key]
    owner = accounts.lookup("schedule")["id"]
    with workspace.bind(owner, {}), accounts.database() as db:
        family.change("migrate", key, "new")
        assert routines.templates(db, owner) == {"weekday": ["new"]}
        family.change("remove", "new")
        assert not routines.templates(db, owner)


def hook(kind, values, status=200, *, valid=True):
    raw = values if isinstance(values, bytes) else urlencode(values).encode()
    mac = hmac.digest(os.environ["TIPTOP_TEST_SECRET"].encode(), raw, "sha256")
    headers = [
        (b"host", b"127.0.0.1"),
        (b"content-type", b"application/x-www-form-urlencoded"),
        (b"content-hmac", base64.b64encode(mac) if valid else b"wrong"),
    ]
    responses = []

    async def receive():
        return {"type": "http.request", "body": raw}

    async def send(event):
        responses.append(event)

    asyncio.run(
        webapp.app(
            {
                "type": "http",
                "method": "POST",
                "path": "/payments/tiptop/" + kind,
                "headers": headers,
                "scheme": "http",
                "query_string": b"",
            },
            receive,
            send,
        )
    )
    assert responses[0]["status"] == status
    return json.loads(responses[-1]["body"]).get("code")


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setenv("SUBSCRIPTION_MODE", "tiptop_test")
    monkeypatch.setenv("TIPTOP_TEST_PUBLIC_ID", "test_api_mock")
    monkeypatch.setenv("TIPTOP_TEST_SECRET", uuid4().hex)
    monkeypatch.setenv("TIPTOP_TEST_TERMINAL_CONFIRMED", "true")
    calls = []
    model = {}

    def gateway(path, body, key=None):
        calls.append((path, body, key))
        if path == "/orders/create":
            return dict(Id="A1", Url=tiptop.checkout_url("A1"), Amount=1990, Currency="KZT")
        if path == "/payments/get":
            return model
        assert path in ("/orders/cancel", "/subscriptions/cancel")

    monkeypatch.setattr(tiptop, "request", gateway)
    a = Client()
    a.register("private-login")
    return a, calls, model


def payment(calls, model):
    path, body, key = calls[0]
    assert path == "/orders/create" and key == body["InvoiceId"] and body["AccountId"] != key
    assert "private-login" not in str(calls) and accounts.lookup("private-login")["id"] not in str(calls)
    model.update(
        TransactionId=101,
        AccountId=body["AccountId"],
        InvoiceId=key,
        Amount=1990,
        TestMode=True,
        Status="Completed",
        Currency="KZT",
    )
    return dict(
        model,
        TestMode=1,
        OperationType="Payment",
        Amount="1990.00",
        DateTime=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
    )


def test_terminal_one_time_and_replay_protection(terminal):
    a, calls, model = terminal
    order = buy(a)
    assert order["url"] == tiptop.checkout_url("A1") and "SubscriptionBehavior" not in calls[0][1]
    a.call("demo-payment", 403, order=order["id"])
    event = payment(calls, model)
    hook("pay", event, 403, valid=False)
    hook("pay", b"Amount=1&Amount=2", 400)
    hook("pay", b"x" * 65537, 413)
    hook("unknown", {}, 403)
    assert hook("check", event) == 0 and hook("fail", event) == 0
    for wrong in [
        dict(Amount="1990.01"),
        dict(Currency="USD"),
        dict(TestMode=0),
        dict(SubscriptionId="unwanted"),
        dict(InvoiceId="foreign"),
        dict(AccountId="other"),
        dict(OperationType="Refund"),
    ]:
        assert hook("check", dict(event, **wrong)) != 0
    model["TestMode"] = False
    hook("pay", event, 400)
    assert not a.call("membership")["active"]
    model["TestMode"] = True
    assert hook("pay", event) == hook("pay", event) == 0
    a.call("demo-refund", 403, order=order["id"])
    assert hook("check", event) == 13
    assert hook("pay", dict(event, TransactionId=102)) == 13
    assert a.call("membership")["active"] and len(a.call("membership")["history"]) == 1
    refund = dict(
        TransactionId=202,
        PaymentTransactionId=101,
        OperationType="Refund",
        Amount="1.50",
        AccountId=order["id"],
    )
    assert hook("refund", refund) == hook("refund", refund) == 0
    assert a.call("membership")["active"]
    assert hook("refund", dict(refund, TransactionId=203, Amount="1990")) == 12
    assert hook("refund", dict(refund, TransactionId=203, Amount="1988.50")) == 0
    assert hook("pay", event) == 0 and not a.call("membership")["active"]


def test_recurring_requires_consent_and_paid_receipt(terminal):
    a, calls, model = terminal
    order = buy(a, True)
    assert calls[0][1]["SubscriptionBehavior"] == "CreateMonthly"
    event = payment(calls, model)
    notice = dict(
        Id="monthly",
        AccountId=order["id"],
        Interval="Month",
        Period=1,
        Amount=1990,
        Currency="KZT",
        Status="Active",
    )
    assert hook("recurrent", notice) == 0
    assert not a.call("membership")["active"]
    assert hook("pay", event) == 0
    a.call("erase", 400, password=SECRET, confirm="private-login")
    model.update(TransactionId=102, InvoiceId=None, SubscriptionId="monthly")
    follow = dict(event, TransactionId=102, InvoiceId="", SubscriptionId="monthly")
    assert hook("pay", dict(follow, SubscriptionId="wrong")) == 13
    assert hook("pay", follow) == 0
    assert len(a.call("membership")["history"]) == 2
    result = a.call("cancel-invoice", order=order["id"])
    assert calls[-1][0] == "/subscriptions/cancel" and calls[-1][1] == {"Id": "monthly"}
    assert result["active"] and not result["order"]
    assert hook("recurrent", notice) == 0 and hook("check", follow) == 13
    a.call("erase", password=SECRET, confirm="private-login")


def test_cancel_before_payment_and_invalid_host(terminal, monkeypatch):
    a, calls, model = terminal
    key = buy(a)["id"]
    assert not a.call("cancel-invoice", order=key)["order"]
    assert calls[-1][0] == "/orders/cancel"
    assert hook("pay", payment(calls, model)) == 13
    monkeypatch.setattr(
        tiptop,
        "request",
        lambda *args: dict(Id="one", Url="https://foreign.invalid/d/one", Currency="KZT", Amount=1990),
    )
    a.call("checkout", 503, password=SECRET, renew=False, amount=1990)
    assert not a.call("membership")["order"]["url"]
