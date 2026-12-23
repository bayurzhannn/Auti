"""Paddle Billing sandbox transport. This module cannot target a live store."""

from http.client import HTTPSConnection
import hmac
import json
import os
import re
import time

import accounts
from common import failure


_local: tuple[str, str] | None = None
ACCESS = {
    "transaction.read",
    "transaction.write",
    "subscription.read",
    "subscription.write",
    "adjustment.read",
}


def credentials():
    if _local:
        return _local
    return checked(os.getenv("PADDLE_SANDBOX_API_KEY", ""), os.getenv("PADDLE_SANDBOX_CHECKOUT", ""))


def checked(key, link):
    link = link.strip().rstrip("/")
    if not re.fullmatch(r"pdl_sdbx_apikey_[a-z0-9]{26}_[a-zA-Z0-9]{22}_[a-zA-Z0-9]{3}", key):
        raise accounts.Problem("Нужен ключ API именно от Paddle Sandbox.", 503)
    if not re.fullmatch(r"https://sandbox\.pay\.paddle\.io/hsc_[a-zA-Z0-9_-]{20,150}", link):
        raise accounts.Problem("Проверьте ссылку Hosted Checkout в Paddle Sandbox.", 503)
    return key, link


def configure_local(key, link):
    """Prompted values are kept in this process only. Never write a local .env."""
    global _local
    _local = checked(key.strip(), link)
    try:
        data = request("GET", "/")
        if data["api"]["environment"] != "sandbox" or data["caller"]["auth_type"] != "api_key":
            raise accounts.Problem("Не удалось подтвердить тестовый аккаунт Paddle.", 503)
        missing = ACCESS - set(data["caller"]["permissions"])
        if missing:
            raise accounts.Problem("Добавьте права ключу Paddle — " + ", ".join(sorted(missing)), 503)
    except (KeyError, TypeError, accounts.Problem) as exc:
        _local = None
        if isinstance(exc, accounts.Problem):
            raise
        raise accounts.Problem("Не удалось проверить права тестового ключа.", 503) from None


def identifier(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r"_[a-z0-9]{26}", value):
        raise accounts.Problem("Не удалось проверить идентификатор Paddle.", 503)
    return value


def url(txn):
    return credentials()[1] + "?transaction_id=" + identifier(txn, "txn")


def request(method, path, body=None):
    key, _ = credentials()
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json", "Paddle-Version": "1"}
    conn = HTTPSConnection("sandbox-api.paddle.com", timeout=8)
    try:
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        response = conn.getresponse()
        payload = json.loads(response.read(1048576))
        if response.status not in (200, 201):
            if response.status in (401, 403):
                raise accounts.Problem("Проверьте права тестового ключа Paddle.", 503)
            if payload.get("error", {}).get("code") == "transaction_default_checkout_url_not_set":
                raise accounts.Problem("Задайте Default payment link в настройках Paddle Sandbox.", 503)
            raise ValueError("sandbox response")
        return payload["data"]
    except accounts.Problem:
        raise
    except Exception as exc:
        failure("Paddle sandbox", exc)
        raise accounts.Problem("Paddle не подтвердил операцию. Повторите проверку позже.", 503) from None
    finally:
        conn.close()


def create(order):
    # Inline sandbox prices avoid setup of a product catalog. No family metadata.
    price = {
        "description": "NeuroStep Family " + order["plan"],
        "product": {"name": "NeuroStep Family", "tax_category": "saas"},
        "unit_price": {"amount": str(order["cents"]), "currency_code": "USD"},
        "billing_cycle": {"interval": order["plan"], "frequency": 1},
        "tax_mode": "internal",
        "quantity": {"minimum": 1, "maximum": 1},
    }
    data = request(
        "POST",
        "/transactions",
        {
            "items": [{"quantity": 1, "price": price}],
            "collection_mode": "automatic",
            "currency_code": "USD",
            "custom_data": {"neurostep_order": order["id"]},
        },
    )
    if (
        not isinstance(data, dict)
        or data.get("status") not in ("draft", "ready")
        or data.get("custom_data") != {"neurostep_order": order["id"]}
        or data.get("currency_code") != "USD"
    ):
        raise accounts.Problem("Не удалось проверить тестовый счёт.", 503)
    return identifier(data.get("id"), "txn")


def transaction(txn):
    data = request("GET", "/transactions/" + identifier(txn, "txn") + "?include=adjustments")
    if not isinstance(data, dict) or data.get("id") != txn:
        raise accounts.Problem("Платёж не совпадает со счётом.", 503)
    return data


def latest(sub):
    data = request(
        "GET",
        "/transactions?subscription_id="
        + identifier(sub, "sub")
        + "&status=completed&per_page=1&order_by=id%5BDESC%5D",
    )
    return identifier(data[0]["id"], "txn") if data else None


def subscription(sub):
    data = request("GET", "/subscriptions/" + identifier(sub, "sub"))
    if not isinstance(data, dict) or data.get("id") != sub:
        raise accounts.Problem("Не удалось проверить подписку.", 503)
    return data


def cancel(order):
    if order["subscription"]:
        sub = identifier(order["subscription"], "sub")
        data = request(
            "POST", "/subscriptions/" + sub + "/cancel", {"effective_from": "next_billing_period"}
        )
        if data.get("id") == sub and stopped(data):
            return
    else:
        txn = identifier(order["checkout"], "txn")
        data = request("PATCH", "/transactions/" + txn, {"status": "canceled"})
        if data.get("id") == txn and data.get("status") == "canceled":
            return
    raise accounts.Problem("Paddle не подтвердил отмену. Обновите статус.", 503)


def stopped(sub):
    return sub.get("status") == "canceled" or (sub.get("scheduled_change") or {}).get("action") == "cancel"


def signed_event(raw, header):
    secret = os.getenv("PADDLE_SANDBOX_WEBHOOK_SECRET", "")
    if not secret.startswith("pdl_ntfset_") or len(secret) < 30:
        raise accounts.Problem("Уведомления не настроены.", 404)
    pieces = [part.strip().partition("=") for part in header.split(";")]
    stamps = [val for name, _, val in pieces if name == "ts"]
    if (
        len(stamps) == 1
        and re.fullmatch(r"[0-9]{10}", stamps[0])
        and abs(int(time.time()) - int(stamps[0])) <= 5
    ):
        expected = hmac.digest(secret.encode(), stamps[0].encode() + b":" + raw, "sha256").hex()
        for name, _, val in pieces:
            if name == "h1" and re.fullmatch("[0-9a-f]{64}", val) and hmac.compare_digest(expected, val):
                return json.loads(raw.decode("utf8"))
    raise accounts.Problem("Неверная подпись.", 403)
