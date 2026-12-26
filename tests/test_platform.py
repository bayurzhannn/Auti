"""HTTP and database checks with disposable families and no external services."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from http.cookies import SimpleCookie
import sqlite3
import time
from zipfile import ZipFile

import pytest

import accounts
import app
import family
import image_gen
import library
import manage
import series
import tts
import webapp
import workspace

SECRET = "длинный тестовый пароль"


@pytest.fixture(autouse=True)
def temporary_site(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "INSTANCE", tmp_path / "instance")
    monkeypatch.setattr(library, "LIBRARY", tmp_path / "old")
    monkeypatch.setattr(webapp, "ORIGIN", "")
    monkeypatch.setattr(webapp, "COOKIE", "neurostep")
    webapp.screens.clear()
    accounts.init()
    yield
    webapp.screens.clear()


class Client:
    cookie = ""
    session = ""
    origin = "http://127.0.0.1:8560"

    def call(self, op, status=200, origin=None, **data):
        events = []

        async def receive():
            return {"type": "http.request", "body": json.dumps(dict(session=self.session, **data)).encode()}

        async def send(event):
            events.append(event)

        headers = [(b"host", self.origin.split("//")[1].encode()), (b"origin", (origin or self.origin).encode()),
                   (b"cookie", self.cookie.encode()), (b"content-type", b"application/json")]
        scope = {"type": "http", "method": "POST", "scheme": "http", "path": "/api/" + op,
                 "headers": headers, "query_string": b"", "client": ("127.0.0.1", 1)}
        asyncio.run(webapp.app(scope, receive, send))
        response = events[0]
        assert response["status"] == status, (op, response["status"])
        self.headers = dict(response["headers"])
        if b"set-cookie" in self.headers:
            line = self.headers[b"set-cookie"].decode()
            assert "HttpOnly" in line and "samesite=strict" in line.lower()
            self.cookie = line.split(";")[0]
        result = json.loads(events[-1]["body"])
        if "session" in result:
            self.session = result["session"]
        return result

    def register(self, login, **extra):
        self.call("register", login=login, password=SECRET, adult=True, **extra)
        return self.call("view")["view"]

    def act(self, view, action, **data):
        return self.call("action", action=action, revision=view["revision"], **data)["view"]

    def key(self):
        return accounts.digest(SimpleCookie(self.cookie)[webapp.COOKIE].value)


def test_signup_and_revocation():
    browser = Client()
    assert not browser.call("view")["signedIn"]
    browser.call("register", 400, login="test", password=SECRET)
    browser.call("register", 400, login="test", password="abc", adult=True)
    assert browser.register(" Семья ")["login"] == "семья"
    assert browser.headers[b"cache-control"] == b"no-store"
    row = accounts.lookup("семья")
    assert SECRET not in row["password"] and accounts.matches(row, SECRET)
    old = browser.cookie
    key = browser.key()
    assert accounts.session(key)
    browser.call("logout")
    assert not accounts.session(key) and key not in webapp.screens
    browser.cookie = old
    browser.call("action", 401, action="home")
    browser.call("login", 400, login="семья", password="wrong")
    browser.call("login", login="СЕМЬЯ", password=SECRET)
    assert browser.cookie != old
    browser.call("register", 400, login="семья", password=SECRET, adult=True)
    browser.call("view", 403, origin="https://foreign.invalid")


def test_two_families_and_restart():
    library.save_task("Старая папка", [dict(text="Возьми щётку")])
    a, b = Client(), Client()
    av, bv = a.register("one"), b.register("two")
    assert all(not c["saved"] for c in av["cards"] + bv["cards"])
    uid = av["cards"][0]["id"]
    av = a.act(av, "star", choice=uid)
    av = a.act(av, "plan", plan=[uid])
    bv = b.call("view")["view"]
    assert not bv["stars"] and not bv["plan"]
    b.call("action", 409, action="star", choice=uid, revision=av["revision"])
    with workspace.bind(accounts.lookup("one")["id"], {}):
        private = library.save_task("Моя копия", [dict(text="Возьми щётку")])
        assert app.pool().submit(library.root).result() == private.parent
        assert app.pool().submit(image_gen.cache_dir).result().parent == private.parent.parent
        assert tts.cache_dir().parent == private.parent.parent
    with workspace.bind(accounts.lookup("two")["id"], {}):
        assert library.list_tasks() == []
        with pytest.raises(ValueError):
            library.load_task(private)
        with pytest.raises(ValueError):
            library.delete_task(private)
    assert library.root() == library.LIBRARY
    webapp.screens.clear()
    reopened = a.call("view")["view"]
    assert reopened["stars"] == reopened["plan"] == [uid]
    assert not b.call("view")["view"]["stars"]
    stale = a.session
    a.session = b.session
    a.call("feedback", 409, topic="idea", comment="wrong tab")
    a.session = stale
    a.call("feedback", topic="idea", comment="Тестовый отзыв")
    with accounts.database() as db:
        assert db.execute("SELECT family FROM feedback").fetchone()[0] == accounts.lookup("one")["id"]


def test_lock_cannot_be_bypassed_by_reload_or_stale_actions():
    client = Client()
    state = client.register("lock")
    state = client.act(state, "open", choice=state["cards"][0]["id"])
    state = client.act(state, "play", title=state["title"], rows=state["rows"], review=True, voice="off")
    assert state["screen"] == "player" and "login" not in state and "cards" not in state
    client.call("action", 403, revision=state["revision"], action="home")
    client.call("action", 403, revision=state["revision"], action="edit")
    client.call("unlock", 400, password="wrong")
    after = client.act(state, "next", index=0)
    assert after["index"] == 1
    client.call("action", 409, revision=state["revision"], action="next", index=0)
    assert client.call("view")["view"]["index"] == 1
    webapp.screens.clear()
    assert client.call("view")["view"] == {"screen": "locked"}
    assert client.call("unlock", password=SECRET)["view"]["screen"] == "home"


def test_change_password_revokes_all_sessions_and_idle_expiry(monkeypatch):
    a, b = Client(), Client()
    a.register("test")
    b.call("login", login="test", password=SECRET)
    a.call("password", password=SECRET, replacement="замена пароля для теста")
    assert not b.call("view")["signedIn"]
    a.call("login", 400, login="test", password=SECRET)
    a.call("login", login="test", password="замена пароля для теста")
    now = accounts.time.time()
    monkeypatch.setattr(accounts.time, "time", lambda: now+accounts.IDLE+1)
    assert not a.call("view")["signedIn"]


def test_closed_pilot_invitation_is_single_use(monkeypatch):
    client = Client()
    client.origin = "https://pilot.example"
    monkeypatch.setattr(webapp, "ORIGIN", client.origin)
    monkeypatch.setattr(webapp, "COOKIE", "__Host-neurostep")
    assert client.call("view")["invitation"]
    code = accounts.invite()
    client.call("register", 400, login="tester", password=SECRET, adult=True)
    client.call("register", login="tester", password=SECRET, adult=True, code=code)
    assert b"Secure" in client.headers[b"set-cookie"]
    client.call("register", 400, login="second", password=SECRET, adult=True, code=code)
    accounts.throttle("example", 1)
    with pytest.raises(accounts.Problem) as limited:
        accounts.throttle("example", 1)
    assert limited.value.status == 429


def test_concurrent_profiles():
    owners = [accounts.register(str(n)+"home", SECRET) for n in (1, 2)]
    ids = [accounts.session(accounts.digest(key))["family"] for key in owners]

    def finish(i):
        with workspace.bind(ids[i % 2], {}):
            family.change("complete", str(i % 2))

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(finish, range(20)))
    for n, owner in enumerate(ids):
        with workspace.bind(owner, {}):
            records = family.summary(family.read())["records"]
            assert list(records) == [str(n)] and records[str(n)]["complete"] == 10


def test_report_requires_explicit_role_and_omits_family_identifiers():
    owner, family_user = Client(), Client()
    owner.register("organizer")
    family_user.register("private-login")
    owner.call("report", 403)
    owner.call("invite", 403)
    family_user.call("feedback", topic="success", comment="Помогло")
    row = accounts.lookup("private-login")
    with workspace.bind(row["id"], {}):
        family.change("complete", "private-quest")
    manage.set_role(accounts.lookup("organizer"), True)
    owner.call("report", 401)
    owner.call("login", login="organizer", password=SECRET)
    assert owner.call("view")["view"]["organizer"]
    report = owner.call("report")
    assert report["total"] == report["completed"] == report["active"] == 1
    assert report["notes"][0]["comment"] == "Помогло"
    assert "private-" not in json.dumps(report) and row["id"] not in json.dumps(report)
    accounts.child_lock(owner.key(), True)
    owner.call("report", 403)


def test_private_import_and_restorable_backup(tmp_path):
    old = library.save_task("Утро", [dict(text="Возьми щётку")])
    family.change("star", family.key(old))
    (old / ".secret").write_text("skip")
    (library.LIBRARY / ".deleted-test").mkdir()
    client = Client()
    client.register("owner")
    row = accounts.lookup("owner")
    assert manage.import_legacy(row) == 1 and old.exists()
    with pytest.raises(accounts.Problem):
        manage.import_legacy(row)
    with workspace.bind(row["id"], {}):
        assert family.read()["stars"] == [family.key(old)]
        assert library.load_task(library.list_tasks()[0])[0] == "Утро"
    client.call("login", login="owner", password=SECRET)
    accounts.invite()
    with ZipFile(manage.backup()) as saved:
        assert sum(name.endswith("/steps.json") for name in saved.namelist()) == 1
        assert not any(".deleted" in name or ".secret" in name for name in saved.namelist())
        path = saved.extract("neurostep.sqlite3", tmp_path)
    db = sqlite3.connect(path)
    try:
        assert db.execute("SELECT count(*) FROM families").fetchone()[0] == 1
        assert not db.execute("SELECT * FROM sessions").fetchone()
        assert not db.execute("SELECT * FROM invitations").fetchone()
    finally:
        db.close()


def test_open_trial_needs_no_invitation(monkeypatch):
    client = Client()
    client.origin = "https://trial.example"
    monkeypatch.setattr(webapp, "ORIGIN", client.origin)
    monkeypatch.setattr(webapp, "COOKIE", "__Host-neurostep")
    monkeypatch.setenv("OPEN_TEST", "true")
    entry = client.call("view")
    assert entry["trial"] and not entry["invitation"]
    client.call("register", 400, login="tester", password=SECRET)
    client.call("register", login="tester", password=SECRET, adult=True)
    assert b"Secure" in client.headers[b"set-cookie"]
    assert client.call("view")["signedIn"]


def test_open_trial_builds_a_quest_from_a_photo(monkeypatch):
    client = Client()
    monkeypatch.setenv("OPEN_TEST", "true")
    monkeypatch.setenv("NEUROSTEP_ORIGIN", "https://trial.example")
    state = client.act(client.register("tester"), "ref_start")
    state = client.act(state, "ref_select", preset="Помыть руки")
    photo = base64.b64encode((series.ROOT / "sink.png").read_bytes()).decode()
    state = client.act(state, "ref_upload", file=photo)
    until = time.monotonic() + 60
    while state["phase"] in ("analysis", "render") and time.monotonic() < until:
        time.sleep(0.05)
        state = client.act(state, "tick")
    assert (state["phase"], state["error"]) == ("review", "")
    assert state["finished"] == state["targetCount"]


def test_the_reason_for_a_refusal_reaches_the_family(monkeypatch):
    def refuse(*_):
        raise accounts.Problem("Понятная причина.")

    client = Client()
    monkeypatch.setattr("guard.scan", refuse)
    state = client.act(client.register("tester"), "ref_start")
    state = client.act(state, "ref_upload", file="aW1hZ2U=")
    until = time.monotonic() + 10
    while state["phase"] == "analysis" and time.monotonic() < until:
        time.sleep(0.02)
        state = client.act(state, "tick")
    assert state["error"] == "Понятная причина."


@pytest.mark.parametrize("title", ["Почистить зубы", "Помыть руки"])
def test_open_trial_keeps_the_built_in_example(monkeypatch, title):
    client = Client()
    monkeypatch.setenv("OPEN_TEST", "true")
    state = client.act(client.register("tester"), "ref_example", preset=title)
    until = time.monotonic() + 30
    while state["phase"] == "unpack" and time.monotonic() < until:
        time.sleep(0.05)
        state = client.act(state, "tick")
    assert (state["phase"], state["error"]) == ("review", "")
    assert state["finished"] == state["targetCount"]
