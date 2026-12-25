"""NeuroStep — family session controller. Workers never touch session state."""
import base64
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import date
from uuid import uuid4

from functools import lru_cache
from workspace import Session, WorkerPool
from PIL import Image, ImageOps

import accounts
import clips
import demo
import offline
import family
import privacy
import reference
import series
from photo_draft import Draft, PERSONAL
import visuals
import generator
import image_gen as art
import library
import registry
import editor
import workspace
import tts
from common import atomic_write, failure
from schedule import schedule_pdf
from matcher import BASE, PLACEHOLDER, load_index, normalized, saved_picture
from validation import validate_step, validate_task

ss = Session()


@lru_cache(maxsize=1)
def pool():
    return WorkerPool(ThreadPoolExecutor(max_workers=8, thread_name_prefix="quest"))


@lru_cache(maxsize=120)
def encode(path, stamp, small):
    with Image.open(path) as im:
        side = 380 if small is True else (640 if small == "review" else 1024)
        im.thumbnail((side, side))
        rgb = im.convert("RGB")
        for quality in (84, 70, 54, 38, 22):
            buf = io.BytesIO()
            rgb.save(buf, "WEBP", quality=quality, method=0)
            if buf.tell() <= 200000:
                return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
        rgb.thumbnail((640,640))
        buf = io.BytesIO()
        rgb.save(buf,"WEBP",quality=36)
        return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def picture(path, small=False):
    try:
        digest = privacy.inspect_file(path)
        return encode(path, digest, small)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        failure("read picture", exc)
        return encode(PLACEHOLDER, 0, small)


def home():
    if ss.get("draft"):
        ss.draft.cancel()
    ss.draft = None
    for future in ss.get("jobs", {}).values():
        future.cancel()
    try:
        prefs = family.read()["settings"]
    except OSError as exc:
        failure("settings", exc)
        prefs = family.DEFAULTS.copy()
    ss.update(uid="", tab="home", prefs=prefs, color=prefs["color"], model_teeth=prefs["model"],
              room="", paused="", resuming=0, voice=prefs["voice"], screen="home", error="", jobs={}, title="", details="", directory=None,
              steps=[], images={}, versions={}, uploads={}, clips={}, symbols=prefs["symbols"], seed=art.new_seed(), auto=prefs["voice"]=="auto", notice="", choices={},
              index=0, revision=uuid4().hex, audio=None)


def row(step):
    return {**step, "id": uuid4().hex}


def label(step):
    keys = ("text", "tags", "image_prompt", "seed", "source", "color", "model", "room",
            "setting", "safety_note", "final", "trace", "history", "reviewed", "clip", "clip_reviewed")
    return {**{k: step[k] for k in keys if k in step}, "symbols": ss.symbols}


def displayed(step):
    photo = ss.images.get(step["id"])
    if ss.symbols and photo and photo != PLACEHOLDER:
        return visuals.symbol_for(photo, step) or photo
    return photo


def remove_clip(step):
    step.pop("clip", None)
    step.pop("clip_reviewed", None)
    ss.clips.pop(step["id"], None)


def needs_review(step):
    photo = ss.images.get(step["id"])
    if not photo or photo == PLACEHOLDER:
        return False
    return (privacy.review_needed(photo, step) or
            (bool(step.get("clip")) and step.get("clip_reviewed") != step["clip"]))


def previous_frame(step):
    identifier = step["id"]
    current = ss.images.get(identifier)
    if not current or current == PLACEHOLDER or step.get("clip"):
        return
    versions = ss.versions.setdefault(identifier, [])
    description = {k: step[k] for k in ("image_prompt", "seed", "trace", "source", "color", "model") if k in step}
    description["checksum"] = privacy.inspect_file(current)
    versions.insert(0, (current, description))
    del versions[3:]
    step["history"] = [metadata for _, metadata in versions]


def undo_frame(step):
    versions = ss.versions.get(step["id"])
    if not versions:
        raise ValueError("Предыдущая версия недоступна.")
    path, metadata = versions[0]
    if privacy.inspect_file(path) != metadata.get("checksum"):
        raise ValueError("Предыдущий кадр изменился.")
    versions.pop(0)
    previous_frame(step)
    for key in ("trace", "source", "image_prompt", "seed", "reviewed", "color", "model"):
        step.pop(key, None)
    remove_clip(step)
    step.update({k: v for k, v in metadata.items() if k != "checksum"})
    step["history"] = [meta for _, meta in versions]
    ss.images[step["id"]] = path
    ss.notice = "Вернули прежний кадр. Проверьте его и сохраните квест."


