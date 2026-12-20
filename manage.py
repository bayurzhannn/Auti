"""Offline operator commands. Run beside serve.py as the host owner."""
import argparse
from contextlib import closing
from datetime import datetime
from getpass import getpass
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from zipfile import ZipFile

import accounts
import library


def set_role(row, enable):
    with accounts.database(True) as db:
        if enable:
            db.execute("INSERT OR IGNORE INTO organizers VALUES(?)", (row["id"],))
        else:
            db.execute("DELETE FROM organizers WHERE family=?", (row["id"],))
        db.execute("DELETE FROM sessions WHERE family=?", (row["id"],))


def copy_checked(path, target, source):
    if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
        raise accounts.Problem("Обнаружена ссылка за пределы библиотеки.")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, target)


def import_legacy(row):
    """Copy only live quests and known drafts. Leave originals in place."""
    root = accounts.INSTANCE / "families" / row["id"]
    destination = root / "library"
    source = library.LIBRARY
    if not source.is_dir():
        raise accounts.Problem("Прежняя библиотека не найдена.")
    if destination.exists() or row["profile"] != "{}":
        raise accounts.Problem("Для переноса нужен пустой кабинет без квестов и изменений.")
    profile = source / ".family.json"
    if profile.is_symlink():
        raise accounts.Problem("Ссылка вместо профиля.")
    data = json.loads(profile.read_text("utf8")) if profile.exists() else {}
    if not isinstance(data, dict):
        raise accounts.Problem("Неверный формат старого профиля.")
    root.mkdir(parents=True, exist_ok=True)
    tasks = library.list_tasks()
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "library"
        stage.mkdir()
        for folder in tasks:
            for path in folder.iterdir():
                if re.fullmatch(r"(?:stats|steps)\.json|step_\d+\.(?:jpg|webp)", path.name):
                    copy_checked(path, stage / folder.name / path.name, source)
        for name in ("hands", "teeth"):
            for filename in ("room.png", "steps.png"):
                path = source / ".drafts" / name / filename
                if path.is_file():
                    copy_checked(path, stage / ".drafts" / name / filename, source)
        with accounts.database(True) as db:
            if not db.execute("UPDATE families SET profile=? WHERE id=? AND profile='{}'",
                              (json.dumps(data, ensure_ascii=False), row["id"])).rowcount:
                raise accounts.Problem("Профиль изменился. Перенос остановлен.")
            db.execute("DELETE FROM sessions WHERE family=?", (row["id"],))
            stage.rename(destination)
    return len(tasks)


def draft_objects(owner, body):
    """Resolve only media actually referenced by the owner's server-issued draft."""
    root = accounts.INSTANCE / "families" / owner
    folder = root / "generated"
    files = set()

    def collect(value):
        if value.get("_src") == "private" and isinstance(value.get("path"), str):
            path = root / value["path"]
            if (path.parent == folder and not folder.is_symlink() and not path.is_symlink()
                    and root.resolve().parent == (accounts.INSTANCE / "families").resolve()
                    and path.suffix in (".jpg", ".png", ".webp") and path.is_file()):
                files.add(path)
        return value

    json.loads(body, object_hook=collect)
    return files


def backup():
    """Run with the server stopped. Exclude session credentials, caches and deleted quests."""
    folder = accounts.INSTANCE / "backups"
    folder.mkdir(exist_ok=True)
    output = folder / (datetime.now().strftime("pilot-%Y%m%d-%H%M%S-%f") + ".zip")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        snapshot = Path(temp) / "neurostep.sqlite3"
        with accounts.database() as db, closing(sqlite3.connect(snapshot)) as target:
            db.backup(target)
            target.executescript("""DELETE FROM sessions; DELETE FROM invitations; DELETE FROM limits;
                                 DELETE FROM challenges; DELETE FROM tickets;""")
            target.execute("DELETE FROM media WHERE step IN (SELECT id FROM steps WHERE quest IN (SELECT id FROM quests WHERE deleted IS NOT NULL))")
            target.execute("DELETE FROM step_images WHERE media_id NOT IN (SELECT id FROM media)")
            target.execute("DELETE FROM steps WHERE quest IN (SELECT id FROM quests WHERE deleted IS NOT NULL)")
            target.execute("DELETE FROM quests WHERE deleted IS NOT NULL")
            referenced = set()
            for owner, body in target.execute("SELECT family,body FROM drafts"):
                referenced.update(draft_objects(owner, body))
            target.commit()
            target.execute("VACUUM")
        archive = Path(temp) / "snapshot.zip"
        with ZipFile(archive, "x") as stream:
            stream.write(snapshot, snapshot.name)
            for path in sorted(referenced):
                stream.write(path, path.relative_to(accounts.INSTANCE).as_posix())
            for root in (accounts.INSTANCE / "families").glob("*/library"):
                for path in root.rglob("*"):
                    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                        continue
                    if any(part.startswith(".") and part != ".drafts" for part in path.relative_to(root).parts):
                        continue
                    stream.write(path, path.relative_to(accounts.INSTANCE).as_posix())
        archive.rename(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("organizer", "revoke-organizer", "password", "import-legacy"):
        commands.add_parser(name).add_argument("login")
    commands.add_parser("invite")
    commands.add_parser("backup")
    args = parser.parse_args()
    accounts.init()
    if args.action == "invite":
        print(accounts.invite())
        return
    if args.action == "backup":
        print(backup())
        return
    row = accounts.lookup(accounts.login_name(args.login))
    if not row:
        raise accounts.Problem("Такого аккаунта нет.")
    if args.action == "password":
        password = getpass("Новый пароль: ")
        if getpass("Повторите пароль: ") != password:
            raise accounts.Problem("Пароли различаются.")
        accounts.replace_password(row, password)
    elif args.action == "import-legacy":
        if not accounts.matches(row, getpass("Пароль владельца кабинета: ")):
            raise accounts.Problem("Неверный пароль.")
        print("Скопировано квестов", import_legacy(row))
    else:
        set_role(row, args.action == "organizer")
    print("Готово. Войдите в кабинет заново.")


if __name__ == "__main__":
    try:
        main()
    except accounts.Problem as exc:
        raise SystemExit(str(exc)) from None
