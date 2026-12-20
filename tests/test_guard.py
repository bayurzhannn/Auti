import hashlib
from io import BytesIO

from PIL import Image
import pytest

import accounts
import guard
import privacy
import reference
from tests.test_platform import Client, SECRET, temporary_site  # noqa: F401


def test_consent_argon_and_legacy_upgrade():
    browser = Client()
    browser.register("sample")
    row = accounts.lookup("sample")
    assert row["password"].startswith("$argon2id$")
    with accounts.database(True) as db:
        assert db.execute("SELECT version FROM consents").fetchone()[0] == guard.VERSION
        db.execute("UPDATE families SET password=?", (accounts.password_hash(SECRET),))
    accounts.authenticate("sample", SECRET)
    assert accounts.lookup("sample")["password"].startswith("$argon2id$")


def test_padded_hibp_only_sends_prefix(monkeypatch):
    code = hashlib.sha1(SECRET.encode(), usedforsecurity=False).hexdigest().upper()
    monkeypatch.setenv("HIBP_ENABLED", "true")

    def fetch(req, timeout):
        assert req.full_url.split("/")[-1] == code[:5]
        assert req.get_header("Add-padding") == "true"
        return BytesIO((code[5:] + ":5\r\n").encode())

    monkeypatch.setattr(guard, "urlopen", fetch)
    with pytest.raises(accounts.Problem, match="утечках"):
        accounts.new_password(SECRET)
    monkeypatch.setattr(guard, "urlopen", lambda *args, **kw: BytesIO(b"unavailable"))
    with pytest.raises(accounts.Problem, match="Не удалось"):
        accounts.new_password(SECRET)


def test_pin_private_defaults_and_quota(monkeypatch):
    browser = Client()
    state = browser.register("tester")
    assert state["local"] and not state.get("pin")
    browser.call("privacy", password=SECRET, pin="739185", local=True, blur=True)
    assert browser.call("view")["view"]["blur"]
    accounts.child_lock(browser.key(), True)
    browser.call("unlock", 400, password=SECRET)
    assert browser.call("unlock", password="739185")["view"]["screen"] == "home"
    monkeypatch.setenv("LIMIT_CREATE", "1")
    owner = accounts.lookup("tester")["id"]
    guard.quota(owner, "create")
    with pytest.raises(accounts.Problem) as limited:
        guard.quota(owner, "create")
    assert limited.value.status == 429


def test_login_challenge():
    browser = Client()
    browser.register("puzzle")
    for _ in range(4):
        browser.call("login", 400, login="puzzle", password="wrong")
    result = browser.call("login", 429, login="puzzle", password=SECRET)
    assert result["image"] and result["challenge"]
    browser.call(
        "login", 429, login="puzzle", password=SECRET, challenge=result["challenge"], answer="wrong"
    )


def test_face_patch_and_scan(monkeypatch):
    image = Image.effect_noise((300, 300), 55).convert("RGB")
    before = image.tobytes()
    monkeypatch.setattr(privacy, "face_boxes", lambda _: iter([(30, 30, 230, 230)]))
    monkeypatch.setattr(privacy, "detect", lambda _: False)
    privacy.obscure(image)
    assert before != image.tobytes()
    monkeypatch.setattr(privacy, "detect", lambda _: True)
    with pytest.raises(privacy.UnsafeFrame):
        privacy.obscure(image)
    with pytest.raises(ValueError):
        guard.scan(b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE")
    monkeypatch.setenv("NEUROSTEP_ORIGIN", "https://pilot.example")
    monkeypatch.delenv("CLAMD_HOST", raising=False)
    with pytest.raises(ValueError, match="Антивирус"):
        guard.scan(b"image")
    with pytest.raises(ValueError):
        reference.read_photo("a" * 16000001)
