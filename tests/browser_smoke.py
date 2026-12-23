"""Optional Chrome smoke test. Uses an isolated copy, deterministic providers and no user files."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STUBS = """
import json
import time
from pathlib import Path
import generator, matcher, image_gen, demo, reference


def plan(messages, sample):
    time.sleep(.1)
    task = json.loads(messages[1]["content"])["task"]
    steps = demo.steps(task)
    return json.dumps({"setting":"One familiar place in daylight.", "steps":[dict(s,safety_note="",final=i==len(steps)-1) for i,s in enumerate(steps)]})


def generate(prompt, seed, timeout):
    time.sleep(.15)
    scene = next(item for item in matcher.load_index().values() if prompt.endswith(item["image_prompt"]))
    path = matcher.BASE / scene["file"]
    with (Path("calls") / f"{seed}-{path.name}").open("x") as out:
        out.write(str(seed))
    return path.read_bytes()


def edit_series(payload):
    assert len(payload["images"]) == 1 and payload["images"][0]["image_url"].startswith("data:image/jpeg;base64,")
    assert all(step["text"] in payload["prompt"] for step in demo.steps("Почистить зубы"))
    with Path("one-request").open("x") as out:
        out.write("OK")
    return Path("illustrations/series/teeth.png").read_bytes()