def set_brush(color, model):
    if color not in family.COLORS:
        raise ValueError("Выберите цвет щётки.")
    ss.color, ss.model_teeth = color, bool(model)
    for step in ss.steps:
        if step.get("source") not in PERSONAL:
            path = visuals.adapt(step, color, ss.model_teeth)
            if path:
                ss.images[step["id"]] = path


def open_quest(choice):
    tab = ss.tab
    home()
    ss.tab = tab
    ss.uid = family.key(choice)
    if isinstance(choice, Path):
        ss.directory = choice
        ss.title, items = library.load_task(choice)
    else:
        ss.title, items = choice, demo.steps(choice)
    ss.steps = [row(s) for s in items]
    ss.room = items[0].get("room", "")
    ss.symbols = bool(items[0].get("symbols", ss.prefs["symbols"]))
    if isinstance(items[0].get("seed"), int):
        ss.seed = items[0]["seed"]
    for step in items:
        if step.get("color") in family.COLORS:
            ss.color = step["color"]
            ss.model_teeth = bool(step.get("model"))
            break
    for n, step in enumerate(ss.steps, 1):
        file = choice / f"step_{n}.jpg" if ss.directory else BASE / load_index()[demo.QUESTS[choice][n-1]]["file"]
        try:
            if ss.directory:
                ss.versions[step["id"]] = [
                    (choice / "history" / f"{n}-{i}.jpg", meta)
                    for i, meta in enumerate(step.get("history", [])[:3], 1)]
                file = saved_picture(file)
            digest = privacy.inspect_file(file)
            if step.get("clip") and ss.directory:
                video = choice / f"step_{n}.webp"
                try:
                    clips.checked_bytes(video, step["clip"])
                    ss.clips[step["id"]] = video
                except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
                    failure("stored clip", exc)
                    remove_clip(step)
                    ss.notice = "Видео недоступно. Для этого шага оставлен первый кадр."
            if digest in privacy.approved() and step.get("source") not in PERSONAL:
                sample = load_index().get(file.stem)
                if sample:
                    step["image_prompt"] = sample["image_prompt"]
                file = visuals.adapt(step, ss.color, ss.model_teeth) or file
            ss.images[step["id"]] = file
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            failure("stored card", exc)
            remove_clip(step)
            fallback = art.local(step, ss.seed)
            ss.images[step["id"]] = fallback.path
            step["source"] = fallback.source
            ss.notice = "Некоторые кадры скрыты или недоступны. Проверьте замены перед началом."
    pos = family.read()["resume"].get(ss.uid, 0)
    ss.resuming = pos if isinstance(pos, int) and 0 < pos < len(items) else 0
    if ss.notice and ss.directory:
        # Keep every original file if a stored image had to be hidden or replaced.
        ss.directory = None
        ss.uid = ""
        ss.title = ss.title[:72] + " (копия)"
        ss.notice += " Сохранение создаст отдельную копию."
    ss.screen = "preview"
    ss.original = None if ss.notice else snapshot()
    ss.opened_hash = registry.checksum(ss.directory/"steps.json") if ss.directory else None


def create(event):
    ss.title, ss.details = event["title"].strip(), event["details"].strip()
    from validation import risk
    if risk(ss.title + " " + ss.details):
        ss.screen = "safety"
        ss.title, ss.details = "", ""
        return
    validate_task(ss.title, ss.details)
    example = demo.find(ss.title)
    ss.room = event.get("room", "")
    color = visuals.brush_color(ss.details)
    if example and not generator.available() and (not ss.details or
            (color and example == "Почистить зубы")):
        open_quest(example)
        if color:
            set_brush(color, ss.model_teeth)
            ss.notice = "Выбрана готовая серия в мятной ванной. Другие детали можно заменить своими фото."
    elif not generator.available():
        raise ValueError("Для произвольных задач добавьте ключ ИИ в .env. Без ключа выберите готовую задачу без деталей или составьте шаги вручную.")
    else:
        ss.jobs = {"plan": pool().submit(generator.split_task, ss.title, ss.details, ss.room)}
        ss.screen = "loading"
        ss.deadline = time.monotonic() + 22


