"""Disposable parents and fake Paddle Sandbox responses. No live or sandbox network."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hmac
import json
import os
import time
from uuid import uuid4

import pytest

import accounts
import paddle_api as api
import paddle_billing as paddle
import subscriptions
import webapp
from tests.test_platform import Client, SECRET, temporary_site  # noqa: F401

TXN = "txn_" + "a" * 26
NEXT = "txn_" + "b" * 26
SUB = "sub_" + "c" * 26
LINK = "https://sandbox.pay.paddle.io/hsc_" + "d" * 26


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("NEUROSTEP_STAGE", "dev")
    monkeypatch.delenv("NEUROSTEP_ORIGIN", raising=False)
    monkeypatch.delenv("SUBSCRIPTION_MODE", raising=False)
    monkeypatch.setattr(api, "HTTPSConnection", lambda *args, **kwargs: pytest.fail("unexpected network"))
    monkeypatch.setattr(subscriptions, "now", lambda: 1830211200)


def buy(a, plan="month", status=200, **params):
    data = dict(
        provider="paddle", password=SECRET, renew=True, plan=plan, amount=599 if plan == "month" else 5999
    )
    return a.call("checkout", status, **(data | params))


def test_demo_annual_reset_and_family_lock():
    a, b = Client(), Client()
    home = a.register("usd-monthly")
    b.register("second-parent")
    assert a.call("membership", provider="paddle")["prices"] == {"month": 599, "year": 5999}
    for wrong in [dict(renew=False), dict(renew="yes"), dict(amount=5.99), dict(password="wrong")]:
        buy(a, status=400, **wrong)
    buy(a, "week", 400)
    key = buy(a, "year")["order"]["id"]
    b.call("demo-payment", 404, provider="paddle", order=key)
    paid = a.call("demo-payment", provider="paddle", order=key)
    assert paid["active"] and paid["mode"] == paddle.DEMO and paid["order"]["renew"]
    assert len(a.call("demo-payment", provider="paddle", order=key)["history"]) == 1
    assert (
        datetime.fromtimestamp(paid["until"], timezone.utc).year
        == datetime.fromtimestamp(subscriptions.now(), timezone.utc).year + 1
    )
    assert a.call("membership")["active"]
    day = a.act(home, "home", tab="day")
    assert day["planLimit"] == 8
    a.call("checkout", 400, amount=1990, renew=False, password=SECRET)
    after = a.call("cancel-invoice", order=key, provider="paddle")
    assert not after["order"]["renew"] and after["until"] == paid["until"]
    ended = a.call("demo-refund", order=key, provider="paddle")
    assert not ended["active"] and ended["history"][0]["returned"] == 5999
    assert a.call("view")["view"]["planLimit"] == 1
    assert a.call("membership")["mode"] == "demo"
    a.call("checkout", amount=1990, renew=False, password=SECRET)
    buy(a, status=400)


def test_child_and_disabled_environment(monkeypatch):
    a = Client()
    home = a.register("safe-child")
    monkeypatch.setenv("SUBSCRIPTION_MODE", paddle.SANDBOX)
    monkeypatch.setenv("NEUROSTEP_STAGE", "production")
    assert a.call("membership", provider="paddle")["mode"] == "off"
    buy(a, status=403)
    monkeypatch.setenv("NEUROSTEP_STAGE", "dev")
    first = a.act(home, "open", choice=home["cards"][0]["id"])
    a.act(first, "play", title=first["title"], rows=first["rows"], review=True, voice="off")
    for op in ("checkout", "membership", "payment-status", "cancel-invoice", "demo-refund", "demo-payment"):
        a.call(op, 403, provider="paddle", password=SECRET)


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("SUBSCRIPTION_MODE", paddle.SANDBOX)
    monkeypatch.setenv(
        "PADDLE_SANDBOX_API_KEY", "pdl_sdbx_apikey_" + uuid4().hex[:26] + "_" + uuid4().hex[:22] + "_abc"
    )
    monkeypatch.setenv("PADDLE_SANDBOX_CHECKOUT", LINK)
    monkeypatch.setenv("PADDLE_SANDBOX_WEBHOOK_SECRET", "pdl_ntfset_" + uuid4().hex)


def test_no_live_keys_or_foreign_host(keys, monkeypatch):
    a = Client()
    a.register("no-live")
    monkeypatch.setenv("PADDLE_SANDBOX_CHECKOUT", LINK + "?url=bad")
    buy(a, status=503)
    monkeypatch.setenv("PADDLE_SANDBOX_CHECKOUT", LINK.replace("sandbox.", ""))
    buy(a, status=503)
    monkeypatch.setenv("PADDLE_SANDBOX_CHECKOUT", LINK)
    monkeypatch.setenv(
        "PADDLE_SANDBOX_API_KEY", os.environ["PADDLE_SANDBOX_API_KEY"].replace("sdbx", "live")
    )
    buy(a, status=503)
    assert not a.call("membership")["order"]


def test_local_wizard_never_writes_key(keys, monkeypatch, tmp_path):
    import serve

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "_local", None)
    root = {
        "api": {"environment": "sandbox"},
        "caller": {"auth_type": "api_key", "permissions": sorted(api.ACCESS)},
    }
    monkeypatch.setattr(api, "request", lambda method, path: root)
    key = os.environ["PADDLE_SANDBOX_API_KEY"]
    monkeypatch.setattr(serve, "getpass", lambda _: key)
    monkeypatch.setattr("builtins.input", lambda _: LINK)
    for var in ("NEUROSTEP_DATA", "DIAGNOSTICS_ENABLED", "EVENTS_ENABLED"):
        monkeypatch.setenv(var, "old")

    def files():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    before = files()
    serve.sandbox()
    assert files() == before
    assert os.getenv("NEUROSTEP_DATA") == "instance/paddle-sandbox"
    assert api.credentials() == (key, LINK)
    root["caller"]["permissions"] = []
    with pytest.raises(accounts.Problem, match="transaction.read"):
        api.configure_local(key, LINK)
    assert api._local is None
    root["api"]["environment"] = "production"
    with pytest.raises(accounts.Problem):
        api.configure_local(key, LINK)
    monkeypatch.setenv("NEUROSTEP_STAGE", "prod")
    with pytest.raises(SystemExit):
        serve.sandbox()


def test_sandbox_transport_and_safe_failure(keys, monkeypatch):
    class HTTPS:
        status = 200

        def __init__(self, host, timeout):
            assert host == "sandbox-api.paddle.com" and 0 < timeout <= 10

        def request(self, method, path, body, headers):
            assert method == "GET" and path == "/transactions/" + TXN + "?include=adjustments"
            assert headers["Authorization"] == "Bearer " + os.environ["PADDLE_SANDBOX_API_KEY"]

        def getresponse(self):
            return self

        def read(self, size):
            return json.dumps({"data": {"id": TXN}}).encode()

        def close(self):
            pass

    monkeypatch.setattr(api, "HTTPSConnection", HTTPS)
    assert api.transaction(TXN)["id"] == TXN
    HTTPS.status = 403
    with pytest.raises(accounts.Problem):
        api.transaction(TXN)


class Terminal:
    def __init__(self):
        self.calls = []
        self.tx = {}
        self.sub = dict(id=SUB, status="active")
        self.last = TXN
        self.failure = False

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.failure:
            raise accounts.Problem("Временно недоступно", 503)
        if path == "/transactions":
            self.tx[TXN] = dict(body, id=TXN, status="draft")
            return self.tx[TXN]
        if path.startswith("/transactions?"):
            assert "subscription_id=" + SUB in path
            return [{"id": self.last}]
        if path.startswith("/transactions/"):
            row = self.tx[path.partition("/transactions/")[2].split("?")[0]]
            if method == "PATCH":
                assert body == {"status": "canceled"}
                row.update(body)
            return row
        if path == "/subscriptions/" + SUB + "/cancel":
            assert body == {"effective_from": "next_billing_period"}
            self.sub["scheduled_change"] = {"action": "cancel"}
        else:
            assert path == "/subscriptions/" + SUB
        return self.sub

    def complete(self):
        self.tx[TXN].update(
            status="completed",
            subscription_id=SUB,
            details={"totals": {"grand_total": "599"}},
            billing_period={"starts_at": "2028-01-01T00:00:00Z", "ends_at": "2028-02-01T00:00:00Z"},
        )


@pytest.fixture
def gateway(keys, monkeypatch):
    monkeypatch.setattr(
        subscriptions, "now", lambda: int(datetime(2028, 1, 1, tzinfo=timezone.utc).timestamp())
    )
    terminal = Terminal()
    monkeypatch.setattr(api, "request", terminal.request)
    a = Client()
    a.register("payer")
    return a, terminal


def test_create_once_no_identity_no_implicit_access(gateway):
    a, terminal = gateway
    owner = accounts.lookup("payer")["id"]

    def start(i):
        return subscriptions.operate(owner, "checkout", dict(plan="month", amount=599, renew=True))["order"]

    with ThreadPoolExecutor(3) as pool:
        orders = list(pool.map(start, range(3)))
    assert orders[0] == orders[1] == orders[2] and len(terminal.calls) == 1
    order = orders[0]
    assert order["url"] == LINK + "?transaction_id=" + TXN
    payload = terminal.calls[0][2]
    assert payload["custom_data"] == {"neurostep_order": order["id"]}
    assert all(value not in json.dumps(payload) for value in [owner, "payer", SECRET])
    assert payload["items"][0]["price"]["billing_cycle"] == {"interval": "month", "frequency": 1}
    assert not a.call("payment-status", order=order["id"], statusFromClient="completed")["active"]
    b = Client()
    b.register("noaccess")
    for action in ("payment-status", "cancel-invoice"):
        b.call(action, 404, order=order["id"])
    for action in ("demo-payment", "demo-refund"):
        a.call(action, 403, order=order["id"])
    terminal.failure = True
    a.call("cancel-invoice", 503, order=order["id"])
    assert a.call("membership")["order"] == order
    terminal.failure = False
    assert not a.call("cancel-invoice", order=order["id"])["order"]


@pytest.mark.parametrize(
    "bad",
    [
        {"currency_code": "EUR"},
        {"custom_data": {}},
        {"details": {"totals": {"grand_total": "1"}}},
        {"subscription_id": None},
        {"items": []},
        {"billing_period": {}},
    ],
)
def test_mismatched_transaction_never_grants(gateway, bad):
    a, terminal = gateway
    key = buy(a)["order"]["id"]
    terminal.complete()
    terminal.tx[TXN].update(bad)
    a.call("payment-status", 503, order=key)
    assert not a.call("membership")["active"]


def hook(event, status=200, *, age=0, tamper=False, path="/payments/paddle"):
    raw = json.dumps(event).encode()
    ts = str(int(time.time()) - age)
    mac = hmac.digest(
        os.environ["PADDLE_SANDBOX_WEBHOOK_SECRET"].encode(), ts.encode() + b":" + raw, "sha256"
    ).hex()
    headers = [
        (b"host", b"127.0.0.1"),
        (b"content-type", b"application/json"),
        (b"paddle-signature", f"ts={ts};h1={mac}".encode()),
    ]
    responses = []

    async def receive():
        return {"type": "http.request", "body": raw + (b" " if tamper else b"")}

    async def send(event):
        responses.append(event)

    asyncio.run(
        webapp.app(
            {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": headers,
                "scheme": "http",
                "query_string": b"",
            },
            receive,
            send,
        )
    )
    assert responses[0]["status"] == status


def test_signed_sandbox_updates_renewal_and_refunds(gateway, monkeypatch):
    a, terminal = gateway
    key = buy(a)["order"]["id"]
    event = {"event_type": "transaction.completed", "data": {"id": TXN, "subscription_id": SUB}}
    hook(event, 403, tamper=True)
    hook(event, 403, age=90)
    hook(event, 403, path="/payments/paddle/extra")
    hook({"large": "a" * 270000}, 413)
    hook(event)
    assert not a.call("membership")["active"]
    terminal.complete()
    hook(event)
    hook(event)
    paid = a.call("membership")
    assert len(paid["history"]) == 1 and paid["active"]
    a.call("erase", 400, password=SECRET, confirm="payer")
    terminal.tx[NEXT] = dict(
        terminal.tx[TXN],
        id=NEXT,
        origin="subscription_recurring",
        billing_period={"starts_at": "2028-02-01T00:00:00Z", "ends_at": "2028-03-01T00:00:00Z"},
    )
    terminal.last = NEXT
    monkeypatch.setattr(subscriptions, "now", lambda: paid["until"])
    renewed = a.call("payment-status", order=key)
    assert renewed["until"] > paid["until"] and len(renewed["history"]) == 2
    stopped = a.call("cancel-invoice", order=key)
    assert stopped["active"] and not stopped["order"]["renew"]
    adj = {"event_type": "adjustment.updated", "data": {"transaction_id": NEXT, "subscription_id": SUB}}
    terminal.tx[NEXT]["adjustments"] = [
        dict(
            status="approved",
            transaction_id=NEXT,
            currency_code="USD",
            action="refund",
            totals={"total": "199"},
        )
    ]
    hook(adj)
    assert a.call("membership")["active"]
    terminal.tx[NEXT]["adjustments"][0]["totals"]["total"] = "599"
    hook(adj)
    hook(event)
    assert not a.call("membership")["active"]
    monkeypatch.setenv("SUBSCRIPTION_MODE", "demo")
    hook(event, 404)
    assert not a.call("membership")["history"]
    a.call("erase", password=SECRET, confirm="payer")
    with accounts.database() as db:
        assert not db.execute("SELECT * FROM paddle_periods").fetchone()
