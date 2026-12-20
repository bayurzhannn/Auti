"""Scheduled local snapshots, verified by restoring to an isolated temporary directory."""

import asyncio
from pathlib import Path
import sqlite3
import tempfile
import time
from zipfile import ZipFile

import accounts
from common import failure
import manage
import registry


def verify(archive):
    with tempfile.TemporaryDirectory(dir=accounts.INSTANCE) as tmp:
        with ZipFile(archive) as zipfile:
            if any(
                not (Path(tmp) / n).resolve().is_relative_to(Path(tmp).resolve())
                for n in zipfile.namelist()
            ):
                raise ValueError("Недопустимый путь в копии.")
            zipfile.extractall(tmp)
        db = sqlite3.connect(Path(tmp) / "neurostep.sqlite3")
        try:
            if (
                db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Повреждение базы.")
            for family, folder, name, expected in db.execute("""
                SELECT q.family,q.folder,m.path,m.checksum FROM media m JOIN steps s ON s.id=m.step
                JOIN quests q ON q.id=s.quest WHERE q.deleted IS NULL"""):
                path = Path(tmp) / "families" / family / "library" / folder / name
                if (
                    not path.resolve().is_relative_to(Path(tmp).resolve())
                    or registry.checksum(path) != expected
                ):
                    raise ValueError("Повреждён медиафайл.")
        finally:
            db.close()


def maintain():
    import library

    registry.purge()
    with library._lock, accounts.database() as db:
        for owner, body in db.execute("SELECT id,body FROM families LEFT JOIN drafts ON family=id"):
            protected = manage.draft_objects(owner, body) if body else set()
            folder = accounts.INSTANCE / "families" / owner / "generated"
            if folder.is_symlink() or not folder.is_dir() or folder.parent.is_symlink():
                continue
            for path in folder.iterdir():
                if (
                    path not in protected
                    and not path.is_symlink()
                    and path.is_file()
                    and path.suffix in (".jpg", ".webp", ".png", ".json")
                    and path.stat().st_mtime < time.time() - 86400
                ):
                    path.unlink(missing_ok=True)
    folder = accounts.INSTANCE / "backups"
    for path in folder.glob("pilot-*"):
        if path.stat().st_mtime < time.time() - 28 * 86400 and path.resolve().parent == folder.resolve():
            path.unlink()
    if any(path.stat().st_mtime > time.time() - 23 * 3600 for path in folder.glob("pilot-*.zip")):
        return
    with library._lock:
        snapshot = manage.backup()
    try:
        verify(snapshot)
    except Exception:
        snapshot.rename(snapshot.with_suffix(".invalid"))
        raise


async def supervise():
    while True:
        try:
            await asyncio.to_thread(maintain)
        except Exception as exc:
            failure("backup", exc)
        await asyncio.sleep(1800)


if __name__ == "__main__":
    accounts.init()
    registry.migrate()
    verify(manage.backup())
    print("Восстановление проверено.")