def sync(event, *, unfinished=False):
    # Only accept identifiers already issued to this session. Paths stay server-side.
    old = {s["id"]: s for s in ss.steps}
    title, inputs = event["title"].strip(), event["rows"]
    if not 1 <= len(inputs) <= max(8, len(old)):
        raise ValueError("Оставьте от одного до восьми шагов.")
    updated = []
    for entry in inputs:
        step = old.pop(entry["id"], None)
        text = entry["text"].strip()
        if step and step["text"] != text and step.get("source") in PERSONAL:
            step.update(text=text, tags=text.split())
            step.pop("image_prompt", None)
            ss.resuming = 0
        if not step or step["text"] != text:
            step = row({"text": text, "tags": text.split(), "room": ss.room})
            if old_setting := next((s.get("setting") for s in ss.steps if s.get("setting")), None):
                step["setting"] = old_setting
            if visuals.dental_id(step):
                visuals.adapt(step, ss.color, ss.model_teeth)
            for sample in load_index().values():
                if normalized(sample["text"]) == normalized(text):
                    if not visuals.dental_id(step):
                        step.update({k: sample[k] for k in ("tags", "image_prompt")})
                    break
        updated.append(step)
    if [s["id"] for s in updated] != [s["id"] for s in ss.steps]:
        ss.resuming = 0
    ss.title, ss.steps = title, updated
    ss.images = {s["id"]: ss.images[s["id"]] for s in updated if s["id"] in ss.images}
    ss.uploads = {k: entry for k, entry in ss.get("uploads", {}).items() if k in ss.images}
    ss.clips = {k: path for k, path in ss.clips.items() if k in ss.images}
    if not unfinished:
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
    if "clip" in ss.jobs:
        job = ss.jobs["clip"]
        if not expired and not job.done():
            return
        ss.screen = "preview"
        ss.jobs.clear()
        if not job.done():
            job.cancel()
            raise ValueError("Проверка заняла слишком много времени. Возьмите ролик покороче.")
        poster, clip, digest = job.result()
        step = ss.steps[ss.clip_index]
        remove_clip(step)
        step.pop("reviewed", None)
        step.update(clip=digest, source="upload", retry=False)
        ss.images[step["id"]] = poster
        ss.clips[step["id"]] = clip
        ss.notice = f"Шаг {ss.clip_index + 1}. Откройте видео и проверьте весь повтор перед показом."
        return
    if "plan" in ss.jobs:
        job = ss.jobs["plan"]
        if not expired and not job.done():
            return
        ss.jobs.clear()
        ss.screen = "create"
        if not job.done():
            job.cancel()
            raise ValueError("ИИ не ответил вовремя. Попробуйте ещё раз.")
        ss.steps = [row(dict(item, room=ss.room)) for item in job.result()]
        ss.color = visuals.brush_color(ss.details) or ss.color
        for step in ss.steps:
            if visuals.dental_id(step):
                # Custom scenes retain the room and object description supplied by the family.
                if ss.details and not visuals.brush_color(ss.details):
                    continue
                visuals.adapt(step, ss.color, ss.model_teeth)
        ss.screen = "preview"
        if not art.available():
            # Nothing to generate. Match ready cards now and leave only the missing photos to the adult.
            prepare()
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
            ss.notice = result.warning + (" Можно перерисовать позже." if art.available() else "")
        if key in ss.images and ss.images[key] != PLACEHOLDER and (result.warning or result.source == "local"):
            step["retry"] = True
            ss.notice = "Новой картинки нет. Сохранили прежнюю. Проверьте ключи или выберите свой файл."
            continue
        previous_frame(step)
        step.pop("reviewed", None)
        step.pop("trace", None)
        if result.trace:
            step["trace"] = result.trace
        remove_clip(step)
        ss.images[key] = result.path
        step.update(seed=result.seed, source=result.source)
        if result.prompt:
            step["image_prompt"] = result.prompt
    if not ss.jobs:
        ss.screen = "preview"


def upload(index, payload):
    step = ss.steps[index]
    validate_step(step["text"])
    raw = reference.read_photo(payload)
    with Image.open(io.BytesIO(raw)) as src:
        image = ImageOps.pad(src, (1024, 1024), color="white")
        checked = reference.jpeg(art.checked(image))
    path = art.cache_dir() / (uuid4().hex + ".jpg")
    privacy.inspect_image(image)
    atomic_write(path, checked)
    digest = privacy.inspect_file(path)
    # Keep the sanitised view in the session, outside the serialised step.
    # Never re-detect landmarks on a padded and repeatedly compressed thumbnail.
    previous_frame(step)
    step.pop("trace", None)
    ss.uploads[step["id"]] = (digest, raw)
    step.pop("reviewed", None)
    remove_clip(step)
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


