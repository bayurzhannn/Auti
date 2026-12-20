"""Conservative API budget. There are no monetary transactions in the pilot."""

from contextvars import ContextVar
from datetime import date
from decimal import Decimal, ROUND_CEILING
import os

import accounts
import workspace

batch = ContextVar("batch", default="")
UNIT = 1_000_000


def micros(amount):
    value = Decimal(str(amount))
    if not value.is_finite() or not 0 <= value <= 100000:
        raise ValueError("Проверьте тариф сервиса.")
    return int((value * UNIT).to_integral_value(rounding=ROUND_CEILING))


def billing_hook(day, amount, limit):
    """Replace only after billing consent. No SDK, network, card data or charges."""
    from common import log

    log.warning("budget", extra={"event": "daily_budget_limit"})


def reserve(amount):
    owner = workspace.family_id.get()
    if not owner:
        return
    price = micros(amount)
    if price == 0:
        return
    today = date.today().isoformat()
    maximum = micros(os.getenv("DAILY_USD_LIMIT", "5"))
    with accounts.database(True) as db:
        total = db.execute(
            "SELECT COALESCE(SUM(micro_usd),0) FROM expenses WHERE family=? AND day=?", (owner, today)
        ).fetchone()[0]
        if total + price > maximum:
            billing_hook(today, total, maximum)
            raise accounts.Problem("Лимит расходов на сегодня исчерпан. Выберите готовые карточки.", 429)
        db.execute(
            """INSERT INTO expenses VALUES (?,?,?,?) ON CONFLICT(family,day,batch)
                      DO UPDATE SET micro_usd=micro_usd+excluded.micro_usd""",
            (owner, today, batch.get() or "other", price),
        )


def daily():
    with accounts.database() as db:
        row = db.execute(
            """SELECT COALESCE(SUM(micro_usd),0),COUNT(*),COALESCE(MAX(micro_usd),0)
                            FROM expenses WHERE day=?""",
            (date.today().isoformat(),),
        ).fetchone()
    return {"total": row[0] / UNIT, "count": row[1], "largest": row[2] / UNIT}
