"""The throwaway public version: automatic address, no photos, never mixed with the pilot."""

import base64
import os
import subprocess
import sys

import pytest

import accounts
from common import BASE_DIR
import reference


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


def test_photos_are_not_accepted(monkeypatch):
    monkeypatch.setenv("OPEN_TEST", "true")
    with pytest.raises(accounts.Problem, match="тестовой версии"):
        reference.read_photo(base64.b64encode(b"image").decode())
