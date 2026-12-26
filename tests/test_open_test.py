"""The throwaway public version: automatic address, unscanned photos, never mixed with the pilot."""

import base64
import os
import subprocess
import sys

import pytest

import accounts
import clips
from common import BASE_DIR
import photo_draft
import reference
import series


def start(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("NEUROSTEP_", "RENDER", "OPEN_TEST"))}
    code = "import common,os;print(os.getenv('NEUROSTEP_ORIGIN'))"
    return subprocess.run(
        [sys.executable, "-c", code], cwd=BASE_DIR, env=env | extra, capture_output=True, text=True, timeout=30
    )


def test_hosting_address_is_used(tmp_path):
    ready = start(OPEN_TEST="true", RENDER_EXTERNAL_URL="https://trial.example", LOG_DIR=str(tmp_path))
    assert ready.stdout.strip() == "https://trial.example", ready.stderr


def test_pilot_refuses_open_registration(tmp_path):
    pilot = start(
        OPEN_TEST="true",
        NEUROSTEP_STAGE="staging",
        NEUROSTEP_ORIGIN="https://pilot.example",
        PRIVACY_CONTACT="privacy@example.org",
        CLAMD_HOST="clamav",
        ENCRYPTED_STORAGE_VERIFIED="true",
        LOG_DIR=str(tmp_path),
    )
    assert pilot.returncode and "OPEN_TEST" in pilot.stderr


def public(monkeypatch, trial):
    monkeypatch.setenv("NEUROSTEP_ORIGIN", "https://trial.example")
    monkeypatch.delenv("CLAMD_HOST", raising=False)
    monkeypatch.setenv("OPEN_TEST", trial)


def test_only_the_throwaway_site_takes_unscanned_photos(monkeypatch):
    photo = base64.b64encode((series.ROOT / "sink.png").read_bytes()).decode()
    public(monkeypatch, "true")
    assert reference.read_photo(photo)
    public(monkeypatch, "")
    with pytest.raises(ValueError):
        reference.read_photo(photo)


def test_videos_are_not_accepted(monkeypatch):
    public(monkeypatch, "true")
    with pytest.raises(accounts.Problem, match="только фото"):
        clips._decode(base64.b64encode(b"video").decode())


def test_the_slow_free_server_gets_more_time(monkeypatch):
    monkeypatch.setattr(photo_draft.time, "monotonic", lambda: 1000)
    public(monkeypatch, "")
    assert photo_draft.deadline(30) == 1030
    public(monkeypatch, "true")
    assert photo_draft.deadline(30) == 1300
