"""Local pilot entrypoint. The proxy, when used, must run on the same machine."""

import argparse
from threading import Timer
import webbrowser

import uvicorn
import os
from getpass import getpass


def sandbox():
    if os.getenv("NEUROSTEP_STAGE", "dev") != "dev" or os.getenv("NEUROSTEP_ORIGIN"):
        raise SystemExit("Мастер доступен только для локального тестирования.")
    os.environ.update(
        SUBSCRIPTION_MODE="paddle_sandbox",
        NEUROSTEP_DATA="instance/paddle-sandbox",
        NEUROSTEP_ORIGIN="",
        EVENTS_ENABLED="false",
        DIAGNOSTICS_ENABLED="false",
    )
    import accounts
    import paddle_api

    print("Paddle Sandbox · тестовые платежи. Используйте отдельный тестовый аккаунт семьи.")
    print("Инструкция в docs/PADDLE.md. Ключ действует в памяти сервера до закрытия окна.")
    link = input("Ссылка Hosted Checkout (Copy Paddle URL) — ")
    try:
        paddle_api.configure_local(getpass("Ключ Paddle Sandbox (ввод скрыт) — "), link)
    except accounts.Problem as exc:
        raise SystemExit(str(exc)) from None
    print("Тестовый ключ подтверждён.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8560)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--paddle-sandbox", action="store_true")
    args = parser.parse_args()
    if args.paddle_sandbox:
        sandbox()
    from webapp import ORIGIN, app

    url = ORIGIN or f"http://127.0.0.1:{args.port}/"
    print("NeuroStep   " + url, flush=True)
    if args.open:
        Timer(1.2, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=bool(ORIGIN))


if __name__ == "__main__":
    main()