def confirm_frames(approved, *, personal_only=False):
    for item in ss.steps:
        if personal_only and item.get("source") not in PERSONAL:
            continue
        path = ss.images.get(item["id"])
        if not path or path == PLACEHOLDER or item.get("source") == "placeholder":
            raise ValueError("Сначала добавьте картинки для всех шагов.")
        if item.get("clip"):
            clips.checked_bytes(ss.clips.get(item["id"]), item["clip"])
        if needs_review(item):
            if not approved:
                raise ValueError("Проверьте, что на всех кадрах нет лиц, и подтвердите просмотр.")
            digest = privacy.inspect_file(path)
            if ss.shown.get(item["id"]) != digest:
                raise ValueError("Кадр изменился. Проверьте картинки заново.")
            item["reviewed"] = digest
            if item.get("clip"):
                item["clip_reviewed"] = item["clip"]


def progress(action, value=None):
    try:
        family.change(action, ss.uid, value)
    except (ValueError, OSError) as exc:
        failure("progress", exc)


def save(play, event):
    check_steps()
    if any(step["id"] not in ss.images for step in ss.steps):
        prepare()
        return
    confirm_frames(event.get("review") is True)
    files = [ss.images[s["id"]] for s in ss.steps]
    if not ss.directory or ss.original != snapshot():
        ss.directory = library.save_task(ss.title, [label(s) for s in ss.steps], files, ss.directory,
                                         clips=[ss.clips.get(s["id"]) for s in ss.steps],
                                         versions=[ss.versions.get(s["id"], []) for s in ss.steps])
        ss.versions = {step["id"]: [(ss.directory / "history" / f"{i}-{n}.jpg", meta)
                                    for n, meta in enumerate(step.get("history", []), 1)]
                       for i, step in enumerate(ss.steps, 1)}
        ss.clips = {s["id"]: ss.directory / f"step_{n}.webp" for n, s in enumerate(ss.steps, 1)
                    if s.get("clip")}
        ss.images = {s["id"]: ss.directory / f"step_{n}.jpg" for n, s in enumerate(ss.steps, 1)}
        ss.original = snapshot()
        ss.opened_hash = registry.checksum(ss.directory/"steps.json")
        current = family.key(ss.directory)
        if ss.uid and current != ss.uid:
            progress("migrate", current)
        ss.uid = current
    ss.notice = "Квест сохранён." if not play else ""
    if play:
        ss.index = ss.resuming if event.get("resume") else 0
        ss.audio = None
        ss.screen = "player"
        progress("resume", ss.index)
        if ss.auto:
            start_voice()


def snapshot():
    return (ss.title, [label(s) for s in ss.steps])


def forget_photo(event):
    """Remove only the selected saved step, including its history and redundant cache files."""
    directory = ss.directory
    ident = event.get("step_id")
    if (not directory or event.get("confirm") is not True or ss.original != snapshot()
            or event.get("title") != ss.title
            or event.get("rows") != [{"id":s["id"],"text":s["text"]} for s in ss.steps]):
        raise ValueError("Сначала сохраните изменения или откройте квест заново.")
    pos = next((i for i,s in enumerate(ss.steps) if s["id"] == ident), None)
    if pos is None:
        raise ValueError("Выберите сохранённый шаг.")
    with library._lock:
        library._check(directory)
        if ss.get("opened_hash") != registry.checksum(directory/"steps.json"):
            raise ValueError("Квест изменился. Откройте его заново.")
        title, steps = library.load_task(directory)
        index = pos+1
        item = steps[pos]
        if item.get("source") not in PERSONAL and not item.get("history") and not item.get("clip"):
            raise ValueError("Для этого шага нет личных материалов.")
        originals = [directory/f"step_{index}.{ext}" for ext in ("jpg","webp")]
        originals.extend((directory/"history").glob(f"{index}-*.jpg"))
        hashes = {registry.checksum(p) for p in originals if p.is_file() and not p.is_symlink()}
        images = [directory/f"step_{n}.jpg" for n in range(1,len(steps)+1)]
        videos = [directory/f"step_{n}.webp" for n in range(1,len(steps)+1)]
        for key in ("clip","clip_reviewed","reviewed","trace","history","seed","color","model"):
            item.pop(key,None)
        result = art.local(item,ss.seed)
        item["source"] = result.source
        images[pos] = result.path
        history = [[(directory/"history"/f"{n}-{ver}.jpg",m)
                    for ver,m in enumerate(s.get("history",[]),1)] for n,s in enumerate(steps,1)]
        library.save_task(title,steps,images,directory,clips=videos,versions=history)
        editor.clear()
        open_quest(directory)
        # Replaced step files are removed by save_task. Identical independent saved quests stay intact.
        cache = art.cache_dir()
        if cache.is_dir() and not cache.is_symlink():
            for file in cache.iterdir():
                if (file.suffix in (".jpg",".webp",".png") and not file.is_symlink()
                        and file.is_file() and registry.checksum(file) in hashes):
                    file.unlink(missing_ok=True)
                    file.with_suffix(".json").unlink(missing_ok=True)
        ss.notice = "Фото и версии удалены из этого шага. Проверьте замену перед занятием."


