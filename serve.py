"""Local pilot entrypoint. The proxy, when used, must run on the same machine."""
import argparse
from threading import Timer
import webbrowser

import uvicorn
from webapp import ORIGIN, app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8560)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    url = ORIGIN or f"http://127.0.0.1:{args.port}/"
    print("NeuroStep   " + url, flush=True)
    if args.open:
        Timer(1.2, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=bool(ORIGIN))


if __name__ == "__main__":
    main()
