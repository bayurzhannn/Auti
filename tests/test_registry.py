import time
import pytest
import accounts
import library
import maintenance
from matcher import BASE
import registry
import workspace
from tests.test_platform import Client, SECRET, temporary_site  # noqa: F401


def save(owner):
    with workspace.bind(owner, {}):
        return library.save_task("Утро", [dict(text="Возьми щётку")], [BASE / "cards/brush.jpg"])


def test_restore_and_expire(monkeypatch):
    Client().register("sample")
    owner = accounts.lookup("sample")["id"]
    path = save(owner)
    with workspace.bind(owner, {}):
        library.delete_task(path)
        key = registry.trash_list()[0]["id"]
        with workspace.bind("another", {}), pytest.raises(ValueError):
            registry.restore(key)
        new = registry.restore(key)
        assert (new / "step_1.jpg").exists()
        library.delete_task(new)
        now = time.time()
        monkeypatch.setattr(time, "time", lambda: now + 31 * 86400)
        registry.purge()
        assert not list(library.root().glob(".deleted-*"))


def test_backup_detects_corruption():
    Client().register("sample")
    owner = accounts.lookup("sample")["id"]
    folder = save(owner)
    maintenance.maintain()
    first = list((accounts.INSTANCE / "backups").glob("*.zip"))
    assert len(first) == 1
    maintenance.verify(first[0])
    (folder / "step_1.jpg").write_bytes(b"bad")
    with pytest.raises(ValueError):
        maintenance.verify(maintenance.manage.backup())


def test_support_access_and_account_deletion():
    a, b = Client(), Client()
    a.register("family")
    b.register("organizer")
    owner = accounts.lookup("family")["id"]
    path = save(owner)
    token = a.call("ticket", password=SECRET)["code"]
    b.call("support-check", 403, ticket=token)
    with accounts.database(True) as db:
        db.execute("INSERT INTO organizers VALUES(?)", (accounts.lookup("organizer")["id"],))
    assert b.call("support-check", ticket=token) == {"files": 1, "damaged": 0}
    b.call("support-check", 403, ticket=token)
    with accounts.database() as db:
        assert db.execute("SELECT family FROM audit_log").fetchone()[0] == owner
    a.call("erase", 400, confirm="other", password=SECRET)
    a.call("erase", confirm="family", password=SECRET)
    assert not path.exists() and not accounts.lookup("family")
    assert accounts.lookup("organizer")
    with accounts.database() as db:
        assert not db.execute("SELECT * FROM step_images").fetchall()