def start_reference(from_home=False, *, photo_step=None):
    check_steps()
    if any(needs_review(s) for s in ss.steps if s.get("source") in PERSONAL):
        raise ValueError("Сначала проверьте и сохраните загруженные фото и видео.")
    if not Draft.targets(ss.steps):
        raise ValueError("У каждого шага уже есть личное фото или видео.")
    draft = Draft(from_home, local_only=photo_step is not None)
    if photo_step is not None:
        if photo_step.get("source") != "upload" or photo_step.get("clip"):
            raise ValueError("Выберите своё фото без видео.")
        if not draft.modes(draft.targets(ss.steps)):
            raise ValueError("Для этих шагов нет готовых фотографий действий. Добавьте свои фото в редакторе.")
        photo = ss.images[photo_step["id"]]
        digest = privacy.inspect_file(photo)
        if digest != ss.shown.get(photo_step["id"]):
            raise ValueError("Фото изменилось. Проверьте его ещё раз.")
        cached, raw = ss.get("uploads", {}).get(photo_step["id"], (None, None))
        if cached == digest:
            draft.set_photo(None, pool(), checked_photo=raw)
        else:
            draft.set_photo(base64.b64encode(photo.read_bytes()).decode("ascii"), pool())
    ss.draft = draft
    ss.screen = "reference"


def reference_action(event):
    action = event["action"]
    draft = ss.draft
    if action == "ref_exit":
        draft.cancel()
        ss.draft = None
        if draft.from_home:
            home()
        else:
            ss.screen = "preview"
        return
    if action == "ref_back":
        draft.cancel()
        draft.phase = "setup"
        draft.frames.clear()
        draft.errors.clear()
        return
    if draft.phase == "setup" or (draft.phase == "review" and draft.mode == "example" and action == "ref_example"):
        if action == "ref_select" and draft.from_home and event["preset"] in demo.QUESTS:
            ss.title = event["preset"]
            ss.steps = [row(s) for s in demo.steps(ss.title)]
            draft.mode = ""
        elif action == "ref_upload":
            draft.set_photo(event["file"], pool())
        elif action == "ref_example" and draft.from_home:
            title = event.get("preset")
            if title in ("Почистить зубы", "Помыть руки"):
                ss.title = title
                ss.steps = [row(s) for s in demo.steps(title)]
                draft.set_sheet(ss.steps, pool(), example=title)
        elif action == "ref_generate":
            draft.begin(ss.steps, event, pool())
    elif draft.phase == "review":
        if action == "ref_scale":
            draft.rescale(ss.steps, event.get("percent"), pool())
        elif action == "ref_retry":
            draft.begin(ss.steps, event, pool(), retry=True)
        elif action == "ref_commit":
            folder = draft.commit(event["name"].strip(), ss.steps, ss.images, ss.clips, event.get("review"))
            open_quest(folder)
            if event.get("launch") is True:
                save(True, {})
            else:
                ss.notice = "Копия сохранена в «Мои». Исходный квест не изменился."


def prepared_titles():
    return list(series.prepared())


