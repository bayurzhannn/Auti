import shutil
import os
from zipfile import ZipFile

import pytest

import accounts
import app
import editor
import image_gen
import library
import maintenance
from matcher import BASE
import registry
import workspace
from tests.test_platform import Client, temporary_site  # noqa: F401


def test_forget_only_confirmed_photo_and_versions():
    Client().register("phototest")
    uid = accounts.lookup("phototest")["id"]
    with workspace.bind(uid, {}):
        app.home()
        app.open_quest("Почистить зубы")
        item = app.ss.steps[0]
        app.previous_frame(item)
        file = image_gen.cache_dir() / "own.jpg"
        file.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(BASE / "cards/holder.jpg", file)
        item.update(source="upload", reviewed=registry.checksum(file))
        app.ss.images[item["id"]] = file
        app.save(False, {})
        directory = app.ss.directory
        app.open_quest(directory)
        before = registry.checksum(directory / "step_1.jpg")
        other = registry.checksum(directory / "step_2.jpg")
        event = dict(
            step_id=app.ss.steps[0]["id"],
            title=app.ss.title,
            rows=[dict(id=s["id"], text=s["text"]) for s in app.ss.steps],
        )
        with pytest.raises(ValueError):
            app.forget_photo(event)
        assert file.exists() and (directory / "history/1-1.jpg").exists()
        with pytest.raises(ValueError):
            app.forget_photo(dict(event, confirm=True, step_id="../unauthorized"))
        app.forget_photo(dict(event, confirm=True))
        assert registry.checksum(directory / "step_1.jpg") != before
        assert registry.checksum(directory / "step_2.jpg") == other
        assert not file.exists() and not (directory / "history/1-1.jpg").exists()
        assert not library.load_task(directory)[1][0].get("history")
        with accounts.database() as db:
            # The same JPEG was deliberately used by step five. Deleting step one's copy
            # must neither keep its history nor delete another saved step.
            rows = db.execute(
                """SELECT position FROM media JOIN steps ON media.step=steps.id
                                WHERE checksum=?""",
                (before,),
            ).fetchall()
            assert [r[0] for r in rows] == [5]


def test_backup_includes_only_referenced_draft_cache():
    Client().register("draftcheck")
    owner = accounts.lookup("draftcheck")["id"]
    with workspace.bind(owner, {}):
        folder = image_gen.cache_dir()
        folder.mkdir(exist_ok=True, parents=True)
        draft = folder / "draft.jpg"
        shutil.copyfile(BASE / "cards/brush.jpg", draft)
        shutil.copyfile(draft, folder / "unused.jpg")
        editor.save(dict(revision="v", images={"step": draft}))
        archive = maintenance.manage.backup()
        maintenance.verify(archive)
        with ZipFile(archive) as saved:
            assert saved.read(draft.relative_to(accounts.INSTANCE).as_posix()) == draft.read_bytes()
            assert not any("unused" in n for n in saved.namelist())
        for file in (draft, folder / "unused.jpg"):
            os.utime(file, (100, 100))
        maintenance.maintain()
        assert draft.is_file()
        assert not (folder / "unused.jpg").exists()
        editor.clear()
        maintenance.maintain()
        assert not draft.exists()
