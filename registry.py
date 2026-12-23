"""SQLite index of the private file store. Identifiers always include the owner."""

import json
import time
import hashlib
import shutil
from uuid import uuid4

import accounts
import workspace


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def index(folder, title, steps):
    family = workspace.family_id.get()
    if not family:
        return
    uid = uuid4().hex
    with accounts.database(True) as db:
        db.execute("DELETE FROM quests WHERE family=? AND folder=?", (family, folder.name))
        db.execute(
            "INSERT INTO quests(id,family,folder,title) VALUES(?,?,?,?)", (uid, family, folder.name, title)
        )
        for i, step in enumerate(steps, 1):
            sid = f"{uid}/{i}"
            db.execute("INSERT INTO steps VALUES(?,?,?,?)", (sid, uid, i, step["text"]))
            for version, meta in enumerate([step, *step.get("history", [])[:3]]):
                filename = f"step_{i}.jpg" if not version else f"history/{i}-{version}.jpg"
                path = folder / filename
                if not path.is_file():
                    continue
                mid = sid + "/" + str(version)
                db.execute("INSERT INTO media VALUES(?,?,?,?)", (mid, sid, filename, checksum(path)))
                trace = meta.get("trace", {})
                db.execute(
                    "INSERT INTO step_images VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        mid,
                        version,
                        trace.get("prompt", meta.get("image_prompt")),
                        meta.get("seed"),
                        trace.get("model", "original"),
                        trace.get("version", "1"),
                        trace.get("provider", meta.get("source", "legacy")),
                        int(path.stat().st_mtime),
                        trace.get("ms"),
                        trace.get("cost"),
                        json.dumps(trace.get("checks", {"review": bool(meta.get("reviewed"))})),
                    ),
                )
            clip = folder / f"step_{i}.webp"
            if clip.exists():
                db.execute(
                    "INSERT INTO media VALUES(?,?,?,?)", (sid + "/clip", sid, clip.name, checksum(clip))
                )


def migrate():
    import library

    with accounts.database() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM families")]
    for owner in ids:
        with workspace.bind(owner, {}):
            with accounts.database() as db:
                known = {r[0] for r in db.execute("SELECT folder FROM quests WHERE family=?", (owner,))}
            for folder in library.list_tasks():
                if folder.name not in known:
                    try:
                        index(folder, *library.load_task(folder))
                    except (OSError, ValueError):
                        continue


def remove(folder):
    trash = ".deleted-" + uuid4().hex
    target = folder.parent / trash
    owner = workspace.family_id.get()
    if owner:
        from library import load_task

        index(folder, *load_task(folder))
        with accounts.database(True) as db:
            db.execute(
                "UPDATE quests SET deleted=?,trash=?,folder=? WHERE family=? AND folder=?",
                (int(time.time()), trash, trash, owner, folder.name),
            )
            folder.rename(target)
    else:
        folder.rename(target)


def trash_list():
    with accounts.database() as db:
        return [
            dict(id=r["id"], title=r["title"])
            for r in db.execute(
                "SELECT id,title FROM quests WHERE family=? AND deleted>? ORDER BY deleted DESC",
                (workspace.family_id.get(), int(time.time()) - 30 * 86400),
            )
        ]


def restore(key):
    import library

    with accounts.database(True) as db:
        row = db.execute(
            "SELECT * FROM quests WHERE id=? AND family=? AND deleted>?",
            (key, workspace.family_id.get(), time.time() - 30 * 86400),
        ).fetchone()
        if not row:
            raise ValueError("Квест недоступен.")
        target = library.root() / (library.slug(row["title"]) + "_" + uuid4().hex[:8])
        (library.root() / row["trash"]).rename(target)
        db.execute("UPDATE quests SET folder=?,deleted=NULL,trash=NULL WHERE id=?", (target.name, key))
        return target


def purge():
    """Retry removal of closed accounts and expire trash. Never follow links."""
    base = accounts.INSTANCE / "families"
    with accounts.database(True) as db:
        for row in db.execute("SELECT owner FROM pending_purge").fetchall():
            folder = base / row["owner"]
            if folder.resolve().parent != base.resolve():
                continue
            if folder.exists():
                shutil.rmtree(folder)
            db.execute("DELETE FROM pending_purge WHERE owner=?", (row["owner"],))
        for row in db.execute(
            "SELECT * FROM quests WHERE deleted<=?", (time.time() - 30 * 86400,)
        ).fetchall():
            root = base / row["family"] / "library"
            folder = root / row["trash"]
            if folder.resolve().parent != root.resolve() or not folder.name.startswith(".deleted-"):
                continue
            if folder.exists():
                shutil.rmtree(folder)
            db.execute("DELETE FROM quests WHERE id=?", (row["id"],))


def erase(owner):
    with accounts.database(True) as db:
        if db.execute(
            """SELECT 1 FROM membership_orders WHERE family=? AND channel='tiptop_test'
            AND renew=1 AND status!='cancelled' AND stopped IS NULL""",
            (owner,),
        ).fetchone():
            raise accounts.Problem(
                "Сначала отключите продление или отмените тестовый счёт в разделе подписки."
            )
        if db.execute(
            """SELECT 1 FROM paddle_orders WHERE family=? AND channel='paddle_sandbox'
                      AND state IN ('pending','renewing')""",
            (owner,),
        ).fetchone():
            raise accounts.Problem("Сначала отмените тестовый счёт или продление Paddle.")
        db.execute("INSERT OR IGNORE INTO pending_purge VALUES(?)", (owner,))
        db.execute("DELETE FROM families WHERE id=?", (owner,))
    purge()


def ticket(owner):
    token = uuid4().hex
    with accounts.database(True) as db:
        db.execute(
            "INSERT INTO tickets VALUES(?,?,?)", (accounts.digest(token), owner, int(time.time()) + 3600)
        )
    return token


def inspect_ticket(actor, token):
    """Single-use support permission for file integrity checks, never raw downloads."""
    with accounts.database(True) as db:
        if not db.execute("SELECT 1 FROM organizers WHERE family=?", (actor,)).fetchone():
            raise accounts.Problem("Нет доступа.", 403)
        row = db.execute(
            "DELETE FROM tickets WHERE id=? AND expires>? RETURNING family",
            (accounts.digest(token), int(time.time())),
        ).fetchone()
        if not row:
            raise accounts.Problem("Тикет не найден или использован.", 403)
        db.execute(
            "INSERT INTO audit_log(family,actor,action,ticket,recorded) VALUES(?,?,?,?,?)",
            (row[0], accounts.digest(actor), "support.check", accounts.digest(token), int(time.time())),
        )
        files = db.execute(
            """SELECT q.folder,m.path,m.checksum FROM media m JOIN steps s ON m.step=s.id
                              JOIN quests q ON q.id=s.quest WHERE q.family=? AND q.deleted IS NULL""",
            (row[0],),
        ).fetchall()
    root = accounts.INSTANCE / "families" / row[0] / "library"
    damaged = 0
    for item in files:
        path = root / item["folder"] / item["path"]
        if (
            not path.resolve().is_relative_to(root.resolve())
            or not path.is_file()
            or checksum(path) != item["checksum"]
        ):
            damaged += 1
    return dict(files=len(files), damaged=damaged)
