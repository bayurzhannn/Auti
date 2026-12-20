"""One private recoverable editor per family. Client data never selects a file."""

import json
from pathlib import Path
import time

import accounts
import guard
import workspace
from matcher import BASE

FIELDS = (
    "title",
    "room",
    "steps",
    "uid",
    "symbols",
    "color",
    "model_teeth",
    "seed",
    "voice",
    "images",
    "clips",
    "versions",
    "directory",
    "resuming",
)


def encode(obj):
    if isinstance(obj, Path):
        for kind, folder in [("private", workspace.directory("", None)), ("example", BASE)]:
            if obj.resolve().is_relative_to(folder.resolve()):
                return {"_src": kind, "path": obj.resolve().relative_to(folder.resolve()).as_posix()}
    raise ValueError("Неизвестная ссылка на файл.")


def decode(item):
    if set(item) != {"_src", "path"}:
        return item
    root = BASE if item["_src"] == "example" else workspace.directory("", None)
    path = root / item["path"]
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Материал недоступен.")
    return path


def save(state, changes=None):
    body = {key: state.get(key) for key in FIELDS}
    if changes:
        title = changes["title"]
        rows = changes["rows"]
        if not isinstance(title, str) or len(title) > 80 or not 1 <= len(rows) <= 8:
            raise accounts.Problem("Проверьте название и шаги.")
        try:
            guard.no_identity(title)
            for row in rows:
                if (
                    not isinstance(row["id"], str)
                    or len(row["id"]) > 32
                    or not isinstance(row["text"], str)
                    or len(row["text"]) > 85
                ):
                    raise accounts.Problem("Проверьте шаги.")
                guard.no_identity(row["text"])
        except ValueError as exc:
            raise accounts.Problem(str(exc)) from None
        body["changes"] = dict(title=title, rows=[dict(id=r["id"], text=r["text"]) for r in rows])
    data = json.dumps(body, default=encode, ensure_ascii=False)
    with accounts.database(True) as db:
        db.execute(
            "INSERT OR REPLACE INTO drafts VALUES(?,?,?,?)",
            (workspace.family_id.get(), state["revision"], data, int(time.time())),
        )


def read(revision=None):
    with accounts.database() as db:
        row = db.execute("SELECT * FROM drafts WHERE family=?", (workspace.family_id.get(),)).fetchone()
    if row and (not revision or row["revision"] == revision):
        return json.loads(row["body"], object_hook=decode)
    return None


def clear():
    with accounts.database(True) as db:
        db.execute("DELETE FROM drafts WHERE family=?", (workspace.family_id.get(),))


def alert(owner, request=False):
    with accounts.database(True) as db:
        if request:
            db.execute("INSERT OR REPLACE INTO alerts VALUES(?,?)", (owner, int(time.time())))
        else:
            row = db.execute("DELETE FROM alerts WHERE family=? RETURNING pending", (owner,)).fetchone()
            return bool(row and row[0] > time.time() - 300)
