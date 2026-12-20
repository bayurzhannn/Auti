"""Run against an empty temporary database with the real server, never a family site."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
NODE = Path(os.environ.get("QA_NODE", ROOT / "node_modules")).resolve()
OUTPUT = Path(os.environ.get("QA_REPORT", ROOT / "reports")).resolve()


def check(url, env):
    OUTPUT.mkdir(exist_ok=True)
    results = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(bypass_csp=True, reduced_motion="reduce")
        page.set_default_timeout(15000)
        page.set_viewport_size({"width": 412, "height": 823})
        # The static loading page can paint before the entry module arrives.
        # Block it once to test the actual first frame independently of network timing.
        page.route("**/app/static/platform.js", lambda route: route.abort(), times=1)
        page.goto(url)
        page.locator(".boot").wait_for()
        assert page.evaluate("document.body.getBoundingClientRect().top") == 0
        page.reload()
        page.locator("#signin").wait_for()
        assert page.evaluate("document.body.getBoundingClientRect().top") == 0
        page.add_script_tag(path=str(NODE / "axe-core/axe.min.js"))

        def visual(name):
            for width, height in [(375, 812), (768, 1024), (1280, 900)]:
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (name, width)
                page.screenshot(path=str(OUTPUT / f"{name}-{width}.png"))
            issues = page.evaluate("""async ()=> (await axe.run(document, {
                runOnly: {type:"tag",values:["wcag2a","wcag2aa","wcag21aa","wcag22aa"]}
            })).violations.map(v=>[v.impact,v.id,v.nodes.slice(0,4).map(n=>n.target)])""")
            results[name] = issues
            print(name, issues, flush=True)

        visual("login")
        page.click("#switch")
        visual("signup")
        page.fill("[name=login]", "testing")
        page.fill("[name=password]", "only test credentials")
        page.check("[name=adult]")
        start = time.monotonic()
        page.click("#signin [type=submit]")
        page.locator(".hero").wait_for()
        print("Registration + first library, ms", round((time.monotonic() - start) * 1000))
        visual("library")
        page.locator("[data-action=open]").first.click()
        page.locator(".editor").wait_for()
        visual("editor")
        page.locator("[data-action=play]").first.click()
        page.locator(".player").wait_for()
        visual("player")
        page.set_viewport_size({"width": 375, "height": 812})
        assert page.locator(".player button").evaluate_all("items=>items.every(n=>n.offsetHeight>=56)")
        for step in range(2, 6):
            start = time.monotonic()
            page.locator(".next").click()
            page.get_by_text(f"Шаг {step} из 5").wait_for()
            print("Next step, ms", round((time.monotonic() - start) * 1000))
        page.locator(".next").click()
        page.locator(".finale").wait_for()
        visual("finale")
        browser.close()
    (OUTPUT / "axe.json").write_text(json.dumps(results, indent=2), "utf8")
    if not os.environ.get("SKIP_LIGHTHOUSE"):
        dest = OUTPUT / "lighthouse.json"
        subprocess.run(
            [
                "node",
                str(NODE / "lighthouse/cli/index.js"),
                url,
                "--quiet",
                "--output=json",
                "--output-path=" + str(dest),
                "--only-categories=performance,accessibility,best-practices",
                "--chrome-flags=--headless --disable-gpu --disable-dev-shm-usage",
            ],
            check=True,
            env=env,
        )
        scores = json.loads(dest.read_text("utf8"))["categories"]
        print({k: v["score"] for k, v in scores.items()})
        for key, target in (("performance", 0.9), ("accessibility", 0.95), ("best-practices", 0.95)):
            assert scores[key]["score"] >= target, key
    assert not any(issue[0] in ("critical", "serious") for issues in results.values() for issue in issues)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}/"
        env = dict(
            os.environ,
            NEUROSTEP_STAGE="dev",
            NEUROSTEP_ORIGIN="",
            NEUROSTEP_DATA=folder,
            LOG_DIR=folder,
            HIBP_ENABLED="false",
            LLM_BACKEND="groq",
            GROQ_API_KEY="",
            HF_TOKEN="",
            OPENAI_API_KEY="",
            TTS_ENABLED="false",
            POLLINATIONS_API_KEY="",
            EVENTS_ENABLED="false",
            DIAGNOSTICS_ENABLED="false",
        )
        server = subprocess.Popen([sys.executable, "serve.py", "--port", str(port)], env=env, cwd=ROOT)
        try:
            for _ in range(80):
                try:
                    with urlopen(url + "health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.25)
            check(url, env)
        finally:
            server.terminate()
            server.wait(timeout=10)
