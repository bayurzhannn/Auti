"""Dry-run real release logic using a fake Docker engine. No network, host config or real mounts."""

import asyncio
import os
from pathlib import Path
import shutil
import subprocess
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_private_readiness_failure(monkeypatch):
    import webapp

    def unavailable():
        raise OSError("sensitive server path")

    monkeypatch.setattr(webapp, "storage_ready", unavailable)
    result = asyncio.run(webapp.health(None))
    assert result.status_code == 503 and result.body == b'{"ok":false}'


def test_container_configuration():
    service = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["app"]
    assert service["ports"] == ["127.0.0.1:8560:8560"]
    assert service["environment"]["EVENTS_ENABLED"] == "false"
    assert service["read_only"]
    assert "USER 10001:10001" in (ROOT / "Dockerfile").read_text()
    ignores = (ROOT / ".dockerignore").read_text()
    assert ignores.startswith("**") and "!library" not in ignores and "!instance" not in ignores
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        assert yaml.safe_load(workflow.read_text())["jobs"]
    assert (ROOT / "VERSION").read_text().strip() in (ROOT / "CHANGELOG.md").read_text("utf8")


def test_release_round_trip(tmp_path):
    shell = (
        Path("C:/Program Files/Git/bin/bash.exe")
        if os.name == "nt"
        else Path(shutil.which("bash") or "/bin/bash")
    )
    if not shell.exists():
        pytest.skip("Test requires Bash (Git for Windows or Linux)")
    script = tmp_path / "release.sh"
    script.write_text((ROOT / "ops/release.sh").read_text().replace("\r\n", "\n"), newline="\n")
    (tmp_path / "config").write_text("NEUROSTEP_STAGE=staging\n", newline="\n")
    prelude = """
export NEUROSTEP_HOME="$PWD" NEUROSTEP_SECRETS="$PWD" NEUROSTEP_VOLUME="$PWD"
flock(){ :; }
findmnt(){ echo /dev/mapper/test; }
lsblk(){ echo "$FS"; }
docker(){
  case "$1" in
    build) : ;;
    inspect) if [ "$(cat running)" = "$BAD" ]; then echo unhealthy; else echo healthy; fi ;;
    run) if [ "$2" = "-d" ]; then echo "${!#}" > running; fi ;;
    rm) echo stopped > running ;;
  esac
}
sleep(){ :; }
source ./release.sh "$@"
"""

    def run(*args, fs="crypt", bad="none"):
        return subprocess.run(
            [str(shell), "--noprofile", "--norc", "-c", prelude, "release", *args],
            cwd=tmp_path,
            env=dict(os.environ, FS=fs, BAD=bad),
            timeout=25,
            check=False,
        ).returncode

    a, b, c = ("a" * 40, "b" * 40, "c" * 40)
    assert run("install", a, fs="plain") != 0
    assert not (tmp_path / "running").exists()
    assert run("install", a) == run("install", b) == 0
    assert run("rollback") == 0
    assert (tmp_path / "running").read_text().strip() == "neurostep:" + a
    assert run("install", c, bad="neurostep:" + c) != 0
    assert (tmp_path / "running").read_text().strip() == "neurostep:" + a