def dispatch(event):
    action = event["action"]
    if action == "home":
        home()
        ss.tab = event.get("tab", "home")
        return
    if action == "tick":
        if ss.screen == "reference":
            ss.draft.poll(pool(), ss.steps)
        elif ss.screen == "loading":
            poll()
        return
    ss.error = ""
    if ss.screen == "reference":
        reference_action(event)
        return
    if ss.screen == "home":
        ss.tab = event.get("tab", "home")
        uid = event.get("choice")
        if action == "recover_draft":
            restore_draft()
        elif action == "undelete":
            registry.restore(event["choice"])
            ss.notice = "Квест восстановлен."
        elif action == "ref_prepared":
            title = event.get("preset")
            if title not in prepared_titles():
                raise ValueError("Серия недоступна. Обновите библиотеку.")
            open_quest(title)
            start_reference(True)
            ss.draft.set_sheet(ss.steps, pool(), example=title, local=True)
        elif action == "ref_example":
            open_quest("Помыть руки")
            start_reference(True)
            ss.draft.set_sheet(ss.steps, pool(), example=ss.title)
        elif action == "ref_start":
            open_quest("Почистить зубы")
            start_reference(True)
        elif action == "new":
            ss.screen = "create"
        elif action == "open":
            open_quest(ss.choices[uid])
        elif action == "settings":
            ss.prefs = family.change("settings", value=event["prefs"])["settings"]
            ss.auto = ss.prefs["voice"] == "auto"
            ss.voice = ss.prefs["voice"]
            ss.symbols = ss.prefs["symbols"]
            ss.color, ss.model_teeth = ss.prefs["color"], ss.prefs["model"]
        elif action == "support" and uid in ss.choices:
            family.change("support", uid, event["support"])
        elif action == "day_pdf":
            selection = [ss.covers[k] for k in family.read()["plan"] if k in ss.covers]
            if not selection or any(file == PLACEHOLDER or privacy.review_needed(file, item)
                                    for _, file, item in selection):
                raise ValueError("Проверьте и сохраните обложки всех дел перед печатью.")
            pdf = schedule_pdf("Мой день", [s[0] for s in selection], [s[1] for s in selection])
            ss.download = base64.b64encode(pdf).decode()
        elif action in ("template_load", "template_save", "template_remove"):
            family.change(action,uid,ss.choices)
            ss.notice = {"template_save":"Распорядок сохранён.", "template_load":"План на сегодня обновлён.",
                         "template_remove":"Распорядок удалён. План на сегодня не изменился."}[action]
        elif action == "plan":
            ss.notice = ""
            family.change("plan", value=[k for k in event["plan"] if k in ss.choices])
        elif action == "star" and uid in ss.choices:
            family.change("star", uid)

    elif ss.screen == "create":
        if action == "manual":
            ss.room = event.get("room", "")
            ss.title = event["title"].strip()
            validate_task(ss.title)
            ss.steps = [row(dict(text="", tags=[])) for _ in range(5)]
            ss.screen = "preview"
        elif action == "create":
            create(event)
    elif ss.screen == "preview":
        ss.notice = ""
        if action == "forget_photo":
            forget_photo(event)
            return
        if action == "delete" and ss.directory:
            library.delete_task(ss.directory)
            editor.clear()
            progress("remove")
            home()
            return
        sync(event)
        ss.voice = event.get("voice") if event.get("voice") in ("auto", "button", "off") else ss.voice
        ss.auto = ss.voice == "auto"
        if action in ("ref_start", "ref_from_step"):
            confirm_frames(event.get("review") is True, personal_only=True)
            start_reference(photo_step=ss.steps[event["index"]] if action == "ref_from_step" else None)
            return
        if action == "format":
            ss.symbols = event.get("symbols") is True
            return
        if action == "clip":
            ss.clip_index = int(event["index"])
            validate_step(ss.steps[ss.clip_index]["text"])
            ss.jobs = {"clip": pool().submit(clips.prepare, event["media"], art.cache_dir())}
            ss.deadline = time.monotonic() + 60
            ss.screen = "loading"
            return
        if action == "still":
            remove_clip(ss.steps[event["index"]])
            ss.notice = "Оставили первый кадр. Для сохранения изменений нажмите «Сохранить»."
            return
        if action == "undo_frame":
            undo_frame(ss.steps[event["index"]])
            return
        if action == "restore":
            item = ss.steps[event["index"]]
            replacement = art.local(item, ss.seed)
            if replacement.path == PLACEHOLDER:
                raise ValueError("Нет готового кадра для этой фразы. Выберите своё фото.")
            remove_clip(item)
            item.pop("reviewed", None)
            item.update(source="local", retry=False)
            ss.images[item["id"]] = visuals.adapt(item, ss.color, ss.model_teeth) or replacement.path
            return
        if action == "brush":
            set_brush(event["color"], event["model"])
            return
        if action == "replay_frame":
            index = event["index"]
            step = ss.steps[index]
            ss.deadline = time.monotonic() + 34
            ss.jobs[step["id"]] = pool().submit(art.generate_step_image, label(step), step["seed"], refresh=True)
            ss.screen = "loading"
        elif action == "redraw":
            prepare(event["index"])
        elif action == "upload":
            upload(event["index"], event["file"])
        elif action == "prepare":
            prepare()
        elif action == "portable":
            check_steps()
            confirm_frames(event.get("review") is True)
            # Only include display-ready media for this quest.
            frames = [dict(text=s["text"], image=picture(displayed(s)),
                           clip=clips.uri(ss.clips.get(s["id"]), s)) for s in ss.steps]
            file = offline.bundle(frames, ss.prefs, ss.voice)
            if len(file) > 65_000_000:
                raise ValueError("Файл слишком большой. Сократите видео или выберите PDF.")
            ss.portable = base64.b64encode(file).decode()
        elif action == "print":
            check_steps()
            confirm_frames(event.get("review") is True)
            ss.download = base64.b64encode(schedule_pdf(ss.title, [s["text"] for s in ss.steps],
                                                          [displayed(s) for s in ss.steps])).decode()
        elif action in ("save", "play", "duplicate"):
            if action == "duplicate":
                check_steps()
                confirm_frames(event.get("review") is True)
                ss.directory, ss.uid = None, ""
                ss.title = ss.title[:71]+" (копия)"
            save(action == "play", event)
            if ss.screen != "loading":
                editor.clear()
    elif ss.screen == "player":
        if action == "edit":
            ss.resuming = ss.index
            ss.paused = ""
            ss.screen = "preview"
        elif action in ("help", "pause"):
            ss.paused = action
            ss.audio = None
            if action == "help":
                if ss.prefs.get("notify"):
                    editor.alert(workspace.family_id.get(), True)
                progress("help")
                record(f"help_{ss.index + 1}")
        elif action == "continue":
            ss.paused = ""
        elif ss.paused and not (action == "voice" and ss.paused == "help"):
            return
        elif action == "voice" and ss.voice != "off":
            start_voice()
        elif action in ("next", "previous"):
            if event["index"] != ss.index:
                return
            if action == "previous":
                record(f"back_{ss.index + 1}")
                progress("back")
            ss.index = max(0, ss.index + (1 if action == "next" else -1))
            ss.audio = None
            if ss.index < len(ss.steps):
                progress("resume", ss.index)
            if ss.index == len(ss.steps):
                progress("complete")
                record("complete")
                ss.screen = "finale"
            elif ss.auto:
                start_voice()
    elif ss.screen == "finale" and action == "again":
        ss.index = 0
        progress("restart")
        ss.audio = None
        ss.screen = "player"
        if ss.auto:
            start_voice()