import quality
quality.review = lambda image, text: json.dumps(dict(text=False,violence=False,sexual=False,face=False,anatomy=True,contact=True,matches=1.0))
reference.edit_api = edit_series
generator._chat_groq = plan
image_gen._generate_hf = generate
from webapp import app
"""


def check(url, directory):
    quests = json.loads((directory / "illustrations/quests.json").read_text(encoding="utf8"))
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(reduced_motion="reduce")
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda resp: errors.append(resp.url) if resp.status >= 400 else None)
        page.set_default_timeout(30000)
        expect.set_options(timeout=15000)
        def capture(name):
            if folder := os.getenv("SMOKE_SCREENS"):
                page.screenshot(path=str(Path(folder) / (name + ".png")))

        secret = "testing this pilot"
        page.goto(url)
        page.locator("#signin").wait_for()
        capture("welcome")
        page.set_viewport_size({"width": 375, "height": 812})
        capture("welcome-mobile")
        page.locator("#switch").click()
        page.fill("[name=login]", "pilot")
        page.fill("[name=password]", secret)
        page.check("[name=adult]")
        page.click("#signin [type=submit]")
        page.locator(".hero").wait_for()
        capture("library-mobile")
        page.set_viewport_size({"width": 1366, "height": 850})
        capture("library-desktop")
        page.click("[data-account=profile]")
        page.click("[data-account=feedback]")
        page.fill("#panel textarea", "Открылось на телефоне")
        page.click("#panel [type=submit]")
        expect(page.locator("#panelTitle")).to_contain_text("Спасибо")
        page.click("#panel [data-close]")
        assert not page.locator("[data-account=report]").count()
        page.click(".rail [data-account=logout]")
        page.click("#panel [type=submit]")
        page.locator("#signin").wait_for()
        subprocess.run([sys.executable, "manage.py", "organizer", "pilot"], cwd=directory,
                       env=dict(os.environ, NEUROSTEP_DATA="instance", LOG_DIR="logs"), check=True)
        page.fill("[name=login]", "pilot")
        page.fill("[name=password]", secret)
        page.click("#signin [type=submit]")
        page.locator(".hero").wait_for()
        page.reload()
        page.locator(".hero").wait_for()
        page.click("[data-account=profile]")
        page.click("[data-account=privacy]")
        page.fill("#panel [name=password]", secret)
        page.uncheck("#panel [name=local]")
        page.click("#panel [type=submit]")
        page.locator("#panel").wait_for(state="hidden")
        page.click("[data-account=profile]")
        page.click("[data-account=membership]")
        page.click("[data-forecast]")
        expect(page.locator("#estimate dd").last).to_have_text("194 025 ₸")
        page.fill("[name=cost]", "5000")
        expect(page.locator("#estimate dd").last).to_have_text("189 025 ₸")
        page.fill("[name=rate]", "101")
        expect(page.locator("#estimate")).to_contain_text("Проверьте значения")
        page.click("#panel [data-close]")
        page.click("[data-account=profile]")
        page.click("[data-account=report]")
        expect(page.locator("#responses")).to_contain_text("Открылось на телефоне")
        page.click("#panel [data-close]")

        def click(action):
            page.locator(f'[data-action="{action}"]').first.click()
            if action == "edit":
                page.fill("#panel [name=password]", secret)
                page.click("#panel [type=submit]")
                page.locator(".editor").wait_for()

        for title, steps in quests.items():
            print("Testing", title, flush=True)
            for width, height in [(375, 812), (768, 1024), (1280, 900)]:
                page.set_viewport_size({"width": width, "height": height})
                assert page.locator("main[lang]").evaluate("el=>el.scrollWidth<=el.offsetWidth")
            click("new")
            page.locator("#title").fill(title)
            click("create")
            expect(page.locator("article")).to_have_count(len(steps))
            click("prepare")
            page.locator("[data-action=play]").wait_for()
            if title == next(iter(quests)):
                click("redraw")
                page.locator(".skeleton").first.wait_for()
                page.locator("[data-action=play]").wait_for()
            page.locator("#voice").select_option("off")
            if page.locator("#review").count():
                page.locator("#review").check()
            click("play")
            for index in range(len(steps)):
                expect(page.locator(".player strong")).to_contain_text(f"Шаг {index+1} из")
                if index == 0:
                    page.set_viewport_size({"width": 375, "height": 812})
                    box = page.locator(".next").bounding_box()
                    assert box["height"] >= 56 and box["y"] + box["height"] <= 812
                click("next")
            page.locator(".finale").wait_for()
            click("again")
            page.locator(".player").wait_for()
            click("edit")
            click("home")
            click("open")
            expect(page.locator("#title")).to_have_value(title)
            click("home")
            page.locator(".hero").wait_for()
        click("open")
        page.locator("#title").fill("Тест черновика")
        expect(page.locator(".draftStatus")).to_contain_text("Черновик сохранён")
        page.reload()
        expect(page.locator("#title")).to_have_value("Тест черновика")
        click("duplicate")
        expect(page.locator("#title")).to_have_value("Тест черновика (копия)")
        with page.expect_file_chooser() as photo:
            click("upload")
        photo.value.set_files(directory / "illustrations/cards/holder.jpg")
        page.locator("#review").check()
        click("save")
        expect(page.locator("main")).to_contain_text("Квест сохранён.")
        click("ask_forget")
        page.locator(".forget [data-action=cancel]").click()
        click("ask_forget")
        click("forget_photo")
        expect(page.locator("main")).to_contain_text("Фото и версии удалены")
        click("delete")
        click("confirm")
        page.locator(".recycle").wait_for()
        page.locator(".search input").fill("зубная щетка")
        expect(page.locator(".quest").first).to_be_visible()
        page.locator(".search input").fill("")
        # A family can inspect and personalize the entire offline template.
        page.locator("[data-filter=ready]").click()
        click("open")
        expect(page.locator("article")).to_have_count(5)
        old_image = page.locator(".thumbnail img").first.get_attribute("src")
        page.locator("[name=color][value=blue]").check()
        expect(page.locator(".thumbnail img").first).not_to_have_attribute("src", old_image)
        blue = page.locator(".thumbnail img").first.get_attribute("src")
        page.locator("[name=format][value=symbols]").check()
        expect(page.locator(".thumbnail img").first).not_to_have_attribute("src", blue)
        click("inspect")
        click("nextPic")
        expect(page.locator(".inspect h2")).to_contain_text("Шаг 2")
        page.locator(".inspect [data-action=cancel]").click()
        click("play")
        click("next")
        expect(page.locator(".player strong")).to_contain_text("Шаг 2")
        page.reload()
        expect(page.locator(".player strong")).to_contain_text("Шаг 2")
        capture("child-mobile")
        click("help")
        expect(page.locator(".pause")).to_contain_text("Позови взрослого")
        click("continue")
        click("pause")
        expect(page.locator(".pause h1")).to_contain_text("Пауза")
        click("edit")
        expect(page.locator("[data-action=play]").first).to_contain_text("Продолжить с шага 2")
        click("play")
        expect(page.locator(".player strong")).to_contain_text("Шаг 2")
        click("edit")
        expect(page.locator("[name=format][value=symbols]")).to_be_checked()
        click("home")
        page.locator("nav [data-tab=day]").click()
        click("morning")
        expect(page.locator(".task")).to_have_count(4)
        with page.expect_download() as printed:
            click("day_pdf")
        assert printed.value.path().read_bytes().startswith(b"%PDF")
        page.locator("nav [data-tab=progress]").click()
        page.locator("[data-observation]").first.select_option("hint")
        expect(page.locator("[data-observation] option[value=hint][selected]")).to_have_count(1)
        page.locator("nav [data-tab=home]").click()
        page.set_viewport_size({"width": 375, "height": 812})
        click("ref_example")
        expect(page.locator(".proofCard img")).to_have_count(6)
        assert page.locator("main[lang]").evaluate("el=>el.scrollWidth<=el.offsetWidth")
        click("ref_example")
        expect(page.locator(".proofCard img")).to_have_count(5)
        click("ref_exit")
        click("ref_start")
        assert "ChatGPT" not in page.locator(".reference").inner_text()
        assert page.locator("[data-action=ref_sheet]").count() == 0
        with page.expect_file_chooser() as chooser:
            click("ref_upload")
        chooser.value.set_files(directory / "static/room.png")
        page.locator("#swatchPhoto").wait_for()
        expect(page.locator("[value=cloud]")).to_be_checked()
        click("ref_generate")
        expect(page.locator(".error")).to_contain_text("согласие")
        assert not (directory / "one-request").exists()
        page.locator("#consent").check()
        click("ref_generate")
        expect(page.locator(".proofCard img")).to_have_count(5)
        assert (directory / "one-request").read_text() == "OK"
        click("ref_back")
        expect(page.locator("#consent")).not_to_be_checked()
        assert page.locator("main[lang]").evaluate("el=>el.scrollWidth<=el.offsetWidth")
        page.locator("[name=method][value=colors]").check()
        page.locator("[data-layer=brush] input").fill("#138d75")
        click("ref_generate")
        expect(page.locator(".proofCard img")).to_have_count(5)
        expect(page.locator(".actionScale [data-percent='100']")).to_have_attribute("aria-pressed", "true")
        page.locator("#copyName").fill("Щётка дома")
        page.locator("#confirmPhotos").check()
        page.locator(".actionScale [data-percent='82']").click()
        expect(page.locator(".actionScale [data-percent='82']")).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".proofCard img")).to_have_count(5)
        expect(page.locator("#copyName")).to_have_value("Щётка дома")
        expect(page.locator("#confirmPhotos")).not_to_be_checked()
        assert page.locator("main[lang]").evaluate("el=>el.scrollWidth<=el.offsetWidth")
        click("ref_commit")
        expect(page.locator(".error")).to_contain_text("подтверждение")
        page.locator("#confirmPhotos").check()
        click("ref_play")
        expect(page.locator(".player strong")).to_contain_text("Шаг 1")
        click("edit")
        page.locator(".editor").wait_for()
        page.locator(".exportBox summary").click()
        with page.expect_download() as file:
            click("portable")
        target = directory / "practice.html"
        file.value.save_as(target)
        page = browser.new_page(offline=True, viewport={"width": 375, "height": 812})
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda r: errors.append(r.url[:100]) if r.url.startswith("http") else None)
        page.goto(target.as_uri())
        click("pause")
        click("continue")
        click("next")
        page.reload()
        expect(page.locator(".player strong")).to_contain_text("Шаг 1")
        click("next")
        click("help")
        click("continue")
        click("previous")
        for i in range(5):
            expect(page.locator(".player strong")).to_contain_text(f"Шаг {i+1} из 5")
            assert page.locator(".scene").evaluate("i=>i.decode().then(()=>i.naturalWidth)") == 1024
            click("next")
        page.locator(".finale").wait_for()
        click("again")
        expect(page.locator(".player strong")).to_contain_text("Шаг 1")
        browser.close()
    assert not errors, errors
    assert len(list((directory / "calls").iterdir())) == sum(map(len, quests.values())) + 1
    paths = list((directory / "instance/families").glob("*/library/*/steps.json"))
    deleted = [path for path in paths if path.parent.name.startswith(".deleted-")]
    assert len(deleted) == 1 and json.loads(deleted[0].read_text("utf8"))["task"] == "Тест черновика (копия)"
    paths = [p for p in paths if p not in deleted]
    assert len(paths) == len(quests) + 2
    from_photo = 0
    personalized = 0
    for path in paths:
        saved = json.loads(path.read_text(encoding="utf8"))
        if all(s.get("source") == "reference" and s.get("reviewed") for s in saved["steps"]):
            from_photo += 1
            continue
        if all(s.get("color") == "blue" for s in saved["steps"]):
            personalized += 1
            assert all(s["source"] == "local" for s in saved["steps"])
            continue
        assert all(s["source"] == "generate" for s in saved["steps"])
        assert len(set(s["seed"] for s in saved["steps"])) == (2 if saved["task"] == next(iter(quests)) else 1)
    assert personalized == from_photo == 1
    print(f"Passed {len(quests)} generated quests plus personal, one-photo and offline flows in Chrome")


def main(directory):
    for script in ROOT.glob("*.py"):
        shutil.copy(script, directory)
    shutil.copy(ROOT / "legal.html", directory)
    shutil.copytree(ROOT / "migrations", directory / "migrations")
    shutil.copytree(ROOT / "static", directory / "static")
    shutil.copytree(ROOT / "illustrations", directory / "illustrations",
                    ignore=shutil.ignore_patterns("generated", "audio_cache"))
    (directory / "calls").mkdir()
    (directory / "fixture.py").write_text(STUBS, encoding="utf8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, NEUROSTEP_STAGE="dev", CLAMD_HOST="", HIBP_ENABLED="false", NEUROSTEP_DATA="instance", NEUROSTEP_ORIGIN="", LIBRARY_DIR="library", LOG_DIR="logs", LLM_BACKEND="groq",
               GROQ_API_KEY="mock", HF_TOKEN="mock", VISION_MODEL="mock", POLLINATIONS_API_KEY="", TTS_ENABLED="false",
               PHOTO_NO_TRAINING_VERIFIED="true", REFERENCE_CLOUD_ENABLED="true", OPENAI_API_KEY="fixture-only", PYTHONPATH=str(directory))
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "fixture:app",
                               "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
                              cwd=directory, env=env)
    try:
        for _ in range(40):
            try:
                with urlopen(url + "/health", timeout=1):
                    break
            except OSError:
                time.sleep(.25)
        check(url, directory)
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
