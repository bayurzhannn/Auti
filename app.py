"""NeuroStep — Streamlit session controller. Workers never touch session state."""
import base64
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import streamlit as st
from PIL import Image

import demo
import generator
import image_gen as art
import library
import tts
from common import BASE_DIR, atomic_write, failure
from schedule import schedule_pdf
from matcher import BASE, PLACEHOLDER, load_index, normalized, saved_picture
from validation import validate_step, validate_task

STATIC = BASE_DIR / "static"
st.set_page_config(page_title="NeuroStep", layout="wide", page_icon=str(STATIC / "star.svg"))


def asset(name):
    return (STATIC / name).read_text(encoding="utf8")


st.html(STATIC / "shell.css")
view = st.components.v2.component("neurostep", html='<main lang="ru"></main>',
                                  js=asset("view.js"), css=asset("style.css"))
ss = st.session_state


@st.cache_resource
def pool():
    return ThreadPoolExecutor(max_workers=12, thread_name_prefix="quest")


@st.cache_data(max_entries=120, show_spinner=False)
def encode(path, stamp, small):
    with Image.open(path) as im:
        im.thumbnail((380, 380) if small else (1024, 1024))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=92)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def picture(path, small=False):
    try:
        return encode(path, path.stat().st_mtime_ns, small)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        failure("read picture", exc)
        return encode(PLACEHOLDER, 0, small)


def home():
    for future in ss.get("jobs", {}).values():
        future.cancel()
    ss.update(screen="home", error="", jobs={}, title="", details="", directory=None,
              steps=[], images={}, seed=art.new_seed(), auto=True, notice="", choices={},
              index=0, revision=uuid4().hex, audio=None)


def row(step):
    return {**step, "id": uuid4().hex}


def label(step):
    return {k: step[k] for k in ("text", "tags", "image_prompt", "seed", "source") if k in step}


def open_quest(choice):
    home()
    if isinstance(choice, Path):
        ss.directory = choice
        ss.title, items = library.load_task(choice)
    else:
        ss.title, items = choice, demo.steps(choice)
    ss.steps = [row(s) for s in items]
    if isinstance(items[0].get("seed"), int):
        ss.seed = items[0]["seed"]
    for n, step in enumerate(ss.steps, 1):
        file = choice / f"step_{n}.jpg" if ss.directory else BASE / load_index()[demo.QUESTS[choice][n-1]]["file"]
        try:
            if ss.directory and step.get("source") != "upload":
                file = saved_picture(file)
            with Image.open(file) as source:
                source.verify()
            ss.images[step["id"]] = file
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            fallback = art.local(step, ss.seed)
            ss.images[step["id"]] = fallback.path
            step["source"] = fallback.source
            ss.notice = "В старом квесте нет части картинок. Проверьте местные замены."
    ss.screen = "preview"


def create(event):
    ss.title, ss.details = event["title"].strip(), event["details"].strip()
    validate_task(ss.title, ss.details)
    example = demo.find(ss.title)
    if example and not ss.details and not generator.available():
        open_quest(example)
    elif not generator.available():
        raise ValueError("Для произвольных задач добавьте ключ ИИ в .env. Без ключа выберите готовую задачу без деталей или составьте шаги вручную.")
    else:
        ss.jobs = {"plan": pool().submit(generator.split_task, ss.title, ss.details)}
        ss.screen = "loading"
        ss.deadline = time.monotonic() + 22


def sync(event):
    # Only accept identifiers already issued to this session. Paths stay server-side.
    old = {s["id"]: s for s in ss.steps}
    title, inputs = event["title"].strip(), event["rows"]
    if not 1 <= len(inputs) <= max(8, len(old)):
        raise ValueError("Оставьте от одного до восьми шагов.")
    updated = []
    for entry in inputs:
        step = old.pop(entry["id"], None)
        text = entry["text"].strip()
        if not step or step["text"] != text:
            step = row({"text": text, "tags": text.split()})
            for sample in load_index().values():
                if normalized(sample["text"]) == normalized(text):
                    step.update({k: sample[k] for k in ("tags", "image_prompt")})
                    break
        updated.append(step)
    ss.title, ss.steps = title, updated
    ss.images = {s["id"]: ss.images[s["id"]] for s in updated if s["id"] in ss.images}
    validate_task(ss.title)


def check_steps():
    for n, step in enumerate(ss.steps, 1):
        try:
            validate_step(step["text"])
        except ValueError as exc:
            raise ValueError(f"Шаг {n}. {exc}") from None


