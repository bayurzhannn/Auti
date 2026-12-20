"""File library. Stage all pictures before replacing a quest, including reorders."""
import hashlib
import io
import json
import os
import re
import shutil
from pathlib import Path
from threading import RLock
from uuid import uuid4

from PIL import Image

import workspace
import registry
from common import BASE_DIR, atomic_write

LIBRARY = BASE_DIR / os.getenv("LIBRARY_DIR", "library")
_lock = RLock()


def root():
    return workspace.directory("library", LIBRARY)


def slug(task: str) -> str:
    name = re.sub(r"[^\w\s-]", "", task.lower()).strip()
    return re.sub(r"\s+", "_", name)[:40] or "task"


def list_tasks() -> list[Path]:
    with _lock:
        return sorted((p for p in root().glob("*") if not p.name.startswith(".")
                       and not p.is_symlink() and (p / "steps.json").is_file()),
                      key=lambda p: (p / "steps.json").stat().st_mtime_ns, reverse=True)


def load_task(d: Path) -> tuple[str, list[dict]]:
    with _lock:
        if workspace.family_id.get():
            _check(d)
        data = json.loads((d / "steps.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("task"), str) or not isinstance(data.get("steps"), list) or not data["steps"]:
        raise ValueError("Повреждённый квест")
    steps = []
    for s in data["steps"]:
        if not isinstance(s, dict) or not isinstance(s.get("text"), str) or not s["text"].strip():
            raise ValueError("Повреждённый шаг")
        tags = s.get("tags")
        steps.append({**s, "tags": tags if isinstance(tags, list) else []})
    return data["task"], steps


def _check(d):
    path = d / "steps.json"
    if (d.parent != root() or d.name.startswith(".") or d.is_symlink()
            or d.resolve().parent != root().resolve() or path.is_symlink() or not path.is_file()):
        raise ValueError("Квест больше недоступен.")


def save_task(task: str, steps: list[dict], images=None, directory=None, clips=None, versions=None) -> Path:
    with _lock:
        root().mkdir(parents=True, exist_ok=True)
        d = directory or root() / slug(task)
        if directory:
            _check(d)
        elif d.exists():
            d = root() / (slug(task) + "_" + uuid4().hex[:8])
        stage = root() / (".new-" + uuid4().hex)
        backup = root() / (".old-" + uuid4().hex)
        stage.mkdir()
        try:
            if directory:
                # Keep unrelated older files and any locally recorded stats.
                for f in d.iterdir():
                    if f.is_file() and not re.fullmatch(r"step_\d+\.(?:jpg|webp)|steps\.json", f.name):
                        shutil.copyfile(f, stage / f.name)
            if images is not None:
                if len(steps) != len(images):
                    raise ValueError("Не все иллюстрации готовы.")
                for i, image in enumerate(images, 1):
                    out = stage / f"step_{i}.jpg"
                    if isinstance(image, bytes):
                        with Image.open(io.BytesIO(image), formats=["JPEG"]) as src:
                            src.verify()
                        out.write_bytes(image)
                        continue
                    with Image.open(image) as src:
                        if src.format == "JPEG":
                            shutil.copyfile(image, out)
                        else:
                            src.convert("RGB").save(out, quality=96, subsampling=0)
            for i, step in enumerate(steps, 1):
                if step.get("clip"):
                    if not clips or not clips[i-1]:
                        raise ValueError("Не удалось найти видео шага.")
                    raw = clips[i-1].read_bytes()
                    if hashlib.sha256(raw).hexdigest() != step["clip"]:
                        raise ValueError("Ролик изменился. Проверьте его ещё раз.")
                    (stage / f"step_{i}.webp").write_bytes(raw)
            for i, previous in enumerate(versions or [], 1):
                for version, (path, meta) in enumerate(previous[:3], 1):
                    if registry.checksum(path) != meta.get("checksum"):
                        raise ValueError("Предыдущий кадр изменился.")
                    (stage / "history").mkdir(exist_ok=True)
                    shutil.copyfile(path, stage / "history" / f"{i}-{version}.jpg")
            payload = json.dumps({"task": task, "steps": steps}, ensure_ascii=False, indent=2)
            (stage / "steps.json").write_text(payload, encoding="utf8")
            if directory:
                d.rename(backup)
            try:
                stage.rename(d)
                registry.index(d, task, steps)
            except Exception:
                if d.exists() and not stage.exists():
                    d.rename(stage)
                if directory:
                    backup.rename(d)
                raise
            if directory:
                # Preserve any subfolders from older versions.
                for sub in backup.iterdir():
                    if sub.is_dir() and sub.name != "history":
                        sub.rename(d / sub.name)
                shutil.rmtree(backup)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        return d


def delete_task(d):
    with _lock:
        _check(d)
        registry.remove(d)


def stats(d, counter=None):
    with _lock:
        _check(d)
        path = d / "stats.json"
        values = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        if not isinstance(values, dict) or not all(isinstance(v, int) for v in values.values()):
            raise ValueError("Не удалось прочитать статистику.")
        if counter:
            values[counter] = values.get(counter, 0) + 1
            atomic_write(path, json.dumps(values).encode())
        return values
