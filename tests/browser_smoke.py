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
import generator, matcher, image_gen, demo


def plan(messages, sample):
    time.sleep(.1)
    task = json.loads(messages[1]["content"])["task"]
    return json.dumps({"steps": demo.steps(task)})


def generate(prompt, seed, timeout):
    time.sleep(.15)
    scene = next(item for item in matcher.load_index().values() if prompt.endswith(item["image_prompt"]))
    path = matcher.BASE / scene["file"]
    with (Path("calls") / f"{seed}-{path.name}").open("x") as out:
        out.write(str(seed))
    return path.read_bytes()


generator._chat_groq = plan
image_gen._generate_hf = generate
exec(compile(Path("app.py").read_text(encoding="utf8"), "app.py", "exec"))
"""


def check(url, directory):
    quests = json.loads((directory / "illustrations/quests.json").read_text(encoding="utf8"))
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(reduced_motion="reduce")
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda resp: errors.append(resp.url) if resp.status >= 400 else None)
        page.set_default_timeout(20000)
        page.goto(url)
        page.locator(".hero").wait_for()

        def click(action):
            page.locator(f'[data-action="{action}"]').first.click()

        for title, steps in quests.items():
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
            page.locator("#auto").uncheck()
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
        browser.close()
    assert not errors, errors
    assert len(list((directory / "calls").iterdir())) == sum(map(len, quests.values())) + 1
    paths = list((directory / "library").glob("*/steps.json"))
    assert len(paths) == len(quests)
    for path in paths:
        saved = json.loads(path.read_text(encoding="utf8"))
        assert all(s["source"] == "generate" for s in saved["steps"])
        assert len(set(s["seed"] for s in saved["steps"])) == (2 if saved["task"] == next(iter(quests)) else 1)
    print(f"Passed {len(paths)} quests in Chrome")


def main(directory):
    for script in ROOT.glob("*.py"):
        shutil.copy(script, directory)
    shutil.copytree(ROOT / "static", directory / "static")
    shutil.copytree(ROOT / "illustrations", directory / "illustrations",
                    ignore=shutil.ignore_patterns("generated", "audio_cache"))
    (directory / ".streamlit").mkdir()
    shutil.copy(ROOT / ".streamlit/config.toml", directory / ".streamlit")
    (directory / "calls").mkdir()
    (directory / "fixture.py").write_text(STUBS, encoding="utf8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, LIBRARY_DIR="library", LOG_DIR="logs", LLM_BACKEND="groq",
               GROQ_API_KEY="mock", HF_TOKEN="mock", POLLINATIONS_API_KEY="", TTS_ENABLED="false",
               PYTHONPATH=str(directory))
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "fixture.py",
                               "--server.headless=true", "--server.address=127.0.0.1",
                               f"--server.port={port}", "--server.fileWatcherType=none"],
                              cwd=directory, env=env)
    try:
        for _ in range(40):
            try:
                with urlopen(url + "/_stcore/health", timeout=1):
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