def handle(event):
    try:
        if event and event.get("revision") == ss.revision:
            ss.revision = uuid4().hex
            dispatch(event)
    except (ValueError, RuntimeError) as exc:
        failure("input", exc)
        ss.error = str(exc) if type(exc) in (ValueError, RuntimeError, privacy.UnsafeFrame) else "Проверьте введённые данные."
    except Exception as exc:
        failure("event", exc)
        # A Problem already carries text for the family.
        ss.error = str(exc) if isinstance(exc, accounts.Problem) else "Не удалось выполнить действие. Проверьте файлы и повторите попытку."
        if ss.screen == "loading":
            ss.jobs = {}
            ss.screen = "preview" if ss.steps else "create"


def cards():
    ss.choices = {}
    ss.covers = {}
    result = []
    saved_names = set()
    for choice in [*library.list_tasks(), *demo.QUESTS]:
        saved = isinstance(choice, Path)
        try:
            if saved:
                name, items = library.load_task(choice)
                saved_names.add(name)
                first = saved_picture(choice / "step_1.jpg")
                if not first.is_file():
                    first = art.local(items[0], ss.seed).path
            else:
                name, items = choice, demo.steps(choice)
                first = BASE / load_index()[demo.QUESTS[name][0]]["file"]
            if (visuals.dental_id(items[0]) == "brush" and items[0].get("source") not in PERSONAL
                    and first.is_file() and first.parent == BASE / "cards"):
                color = items[0].get("color", ss.prefs["color"])
                if color in family.COLORS:
                    first = visuals.dental_file("brush", color, False)
            if saved:
                try:
                    if privacy.review_needed(first, items[0]):
                        first = PLACEHOLDER
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    first = PLACEHOLDER
            if items[0].get("symbols", ss.prefs["symbols"]) and first != PLACEHOLDER:
                first = visuals.symbol_for(first, items[0]) or first
            uid = family.key(choice)
            ss.choices[uid] = choice
            ss.covers[uid] = (name, first, items[0])
            result.append(dict(id=uid, title=name, count=len(items), saved=saved,
                               keywords=" ".join(word for s in items for word in (s["text"], *s["tags"])
                                                 if isinstance(word, str)),
                               duplicate=not saved and name in saved_names, image=picture(first, True),
                               symbol=first.parent == BASE / "symbols"))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            failure("library entry", exc)
            ss.error = "Один из квестов повреждён. Остальные можно открыть."
    return result


