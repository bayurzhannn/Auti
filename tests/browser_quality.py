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


def check_paddle_checkout(page):
    """Exercise sandbox UI without loading the third-party checkout or using credentials."""
    preview = {
        "currency": "USD",
        "mode": "paddle_sandbox",
        "prices": {"month": 599, "year": 5999},
        "order": None,
        "active": False,
        "history": [],
        "until": None,
        "capacity": 8,
    }
    sequence = []
    destination = "https://sandbox.pay.paddle.io/hsc_example?transaction_id=txn_example"

    def respond(route):
        operation = route.request.url.rsplit("/", 1)[-1]
        data = route.request.post_data_json
        sequence.append(operation)
        if operation == "checkout":
            assert data["plan"] == "month" and data["renew"] and data["amount"] == 599
            preview["order"] = dict(
                id="purchase", plan="month", amount=599, status="pending", renew=True, url=destination
            )
        elif operation == "payment-status":
            assert data["order"] == "purchase"
            preview["order"].update(status="paid", url=None)
            preview.update(active=True, until=1924992000)
        elif operation == "cancel-invoice":
            assert data["order"] == "purchase"
            preview["order"].update(renew=False)
        route.fulfill(json=preview)

    routes = ["**/api/" + op for op in ("membership", "checkout", "payment-status", "cancel-invoice")]
    for path in routes:
        page.route(path, respond)
    page.click("[data-account=profile]")
    page.click("[data-account=membership]")
    page.fill(".membership [name=password]", "only test credentials")
    page.check("[name=renew]")
    page.click(".membership [type=submit]")
    page.locator(".bankLink").wait_for()
    assert page.get_attribute(".bankLink", "href") == destination
    assert page.get_attribute(".bankLink", "rel") == "noopener noreferrer"
    assert not page.locator("[data-plans], [data-pay=demo-payment]").count()
    page.click("[data-pay=payment-status]")
    page.locator("[data-plans]").wait_for()
    page.click("[data-pay=cancel-invoice]")
    page.get_by_text("Продление выключено.", exact=False).wait_for()
    page.click("#panel [data-close]")
    assert sequence == ["membership", "checkout", "payment-status", "cancel-invoice"]
    for path in routes:
        page.unroute(path, respond)


def check_own_photos(page, visual):
    """Without AI keys a new routine is finished step by step with the family's own photos."""
    words = ["Возьми лейку", "Подними лейку", "Наклони лейку", "Полей цветок", "Поставь лейку"]
    page.locator("[data-action=new]").first.click()
    page.fill("#title", "Полить цветок")
    page.click("[data-action=manual]")
    for index, word in enumerate(words):
        page.locator("#list input").nth(index).fill(word)
    page.click("[data-action=prepare]")
    page.locator(".photoGuide").wait_for()
    visual("own-photos")
    page.set_viewport_size({"width": 375, "height": 812})
    page.evaluate("scrollTo(0,0)")
    box = page.locator("[data-action=next_photo]").bounding_box()
    assert box["y"] + box["height"] <= 812
    assert not page.locator("[data-action=redraw]").count()
    for index in range(len(words)):
        page.get_by_text(f"Снимите шаг {index + 1}.", exact=False).wait_for()
        with page.expect_file_chooser() as chooser:
            page.click("[data-action=next_photo]")
        chooser.value.set_files(ROOT / "illustrations/cards/holder.jpg")
    page.locator("[data-action=play]").first.wait_for()
    assert not page.locator(".photoGuide").count()
    page.locator("[data-action=home]").first.click()
    page.locator(".hero").wait_for()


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
        page.click("[data-account=profile]")
        page.click("[data-account=membership]")
        page.locator(".membership form").wait_for()
        visual("membership")
        assert not page.is_checked("[name=renew]")
        page.check("[name=renew]")
        page.fill(".membership [name=password]", "only test credentials")
        page.click(".membership [type=submit]")
        page.click("[data-pay=demo-payment]")
        page.locator("[data-plans]").wait_for()
        page.click("[data-pay=cancel-invoice]")
        page.get_by_text("Продление выключено.", exact=False).wait_for()
        page.click("[data-plans]")
        page.click("[data-action=morning]")
        page.locator(".task").first.wait_for()
        page.click(".routines summary")
        page.select_option("#slot", "weekday")
        page.click("[data-action=template_save]")
        page.get_by_text("Распорядок сохранён.").wait_for()
        page.select_option("#slot", "weekend")
        page.click("[data-action=template_save]")
        page.locator(".savedPlan").nth(1).wait_for()
        visual("routines")
        page.click("[data-account=profile]")
        page.click("[data-account=membership]")
        page.click(".endDemo summary")
        page.click("[data-end-demo]")
        page.locator(".membership form").wait_for()
        page.click("#panel [data-close]")
        assert page.locator(".savedPlan").count() == 2
        assert page.locator("#slot option").count() == 2
        page.locator("[data-action=template_load]").first.click()
        page.click("[data-action=commit_plan]")
        page.get_by_text("План на сегодня обновлён.").wait_for()
        page.locator("[data-action=template_remove]").first.click()
        page.click("[data-action=commit_plan]")
        page.get_by_text("Распорядок удалён.", exact=False).wait_for()
        assert page.locator(".savedPlan").count() == 1
        page.click("nav [data-tab=home]")
        page.locator(".hero").wait_for()
        page.click("[data-account=profile]")
        page.click("[data-account=membership]")
        page.click("[data-dollar]")
        page.locator(".usdPlans").wait_for()
        visual("paddle")
        assert page.is_checked("[value=month]") and not page.is_checked("[name=renew]")
        page.check("[name=renew]")
        page.check("[value=year]")
        assert not page.is_checked("[name=renew]")
        assert "59,99" in page.locator("[data-price]").inner_text()
        page.fill(".membership [name=password]", "only test credentials")
        page.check("[name=renew]")
        page.click(".membership [type=submit]")
        page.click("[data-pay=demo-payment]")
        page.locator("[data-plans]").wait_for()
        page.reload()
        page.locator(".hero").wait_for()
        page.click("[data-account=profile]")
        page.click("[data-account=membership]")
        page.click("[data-pay=cancel-invoice]")
        page.get_by_text("Продление выключено.", exact=False).wait_for()
        page.click(".endDemo summary")
        page.click("[data-pay=demo-refund]")
        page.click("[data-tenge]")
        page.locator("[data-dollar]").wait_for()
        page.click("#panel [data-close]")
        check_paddle_checkout(page)
        page.add_script_tag(path=str(NODE / "axe-core/axe.min.js"))
        page.click("[data-account=profile]")
        page.click("[data-account=install]")
        page.locator("#install").wait_for()
        visual("install")
        page.click("#panel [data-close]")
        check_own_photos(page, visual)
        page.locator("[data-action=open]").first.click()
        page.locator(".editor").wait_for()
        visual("editor")
        page.locator("[data-action=play]").first.click()
        page.locator(".player").wait_for()
        visual("player")
        assert not page.locator("[data-account=membership], .membership, .routines").count()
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
            SUBSCRIPTION_MODE="demo",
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