def prepare(redraw=None):
    check_steps()
    ss.notice = ""
    ss.deadline = time.monotonic() + 34
    for i, step in enumerate(ss.steps):
        if redraw is not None and i != redraw:
            continue
        if i == redraw or step["id"] not in ss.images or step.get("source") == "placeholder":
            seed = art.new_seed() if i == redraw else ss.seed
            ss.jobs[step["id"]] = pool().submit(art.generate_step_image, label(step), seed)
    if ss.jobs:
        ss.screen = "loading"


def poll():
    expired = time.monotonic() >= ss.deadline
    if "plan" in ss.jobs:
        job = ss.jobs["plan"]
        if not expired and not job.done():
            return
        ss.jobs.clear()
        ss.screen = "create"
        if not job.done():
            job.cancel()
            raise ValueError("ИИ не ответил вовремя. Попробуйте ещё раз.")
        ss.steps = [row(item) for item in job.result()]
        ss.screen = "preview"
        return
    for step in ss.steps:
        key = step["id"]
        job = ss.jobs.get(key)
        if not job or (not expired and not job.done()):
            continue
        del ss.jobs[key]
        try:
            if not job.done():
                job.cancel()
                raise TimeoutError()
            result = job.result()
        except Exception as exc:
            failure("render", exc)
            result = art.local(step, ss.seed, "Не удалось дождаться картинки.")
        step["retry"] = bool(result.warning)
        if result.warning:
            ss.notice = result.warning
        if key in ss.images and ss.images[key] != PLACEHOLDER and (result.warning or result.source == "local"):
            step["retry"] = True
            ss.notice = "Новой картинки нет. Сохранили прежнюю. Проверьте ключи или выберите свой файл."
            continue
        ss.images[key] = result.path
        step.update(seed=result.seed, source=result.source)
        if result.prompt:
            step["image_prompt"] = result.prompt
    if not ss.jobs:
        ss.screen = "preview"


def upload(index, payload):
    step = ss.steps[index]
    validate_step(step["text"])
    try:
        if len(payload) > 8_000_000:
            raise ValueError()
        image = art.checked(base64.b64decode(payload, validate=True))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=95)
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ValueError("Выберите корректную картинку PNG или JPEG.") from None
    path = art.CACHE_DIR / (uuid4().hex + ".jpg")
    atomic_write(path, buf.getvalue())
    step.update(source="upload", retry=False)
    ss.images[step["id"]] = path
    ss.notice = ""


def record(name):
    if ss.directory:
        try:
            library.stats(ss.directory, name)
        except (ValueError, OSError, TypeError) as exc:
            failure("stats", exc)


def start_voice():
    ss.audio = (pool().submit(tts.speak_step, ss.steps[ss.index]["text"])
                if tts.ENABLED else None)
    ss.voice_id = uuid4().hex


def save(play):
    check_steps()
    if any(step["id"] not in ss.images for step in ss.steps):
        prepare()
        return
    if any(s.get("source") == "placeholder" or ss.images[s["id"]] == PLACEHOLDER for s in ss.steps):
        raise ValueError("Замените пустые карточки перед показом ребёнку.")
    files = [ss.images[s["id"]] for s in ss.steps]
    if not ss.directory or ss.original != snapshot():
        ss.directory = library.save_task(ss.title, [label(s) for s in ss.steps], files, ss.directory)
        ss.images = {s["id"]: ss.directory / f"step_{n}.jpg" for n, s in enumerate(ss.steps, 1)}
        ss.original = snapshot()
    ss.notice = "Квест сохранён." if not play else ""
    if play:
        ss.index = 0
        ss.audio = None
        ss.screen = "player"
        if ss.auto:
            start_voice()


def snapshot():
    return (ss.title, [label(s) for s in ss.steps])