def model():
    out = dict(screen=ss.screen, title=ss.title, details=ss.details, notice=ss.notice,
               revision=ss.revision, auto=ss.auto, enabled=tts.ENABLED, online=generator.available(),
               drawing=art.available(),
               prefs=ss.prefs, room=ss.room, voiceMode=ss.voice, tab=ss.tab, uid=ss.uid)
    if ss.screen == "home":
        data = family.read()
        ss.prefs = out["prefs"] = data["settings"]
        out["pdf"] = ss.pop("download", None)
        out.update(hasDraft=bool(editor.read()), trash=registry.trash_list(), cards=cards(), prepared=prepared_titles(), plan=data["plan"], stars=data["stars"], resume=data["resume"],
                   today=date.today().isoformat(), **family.summary(data))
    elif ss.screen == "reference":
        out.update(ss.draft.describe(ss.steps))
        out["tip"] = series.TIPS.get(ss.title, "Покажите знакомые предметы и оставьте в кадре место для самого действия.")
    elif ss.screen == "loading":
        out.update(checking="clip" in ss.jobs, planning="plan" in ss.jobs, pending=len(ss.jobs), total=len(ss.steps))
    elif ss.screen == "preview":
        ss.shown = {s["id"]: privacy.inspect_file(ss.images[s["id"]]) for s in ss.steps
                    if s["id"] in ss.images and ss.images[s["id"]] != PLACEHOLDER}
        out["rows"] = [dict(id=s["id"], text=s["text"], retry=s.get("retry", False),
                            history=bool(ss.versions.get(s["id"])), replay=bool(s.get("trace") and s.get("seed")),
                            personal=s.get("source") in PERSONAL,
                            ownPhoto=s.get("source") == "upload" and not s.get("clip"),
                            clip=clips.uri(ss.clips.get(s["id"]), s),
                            image=picture(displayed(s), "review") if s["id"] in ss.images else "",
                            missing=s.get("source") == "placeholder" or ss.images.get(s["id"]) == PLACEHOLDER)
                       for s in ss.steps]
        out["saved"] = bool(ss.directory)
        out["portable"] = ss.pop("portable", None)
        out["canPersonalize"] = bool(Draft.targets(ss.steps))
        out.update(color=ss.color, dental=any(visuals.dental_id(s) and s.get("source") not in PERSONAL for s in ss.steps),
                   modelTeeth=ss.model_teeth, resuming=ss.resuming,
                   symbols=ss.symbols, review=any(needs_review(s) for s in ss.steps),
                   hasSymbols=any(visuals.symbol_for(ss.images[s["id"]], s) for s in ss.steps
                                  if s["id"] in ss.images and ss.images[s["id"]] != PLACEHOLDER))
        out["pdf"] = ss.pop("download", None)
        try:
            out["stats"] = library.stats(ss.directory) if ss.directory else {}
        except (OSError, ValueError) as exc:
            failure("stats", exc)
            out["stats"] = {}
            out["notice"] = "Статистика недоступна. Можно продолжить без неё."
    elif ss.screen == "player":
        step = ss.steps[ss.index]
        confirm_frames(False)
        out.update(index=ss.index, total=len(ss.steps), text=step["text"], paused=ss.paused,
                   after=ss.steps[ss.index+1]["text"] if ss.index+1 < len(ss.steps) else "",
                   image=picture(displayed(step)), voice=ss.get("voice_id"),
                   clip=clips.uri(ss.clips.get(step["id"]), step))
        if not ss.paused:
            for upcoming in ss.steps[ss.index+1:ss.index+5]:
                future_path = displayed(upcoming)
                if future_path:
                    pool().submit(picture, future_path)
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
    elif ss.screen == "finale":
        out.update(total=len(ss.steps))
    return dict(out, error=ss.error)


def restore_draft():
    draft = editor.read()
    if not draft:
        raise ValueError("Нет сохранённого черновика.")
    changes = draft.pop("changes", None)
    home()
    ss.update(draft)
    ss.screen = "preview"
    ss.original = None
    ss.auto = ss.voice == "auto"
    if changes:
        sync(changes, unfinished=True)
    ss.notice = "Восстановили черновик. Проверьте изменения перед сохранением."


def render(event=None):
    if not ss.get("revision"):
        home()
    if event:
        handle(event)
    try:
        if ss.screen == "preview":
            if not event and editor.read(ss.revision):
                restore_draft()
            elif event and not ss.error and event.get("action") in (
                    "manual", "tick", "upload", "restore", "undo_frame", "format", "brush", "still", "prepare"):
                editor.save({k:ss.get(k) for k in (*editor.FIELDS, "revision")})
        return model()
    except Exception as exc:
        failure("screen", exc)
        home()
        return dict(screen="recovery", revision=ss.revision,
                    error="Не удалось открыть квест. Проверьте доступ к библиотеке.")
