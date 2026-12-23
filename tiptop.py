"""Hosted TipTop Pay checkout for a dedicated Kazakhstan TEST terminal only."""

import base64
import hashlib
import hmac
from http.client import HTTPSConnection
import json
import os
import re
from urllib.parse import parse_qsl

import accounts
from common import failure


def credentials():
    public = os.getenv("TIPTOP_TEST_PUBLIC_ID")
    secret = os.getenv("TIPTOP_TEST_SECRET")
    if (
        not public
        or not re.fullmatch(r"test_api_[a-zA-Z0-9_-]+", public)
        or not secret
        or os.getenv("TIPTOP_TEST_TERMINAL_CONFIRMED") != "true"
    ):
        raise accounts.Problem("Тестовый терминал ещё не подключён.", 503)
    return public, secret


def request(path, body, key=None):
    public, secret = credentials()
    auth = base64.b64encode(f"{public}:{secret}".encode()).decode("ascii")
    headers = {"Authorization": "Basic " + auth, "Content-Type": "application/json"}
    if key:
        headers["X-Request-ID"] = key
    connection = HTTPSConnection("api.tiptoppay.kz", timeout=8)
    try:
        connection.request("POST", path, json.dumps(body).encode(), headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("payment response")
        result = json.loads(response.read(128000))
        if result.get("Success") is not True:
            raise ValueError("payment declined")
        return result.get("Model")
    except Exception as exc:
        failure("test checkout", exc)
        raise accounts.Problem("Банк не подтвердил операцию. Проверьте статус позже.", 503) from None
    finally:
        connection.close()


def hosted(order):
    payload = dict(
        Amount=order["amount"],
        Currency="KZT",
        AccountId=order["id"],
        InvoiceId=order["invoice"],
        Description="NeuroStep · Семья · тест на один месяц",
        RequireConfirmation=False,
        SendEmail=False,
        SendSms=False,
        CultureName="ru-RU",
    )
    if order["renew"]:
        payload["SubscriptionBehavior"] = "CreateMonthly"
    model = request("/orders/create", payload, order["invoice"])
    key = model.get("Id", "") if isinstance(model, dict) else ""
    if (
        not isinstance(key, str)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", key)
        or model.get("Url") != checkout_url(key)
        or model.get("Currency") != "KZT"
        or model.get("Amount") != order["amount"]
    ):
        raise accounts.Problem("Ссылка оплаты не прошла проверку.", 503)
    return key


def checkout_url(key):
    return "https://orders.tiptoppay.kz/d/" + key


def cancel(order):
    if order["status"] == "pending":
        if order["checkout"]:
            request("/orders/cancel", {"Id": order["checkout"]}, "cancel-" + order["invoice"])
    else:
        key = order["recurring"]
        if not key:
            # The first payment may arrive before the subscription notification.
            found = request("/subscriptions/find", {"accountId": order["id"]})
            matches = [
                s["Id"]
                for s in (found or [])
                if s.get("AccountId") == order["id"] and s.get("Status") in ("Active", "PastDue")
            ]
            if len(matches) != 1:
                raise accounts.Problem("Ожидаем подтверждения подписки. Повторите отмену позже.", 503)
            key = matches[0]
        request("/subscriptions/cancel", {"Id": key}, "stop-" + order["invoice"])


def verify(raw, signature):
    """Authenticate the exact form body before parsing it. Never log notification fields."""
    _, secret = credentials()
    mac = base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest())
    if not hmac.compare_digest(mac, signature):
        raise accounts.Problem("Неверная подпись.", 403)
    pairs = parse_qsl(
        raw.decode("utf8"), keep_blank_values=True, strict_parsing=True, max_num_fields=100, errors="strict"
    )
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate field")
    return dict(pairs)


def verified_payment(fields):
    reference = fields["TransactionId"]
    if not re.fullmatch(r"[1-9][0-9]{0,18}", reference):
        raise ValueError("transaction")
    model = request("/payments/get", {"TransactionId": int(reference)})
    if (
        not isinstance(model, dict)
        or model.get("TestMode") is not True
        or model.get("Status") != "Completed"
        or model.get("TransactionId") != int(reference)
        or model.get("Currency") != "KZT"
        or model.get("AccountId") != fields["AccountId"]
        or model.get("Amount") != float(fields["Amount"])
        or (model.get("InvoiceId") or "") != (fields.get("InvoiceId") or "")
        or (model.get("SubscriptionId") or "") != (fields.get("SubscriptionId") or "")
    ):
        raise ValueError("unconfirmed payment")
