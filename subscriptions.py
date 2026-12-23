"""Parent subscriptions. Local simulations and test-terminal orders never share access."""

from calendar import monthrange
from datetime import datetime, timezone
import os
import time
from uuid import uuid4

import accounts
import tiptop
from threading import Lock
import paddle_billing as paddle

PRICE = 1990
CAPACITY = 8


def now():
    return int(time.time())


def month_end(start):
    stamp = datetime.fromtimestamp(start, timezone.utc)
    year, month = stamp.year + stamp.month // 12, stamp.month % 12 + 1
    return int(
        stamp.replace(year=year, month=month, day=min(stamp.day, monthrange(year, month)[1])).timestamp()
    )


def mode():
    stage = os.getenv("NEUROSTEP_STAGE", "dev")
    local = stage == "dev" and not os.getenv("NEUROSTEP_ORIGIN")
    selected = os.getenv("SUBSCRIPTION_MODE", "demo" if local else "off")
    if local and selected == "demo":
        return "demo"
    if stage in ("dev", "staging") and selected in ("tiptop_test", paddle.SANDBOX):
        return selected
    return "off"


def expiry(db, owner):
    return (
        db.execute(
            """SELECT max(valid_until) FROM membership_periods
            WHERE family=? AND channel=? AND returned<100*amount""",
            (owner, mode()),
        ).fetchone()[0]
        or 0
    )


def limit(db, owner):
    if mode() in ("demo", paddle.SANDBOX):
        row = paddle.current(db, owner, paddle.DEMO if mode() == "demo" else paddle.SANDBOX, now())
        if row and row["expiry"] > now():
            return CAPACITY
    return CAPACITY if expiry(db, owner) > now() else 1


def current(db, owner):
    return db.execute(
        """SELECT * FROM membership_orders WHERE family=? AND channel=?
        AND (status='pending' OR (status='paid' AND renew=1 AND stopped IS NULL))
        ORDER BY created DESC LIMIT 1""",
        (owner, mode()),
    ).fetchone()


def overview(owner):
    with accounts.database() as db:
        order = current(db, owner)
        until = expiry(db, owner)
        demo_id = None
        if mode() == "demo" and until > now():
            row = db.execute(
                """SELECT o.id FROM membership_orders o JOIN membership_receipts r ON o.id=r.order_id
                      WHERE o.family=? AND o.channel='demo' AND r.valid_until=?
                      AND NOT EXISTS (SELECT 1 FROM membership_refunds f WHERE f.reference=r.reference)""",
                (owner, until),
            ).fetchone()
            if row:
                demo_id = row[0]
        history = [
            dict(row)
            for row in db.execute(
                """SELECT paid_at,amount,returned FROM membership_periods
            WHERE family=? AND channel=? ORDER BY paid_at DESC LIMIT 10""",
                (owner, mode()),
            )
        ]
    detail = None
    if order:
        link = (
            tiptop.checkout_url(order["checkout"])
            if order["checkout"] and order["status"] == "pending"
            else None
        )
        detail = dict(
            id=order["id"],
            status=order["status"],
            amount=order["amount"],
            renew=bool(order["renew"]),
            url=link,
        )
    active = until > now()
    return dict(
        mode=mode(),
        demoId=demo_id,
        amount=PRICE,
        capacity=CAPACITY,
        active=active,
        until=until if active else None,
        order=detail,
        history=history,
    )


def checkout(owner, data):
    if data.get("amount") != PRICE or not isinstance(data.get("renew"), bool):
        raise accounts.Problem("Проверьте цену и условия продления.")
    channel = mode()
    if channel == "tiptop_test":
        tiptop.credentials()
    with accounts.database(True) as db:
        order = current(db, owner)
        if expiry(db, owner) > now() or (order and order["status"] == "paid"):
            raise accounts.Problem("Подписка уже оформлена. Обновите статус.")
        if not order:
            db.execute(
                """INSERT INTO membership_orders(id,family,channel,invoice,amount,created,renew,status)
                       VALUES(?,?,?,?,?,?,?,'pending')""",
                (uuid4().hex, owner, channel, uuid4().hex, PRICE, now(), data["renew"]),
            )
            order = current(db, owner)
        if order["renew"] != data["renew"] or order["amount"] != PRICE:
            raise accounts.Problem("Сначала отмените предыдущий счёт.")
    if channel == "tiptop_test" and not order["checkout"]:
        # Reuse the invoice as the provider idempotency key after a timeout.
        key = tiptop.hosted(order)
        with accounts.database(True) as db:
            db.execute(
                "UPDATE membership_orders SET checkout=? WHERE id=? AND checkout IS NULL AND status='pending'",
                (key, order["id"]),
            )