def dispatch(event):
    action = event["action"]
    if action == "home":
        home()
        return
    if action == "tick":
        if ss.screen == "loading":
            poll()
        return
    ss.error = ""
    if ss.screen == "home":
        if action == "new":
            ss.screen = "create"
        elif action == "open":
            open_quest(ss.choices[event["choice"]])
            ss.original = None if ss.notice else snapshot()
    elif ss.screen == "create":
        if action == "manual":
            ss.title = event["title"].strip()
            validate_task(ss.title)
            ss.steps = [row(dict(text="", tags=[])) for _ in range(5)]
            ss.screen = "preview"
        elif action == "create":
            create(event)
    elif ss.screen == "preview":
        ss.notice = ""
        if action == "delete" and ss.directory:
            library.delete_task(ss.directory)
            home()
            return
        sync(event)
        ss.auto = bool(event["auto"])
        if action == "redraw":
            prepare(event["index"])
        elif action == "upload":
            upload(event["index"], event["file"])
        elif action == "prepare":
            prepare()
        elif action == "print":
            check_steps()
            ss.download = base64.b64encode(schedule_pdf(ss.title, [s["text"] for s in ss.steps],
                                                          [ss.images[s["id"]] for s in ss.steps])).decode()
        elif action in ("save", "play"):
            save(action == "play")
    elif ss.screen == "player":
        if action == "edit":
            ss.screen = "preview"
        elif action == "voice":
            start_voice()
        elif action in ("next", "previous"):
            if event["index"] != ss.index:
                return
            if action == "previous":
                record(f"back_{ss.index + 1}")
            ss.index = max(0, ss.index + (1 if action == "next" else -1))
            ss.audio = None
            if ss.index == len(ss.steps):
                record("complete")
                ss.screen = "finale"
            elif ss.auto:
                start_voice()
    elif ss.screen == "finale" and action == "again":
        ss.index = 0
        ss.audio = None
        ss.screen = "player"
        if ss.auto:
            start_voice()


def handle():
    try:
        event = ss.neuro.action
        if event and event.get("revision") == ss.revision:
            dispatch(event)
    except (ValueError, RuntimeError) as exc:
        failure("input", exc)
        ss.error = str(exc) if type(exc) in (ValueError, RuntimeError) else "Проверьте введённые данные."
    except Exception as exc:
        failure("event", exc)
        ss.error = "Не удалось выполнить действие. Проверьте файлы и повторите попытку."
        if ss.screen == "loading":
            ss.jobs = {}
            ss.screen = "preview" if ss.steps else "create"


def cards():
    ss.choices = {}
    result = []
    for choice in [*library.list_tasks(), *demo.QUESTS]:
        saved = isinstance(choice, Path)
        try:
            if saved:
                name, items = library.load_task(choice)
                first = choice / "step_1.jpg"
                if items[0].get("source") != "upload":
                    first = saved_picture(first)
                if not first.is_file():
                    first = art.local(items[0], ss.seed).path
            else:
                name, items = choice, demo.steps(choice)
                first = BASE / load_index()[demo.QUESTS[name][0]]["file"]
            id = str(len(result))
            ss.choices[id] = choice
            result.append(dict(id=id, title=name, count=len(items), saved=saved, image=picture(first, True)))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            failure("library entry", exc)
            ss.error = "Один из квестов повреждён. Остальные можно открыть."
    return result


def model():
    out = dict(screen=ss.screen, title=ss.title, details=ss.details, notice=ss.notice,
               revision=ss.revision, auto=ss.auto, enabled=tts.ENABLED, online=generator.available())
    if ss.screen == "home":
        out["cards"] = cards()
    elif ss.screen == "loading":
        out.update(planning="plan" in ss.jobs, pending=len(ss.jobs), total=len(ss.steps))
    elif ss.screen == "preview":
        out["rows"] = [dict(id=s["id"], text=s["text"], retry=s.get("retry", False),
                            image=picture(ss.images[s["id"]], True) if s["id"] in ss.images else "",
                            missing=s.get("source") == "placeholder" or ss.images.get(s["id"]) == PLACEHOLDER)
                       for s in ss.steps]
        out["saved"] = bool(ss.directory)
        out["pdf"] = ss.pop("download", None)
        try:
            out["stats"] = library.stats(ss.directory) if ss.directory else {}
        except (OSError, ValueError) as exc:
            failure("stats", exc)
            out["stats"] = {}
            out["notice"] = "Статистика недоступна. Можно продолжить без неё."
    elif ss.screen == "player":
        step = ss.steps[ss.index]
        out.update(index=ss.index, total=len(ss.steps), text=step["text"],
                   image=picture(ss.images[step["id"]]), voice=ss.get("voice_id"))
        if ss.audio:
            if not ss.audio.done():
                out["waiting"] = True
            else:
                try:
                    path = ss.audio.result()
                    out["sound"] = base64.b64encode(path.read_bytes()).decode() if path else ""
                except Exception as exc:
                    failure("voice file", exc)
                    out["sound"] = ""
    return dict(out, error=ss.error)


if "revision" not in ss:
    home()
try:
    state = model()
except Exception as exc:
    failure("screen", exc)
    home()
    state = dict(screen="recovery", revision=ss.revision,
                 error="Не удалось открыть квест. Проверьте доступ к библиотеке.")
view(key="neuro", data=state, on_action_change=handle)
