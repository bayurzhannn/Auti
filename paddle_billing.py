"""USD subscription access. Only a server-confirmed period can grant sandbox access."""

from calendar import monthrange
from datetime import datetime, timezone
from uuid import uuid4

import accounts
import paddle_api as api

PRICES = {"month": 599, "year": 5999}
DEMO = "paddle_demo"
SANDBOX = "paddle_sandbox"


def current(db, owner, channel, now):
    return db.execute(
        """SELECT o.*, coalesce((SELECT max(p.ends) FROM paddle_periods p
                 WHERE p.order_id=o.id AND p.refunded<o.cents AND p.starts<=?),0) AS expiry
            FROM paddle_orders o WHERE family=? AND channel=? AND
                 (state IN ('pending','renewing') OR (state='stopped' AND expiry>?))
            ORDER BY created DESC LIMIT 1""",
        (now, owner, channel, now),
    ).fetchone()


def overview(owner, channel, now, capacity):
    with accounts.database() as db:
        row = current(db, owner, channel, now)
        history = [
            dict(item)
            for item in db.execute(
                """SELECT starts AS paid_at,cents AS amount,refunded AS returned
        FROM paddle_periods p JOIN paddle_orders o ON p.order_id=o.id WHERE family=? AND channel=?
        ORDER BY starts DESC,p.rowid DESC LIMIT 10""",
                (owner, channel),
            )
        ]
    order = None
    until = None
    if row:
        pending = row["state"] == "pending"
        if row["expiry"] > now:
            until = row["expiry"]
        link = api.url(row["checkout"]) if pending and channel == SANDBOX and row["checkout"] else None
        order = dict(
            id=row["id"],
            status="pending" if pending else "paid",
            amount=row["cents"],
            plan=row["plan"],
            renew=row["state"] != "stopped",
            url=link,
        )
    return dict(
        mode=channel,
        prices=PRICES,
        currency="USD",
        order=order,
        active=bool(until),
        until=until,
        capacity=capacity,
        history=history,
    )


def checkout(owner, channel, now, data):
    plan = data.get("plan")
    if (
        not isinstance(plan, str)
        or plan not in PRICES
        or data.get("amount") != PRICES[plan]
        or data.get("renew") is not True
    ):
        raise accounts.Problem("Проверьте цену, срок и согласие на тестовое продление.")
    if channel == SANDBOX:
        api.credentials()
    with accounts.database(True) as db:
        row = current(db, owner, channel, now)
        if not row:
            db.execute(
                """INSERT INTO paddle_orders(id,family,channel,plan,cents,created,state)
            VALUES(?,?,?,?,?,?,'pending')""",
                (uuid4().hex, owner, channel, plan, PRICES[plan], now),
            )
            row = current(db, owner, channel, now)
        if row["state"] != "pending" or row["plan"] != plan or row["cents"] != PRICES[plan]:
            raise accounts.Problem("Уже есть подписка или другой счёт. Обновите статус.")
    if channel == SANDBOX and not row["checkout"]:
        txn = api.create(row)
        with accounts.database(True) as db:
            db.execute(
                """UPDATE paddle_orders SET checkout=? WHERE id=? AND state='pending'
                        AND checkout IS NULL""",
                (txn, row["id"]),
            )


def simulate(row, op, now):
    if row["channel"] != DEMO:
        raise accounts.Problem("Имитация недоступна.", 403)
    with accounts.database(True) as db:
        if op == "demo-refund":
            if row["state"] not in ("renewing", "stopped"):
                raise accounts.Problem("Сначала подтвердите демоподписку.")
            db.execute("UPDATE paddle_periods SET refunded=? WHERE order_id=?", (row["cents"], row["id"]))
            db.execute("UPDATE paddle_orders SET state='stopped' WHERE id=?", (row["id"],))
        elif row["state"] == "pending":
            start = datetime.fromtimestamp(now, timezone.utc)
            offset = 12 if row["plan"] == "year" else 1
            years, month = divmod(start.month - 1 + offset, 12)
            year = start.year + years
            last = monthrange(year, month + 1)[1]
            end = start.replace(year=year, month=month + 1, day=min(start.day, last))
            db.execute(
                "INSERT INTO paddle_periods VALUES(?,?,?,?,0)",
                ("demo-" + row["id"], row["id"], now, int(end.timestamp())),
            )
            db.execute("UPDATE paddle_orders SET state='renewing' WHERE id=?", (row["id"],))
        elif row["state"] == "void":
            raise accounts.Problem("Счёт отменён.")


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not parsed.tzinfo:
        raise ValueError("timezone")
    return int(parsed.timestamp())


