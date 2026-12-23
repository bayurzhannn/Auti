"""Authenticated TipTop Pay form notifications. No session or browser redirect grants access."""

from datetime import datetime, timezone
from decimal import Decimal
import re

import accounts
import subscriptions
import tiptop


def tiyn(amount):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", amount):
        raise ValueError("invalid amount")
    return int(Decimal(amount) * 100)


def refund(db, fields):
    if (
        fields["OperationType"] != "Refund"
        or fields.get("Currency", "KZT") != "KZT"
        or fields.get("TestMode", "1") != "1"
    ):
        return 13
    reference = fields["PaymentTransactionId"]
    key = fields["TransactionId"]
    amount = tiyn(fields["Amount"])
    if not re.fullmatch(r"[1-9][0-9]{0,18}", key) or amount <= 0:
        return 13
    row = db.execute(
        """SELECT o.id,o.invoice,o.amount FROM membership_orders o
                      JOIN membership_receipts r ON o.id=r.order_id
                      WHERE r.reference=? AND o.channel='tiptop_test'""",
        (reference,),
    ).fetchone()
    if (
        not row
        or fields.get("AccountId", row["id"]) != row["id"]
        or fields.get("InvoiceId") not in (None, "", row["invoice"])
    ):
        return 10
    prior = db.execute("SELECT reference,tiyn FROM membership_refunds WHERE id=?", (key,)).fetchone()
    if prior:
        return 0 if tuple(prior) == (reference, amount) else 13
    used = db.execute(
        "SELECT coalesce(sum(tiyn),0) FROM membership_refunds WHERE reference=?", (reference,)
    ).fetchone()[0]
    if used + amount > row["amount"] * 100:
        return 12
    db.execute("INSERT INTO membership_refunds VALUES(?,?,?)", (key, reference, amount))
    return 0


def recurring(db, order, fields):
    key = fields["Id"]
    if (
        not order["renew"]
        or not key
        or len(key) > 128
        or order["recurring"] not in (None, key)
        or fields["Interval"] != "Month"
        or fields["Period"] != "1"
    ):
        return 13
    status = fields["Status"]
    if status not in ("Active", "PastDue", "Cancelled", "Rejected", "Expired"):
        return 13
    stopped = None if status in ("Active", "PastDue") else subscriptions.now()
    db.execute(
        "UPDATE membership_orders SET recurring=?,stopped=coalesce(stopped,?) WHERE id=?",
        (key, stopped, order["id"]),
    )
    return 0


def check(db, kind, fields, verified=False):
    if kind == "refund":
        return refund(db, fields)
    order = db.execute(
        "SELECT * FROM membership_orders WHERE id=? AND channel='tiptop_test'", (fields["AccountId"],)
    ).fetchone()
    if not order:
        return 11
    if fields["Currency"] != "KZT" or tiyn(fields["Amount"]) != 100 * order["amount"]:
        return 12
    if kind == "recurrent":
        return recurring(db, order, fields)
    if fields["TestMode"] != "1" or fields["OperationType"] != "Payment":
        return 13
    subscription = fields.get("SubscriptionId") or None
    if subscription and (
        not order["renew"] or len(subscription) > 128 or order["recurring"] not in (None, subscription)
    ):
        return 13
    invoice = fields.get("InvoiceId")
    if invoice != order["invoice"] and (invoice or not subscription or order["status"] != "paid"):
        return 10
    if kind == "fail":
        return 0
    if kind == "pay":
        if fields["Status"] != "Completed":
            return 13
        existing = db.execute(
            "SELECT order_id FROM membership_receipts WHERE reference=?", (fields["TransactionId"],)
        ).fetchone()
        if existing:
            return 0 if existing[0] == order["id"] else 13
    if (
        order["status"] == "cancelled"
        or order["stopped"]
        or (order["status"] == "paid" and not subscription)
    ):
        return 13
    if kind == "check":
        return 0
    if kind != "pay":
        return 13
    if not verified:
        return None
    paid = int(
        datetime.strptime(fields["DateTime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    )
    if paid < order["created"] - 300 or paid > subscriptions.now() + 300:
        return 13
    subscriptions.receipt(db, order, fields["TransactionId"], paid, subscription)
    return 0


def notify(kind, raw, signature):
    if subscriptions.mode() != "tiptop_test":
        raise accounts.Problem("Недоступно.", 404)
    fields = tiptop.verify(raw, signature)
    with accounts.database(kind in ("recurrent", "refund")) as db:
        result = check(db, kind, fields)
    if result is not None:
        return result
    # Ask the terminal once per payment, outside the SQLite write transaction.
    tiptop.verified_payment(fields)
    with accounts.database(True) as db:
        return check(db, kind, fields, verified=True)
