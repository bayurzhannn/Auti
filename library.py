"""Библиотека квестов: папка library/<id>/ c quest.json и картинками шагов.

Картинки копируются в папку квеста при сохранении, поэтому ребёнок каждый раз
видит одни и те же изображения — это важно для предсказуемости.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

BASE_DIR = Path(__file__).parent
LIBRARY = BASE_DIR / os.getenv("LIBRARY_DIR", "library")
SETTINGS_FILE = LIBRARY / "_settings.json"

DEFAULT_SETTINGS = {
    "child_name": "",
    "child_age": "",
    "child_gender": "не важно",
    "voice": "ru-RU-SvetlanaNeural",
    "auto_voice": True,
    "celebrate": True,       # шарики на финале (можно выключить для чувствительных детей)
    "show_next": True,       # показывать «потом» — следующий шаг
    "image_style": "Рисунок (рекомендуется)",
    "parent_pin": "",
}


def slug(task: str) -> str:
    s = re.sub(r"[^\w\s-]", "", task.lower()).strip()
    return re.sub(r"\s+", "_", s)[:40] or "quest"


def _quest_file(d: Path) -> Path | None:
    for name in ("quest.json", "steps.json"):  # steps.json — формат первой версии
        if (d / name).exists():
            return d / name
    return None


def list_quests() -> list[dict]:
    if not LIBRARY.exists():
        return []
    out = []
    for d in sorted(LIBRARY.iterdir()):
        if d.is_dir() and _quest_file(d):
            try:
                out.append(load_quest(d.name))
            except Exception:
                continue
    out.sort(key=lambda q: (-q.get("runs", 0), q["title"].lower()))
    return out


def load_quest(qid: str) -> dict:
    d = LIBRARY / qid
    data = json.loads(_quest_file(d).read_text(encoding="utf-8"))
    data.setdefault("title", data.get("task", qid))
    data.setdefault("emoji", "⭐")
    data.setdefault("setting", "")
    data.setdefault("materials", [])
    data.setdefault("runs", 0)
    data.setdefault("seed", 0)
    data["id"] = qid
    room = data.get("room_photo")
    data["room_path"] = str(d / room) if room and (d / room).exists() else ""
    for i, s in enumerate(data["steps"]):
        for k in ("hint", "scene", "scene_ru", "emoji"):
            s.setdefault(k, "")
        s.setdefault("tags", [])
        img = s.get("image")
        s["image_path"] = str(d / img) if img and (d / img).exists() else ""
    return data


def save_quest(quest: dict) -> str:
    """Сохранить квест и скопировать картинки шагов в его папку. Возвращает id."""
    qid = quest.get("id")
    if not qid:
        base = qid = slug(quest["title"])
        n = 2
        while (LIBRARY / qid).exists():
            qid, n = f"{base}_{n}", n + 1
    d = LIBRARY / qid
    d.mkdir(parents=True, exist_ok=True)
    # Сначала читаем все картинки в память: при перестановке шагов файлы step_N
    # меняются местами, и прямое копирование затёрло бы ещё не скопированные.
    images = {}
    steps = []
    for i, s in enumerate(quest["steps"], 1):
        s = dict(s)
        src = s.pop("image_path", "")
        s.pop("image", None)
        if src and Path(src).exists():
            name = f"step_{i}{Path(src).suffix or '.jpg'}"
            images[name] = Path(src).read_bytes()
            s["image"] = name
        steps.append(s)
    keep = set(images)
    for name, data in images.items():
        (d / name).write_bytes(data)
    for f in d.glob("step_*"):  # убрать картинки удалённых шагов
        if f.name not in keep:
            f.unlink()
    room_file = d / "room.jpg"
    if quest.get("room_bytes"):
        room_file.write_bytes(quest["room_bytes"])
    elif quest.get("room_removed") and room_file.exists():
        room_file.unlink()
    has_room = room_file.exists() and not quest.get("room_removed")
    skip = ("id", "steps", "room_bytes", "room_path", "room_removed", "room_photo")
    data = {k: v for k, v in quest.items() if k not in skip}
    if has_room:
        data["room_photo"] = "room.jpg"
    data["steps"] = steps
    data.setdefault("created", time.strftime("%Y-%m-%d"))
    data["updated"] = time.strftime("%Y-%m-%d %H:%M")
    (d / "quest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    old = d / "steps.json"
    if old.exists():
        old.unlink()
    return qid


def delete_quest(qid: str) -> None:
    d = LIBRARY / qid
    if d.exists() and d.parent == LIBRARY:
        shutil.rmtree(d)


def record_run(qid: str) -> None:
    d = LIBRARY / qid
    f = _quest_file(d)
    if not f:
        return
    data = json.loads(f.read_text(encoding="utf-8"))
    data["runs"] = data.get("runs", 0) + 1
    data["last_run"] = time.strftime("%Y-%m-%d %H:%M")
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return s


def save_settings(s: dict) -> None:
    LIBRARY.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