def receipt(db, order, reference, paid_at, subscription=None):
    db.execute(
        "INSERT INTO membership_receipts VALUES(?,?,?,?)",
        (reference, order["id"], paid_at, month_end(paid_at)),
    )
    db.execute(
        """UPDATE membership_orders SET status='paid', recurring=coalesce(recurring,?)
                  WHERE id=?""",
        (subscription, order["id"]),
    )


def change(owner, op, key):
    if not isinstance(key, str):
        raise accounts.Problem("Выберите счёт.")
    with accounts.database() as db:
        order = db.execute(
            "SELECT * FROM membership_orders WHERE id=? AND family=? AND channel=?", (key, owner, mode())
        ).fetchone()
    if not order:
        raise accounts.Problem("Счёт не найден.", 404)
    if op == "demo-refund":
        if mode() != "demo" or order["status"] != "paid":
            raise accounts.Problem("Доступно только для подтверждённой демоподписки.", 403)
        with accounts.database(True) as db:
            db.execute(
                "INSERT OR IGNORE INTO membership_refunds VALUES(?,?,?)",
                ("return-" + key, "demo-" + key, order["amount"] * 100),
            )
            db.execute("UPDATE membership_orders SET stopped=coalesce(stopped,?) WHERE id=?", (now(), key))
        return
    if op == "demo-payment":
        if mode() != "demo":
            raise accounts.Problem("Имитация оплаты недоступна.", 403)
        with accounts.database(True) as db:
            status = db.execute("SELECT status FROM membership_orders WHERE id=?", (key,)).fetchone()
            if not status or status[0] == "cancelled":
                raise accounts.Problem("Счёт отменён.")
            if status[0] == "pending":
                receipt(db, order, "demo-" + key, now())
        return
    if order["stopped"] or order["status"] == "cancelled":
        return
    if order["status"] == "paid" and not order["renew"]:
        raise accounts.Problem("Автопродление уже выключено.")
    if mode() == "tiptop_test":
        tiptop.cancel(order)
    with accounts.database(True) as db:
        if not db.execute(
            """UPDATE membership_orders SET stopped=?,
              status=CASE WHEN status='pending' THEN 'cancelled' ELSE status END
              WHERE id=? AND status=?""",
            (now(), key, order["status"]),
        ).rowcount:
            raise accounts.Problem("Статус изменился. Обновите данные подписки.")


# A server runs a single worker. Serialize payment changes across tabs and notifications.
_payment_locks = tuple(Lock() for _ in range(64))


def family_lock(owner):
    return _payment_locks[hash(owner) % len(_payment_locks)]


def notify_paddle(raw, signature):
    if mode() != paddle.SANDBOX:
        raise accounts.Problem("Недоступно.", 404)
    row, txn = paddle.event_target(paddle.api.signed_event(raw, signature))
    if not row:
        return
    with family_lock(row["family"]), accounts.database() as db:
        latest = db.execute("SELECT * FROM paddle_orders WHERE id=?", (row["id"],)).fetchone()
        if latest:
            paddle.sync(latest, txn)


def operate(owner, op, data):
    with family_lock(owner):
        selected = mode()
        if selected == "demo":
            with accounts.database() as db:
                local = current(db, owner) or expiry(db, owner) > now()
                usd = paddle.current(db, owner, paddle.DEMO, now())
            wants_usd = data.get("provider") == "paddle"
            if wants_usd and local and op != "membership":
                raise accounts.Problem("Сначала завершите демо в тенге.")
            if usd or (wants_usd and not local):
                selected = paddle.DEMO
        if selected in (paddle.SANDBOX, paddle.DEMO):
            if op == "checkout":
                paddle.checkout(owner, selected, now(), data)
            elif op != "membership":
                paddle.change(owner, selected, op, data.get("order"), now())
            return paddle.overview(owner, selected, now(), CAPACITY)
        return operate_tenge(owner, op, data)


def operate_tenge(owner, op, data):
    if op != "membership":
        if mode() == "off":
            raise accounts.Problem("Оформление недоступно.", 403)
        if op == "checkout":
            checkout(owner, data)
        elif op in ("demo-payment", "demo-refund", "cancel-invoice"):
            change(owner, op, data.get("order"))
        else:
            raise accounts.Problem("Неизвестная операция.", 404)
    return overview(owner)
