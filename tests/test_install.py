"""Installable shell. Family data must never enter the browser's offline storage."""

import asyncio
from io import BytesIO
import json
import re

from PIL import Image

import webapp


def get(path):
    events = []
    requests = iter([{"type": "http.request", "body": b""}])

    async def receive():
        # File responses watch for a disconnect, so stay silent after the request itself.
        for item in requests:
            return item
        await asyncio.Event().wait()

    async def send(event):
        events.append(event)

    scope = {
        "type": "http",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "headers": [(b"host", b"127.0.0.1:8560")],
        "query_string": b"",
        "client": ("127.0.0.1", 1),
    }
    asyncio.run(webapp.app(scope, receive, send))
    body = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return events[0]["status"], dict(events[0]["headers"]), body


def test_manifest_and_icons():
    status, headers, body = get("/manifest.webmanifest")
    assert status == 200 and headers[b"content-type"].startswith(b"application/manifest+json")
    data = json.loads(body)
    assert data["name"] == "NeuroStep" and data["lang"] == "ru"
    assert data["start_url"] == data["scope"] == "/" and data["display"] == "standalone"
    purposes = set()
    for icon in data["icons"]:
        status, headers, raw = get(icon["src"])
        assert status == 200 and headers[b"content-type"] == b"image/png"
        size = int(icon["sizes"].split("x")[0])
        assert Image.open(BytesIO(raw)).size == (size, size)
        purposes.add((size, icon.get("purpose", "any")))
    assert {(192, "any"), (512, "any"), (512, "maskable")} <= purposes


def test_page_links_the_app():
    page = get("/")[2].decode()
    assert 'rel="manifest" href="/manifest.webmanifest"' in page
    touch = re.search(r'rel="apple-touch-icon" href="([^"]+)"', page)
    raw = Image.open(BytesIO(get(touch.group(1))[2]))
    # iOS paints transparent pixels black.
    assert raw.size == (180, 180) and raw.mode == "RGB"


def test_worker_covers_the_site_without_storing_family_data():
    status, headers, body = get("/sw.js")
    assert status == 200 and headers[b"content-type"].startswith(b"text/javascript")
    script = body.decode()
    listed = re.search(r"const FILES *= *(\[[^\]]*\])", script)
    files = json.loads(listed.group(1))
    assert files and all(f.startswith("/app/static/") for f in files)
    # Only the fixed list is stored. Responses are never added while the family uses the site.
    assert "cache.put" not in script and "/api" not in script
    for file in files:
        assert get(file)[0] == 200
    offline = get("/app/static/offline.html")[2].decode()
    assert "Нет связи" in offline and "<script" not in offline