def validate_period(row, txn, sub):
    first = txn["id"] == row["checkout"]
    if (
        txn["custom_data"] != {"neurostep_order": row["id"]}
        or txn["subscription_id"] != sub["id"]
        or (row["subscription"] and row["subscription"] != sub["id"])
        or (not first and (not row["subscription"] or txn["origin"] != "subscription_recurring"))
        or txn["currency_code"] != "USD"
        or txn["collection_mode"] != "automatic"
        or txn["details"]["totals"]["grand_total"] != str(row["cents"])
        or len(txn["items"]) != 1
    ):
        raise ValueError("order")
    item = txn["items"][0]
    price = item["price"]
    if (
        item["quantity"] != 1
        or price["unit_price"] != {"amount": str(row["cents"]), "currency_code": "USD"}
        or price["billing_cycle"] != {"interval": row["plan"], "frequency": 1}
    ):
        raise ValueError("plan")
    period = txn.get("billing_period") or (sub["current_billing_period"] if first else None)
    start, end = timestamp(period["starts_at"]), timestamp(period["ends_at"])
    max_days = 366 if row["plan"] == "year" else 31
    if (
        start < row["created"] - 300
        or not 0 < end - start <= max_days * 86400 + 3600
        or (not txn.get("billing_period") and abs(timestamp(txn["created_at"]) - start) > 86400)
    ):
        raise ValueError("dates")
    refunded = 0
    for adj in txn.get("adjustments") or []:
        if adj["status"] == "approved" and adj["action"] in ("refund", "chargeback", "credit"):
            if adj["transaction_id"] != txn["id"] or adj["currency_code"] != "USD":
                raise ValueError("adjustment")
            refunded += abs(int(adj["totals"]["total"]))
    return start, end, min(row["cents"], refunded)


def sync(row, reference=None):
    """Fetch authoritative status for button polling and signed event delivery alike."""
    if not row["checkout"] or row["state"] == "void":
        return
    txn_id = reference
    if not txn_id and row["subscription"]:
        txn_id = api.latest(row["subscription"])
    txn = api.transaction(txn_id or row["checkout"])
    if txn.get("status") == "canceled" and txn["id"] == row["checkout"] and row["state"] == "pending":
        with accounts.database(True) as db:
            db.execute("UPDATE paddle_orders SET state='void' WHERE id=? AND state='pending'", (row["id"],))
        return
    if txn.get("status") != "completed":
        return
    sub = api.subscription(txn.get("subscription_id"))
    try:
        start, end, returned = validate_period(row, txn, sub)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise accounts.Problem(
            "Не удалось подтвердить сумму, срок или принадлежность платежа.", 503
        ) from None
    stopped = api.stopped(sub) or row["state"] == "stopped"
    with accounts.database(True) as db:
        db.execute(
            """INSERT INTO paddle_periods(txn,order_id,starts,ends,refunded) VALUES(?,?,?,?,?)
            ON CONFLICT(txn) DO UPDATE SET refunded=max(refunded,excluded.refunded)
            WHERE order_id=excluded.order_id""",
            (txn["id"], row["id"], start, end, returned),
        )
        db.execute(
            """UPDATE paddle_orders SET state=?,subscription=? WHERE id=? AND state!='void'""",
            ("stopped" if stopped else "renewing", sub["id"], row["id"]),
        )


def change(owner, channel, op, key, now):
    if not isinstance(key, str):
        raise accounts.Problem("Выберите счёт.")
    with accounts.database() as db:
        row = db.execute(
            "SELECT * FROM paddle_orders WHERE id=? AND family=? AND channel=?", (key, owner, channel)
        ).fetchone()
    if not row:
        raise accounts.Problem("Счёт не найден.", 404)
    if op in ("demo-payment", "demo-refund"):
        return simulate(row, op, now)
    if op == "payment-status" and channel == SANDBOX:
        return sync(row)
    if op != "cancel-invoice":
        raise accounts.Problem("Действие недоступно.")
    if row["state"] in ("void", "stopped"):
        return
    if channel == SANDBOX and row["checkout"]:
        api.cancel(row)
    new_state = "void" if row["state"] == "pending" else "stopped"
    with accounts.database(True) as db:
        db.execute("UPDATE paddle_orders SET state=? WHERE id=?", (new_state, row["id"]))


def event_target(event):
    kind = event["event_type"]
    data = event["data"]
    if kind in ("transaction.completed", "transaction.canceled"):
        txn, sub = data["id"], data.get("subscription_id")
    elif kind in ("subscription.updated", "subscription.canceled", "subscription.activated"):
        txn, sub = None, data["id"]
    elif kind in ("adjustment.created", "adjustment.updated"):
        txn, sub = data["transaction_id"], data.get("subscription_id")
    else:
        return None, None
    if txn:
        api.identifier(txn, "txn")
    if sub:
        api.identifier(sub, "sub")
    with accounts.database() as db:
        row = db.execute(
            """SELECT * FROM paddle_orders WHERE channel='paddle_sandbox' AND
                  (checkout=? OR subscription=? OR id=(SELECT order_id FROM paddle_periods WHERE txn=?))
                  ORDER BY checkout=? DESC LIMIT 1""",
            (txn, sub, txn, txn),
        ).fetchone()
    return row, txn
