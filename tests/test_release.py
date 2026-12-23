"""Dry-run real release logic using a fake Docker engine. No network, host config or real mounts."""

import asyncio
from ipaddress import ip_address, ip_network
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


def bash():
    shell = (
        Path("C:/Program Files/Git/bin/bash.exe")
        if os.name == "nt"
        else Path(shutil.which("bash") or "/bin/bash")
    )
    if not shell.exists():
        pytest.skip("Test requires Bash (Git for Windows or Linux)")
    return shell


def test_host_parts_fit_together():
    host = yaml.safe_load((ROOT / "ops/host/compose.yaml").read_text("utf8"))
    network = host["networks"]["pilot"]
    pool = network["ipam"]["config"][0]
    proxy = host["services"]["caddy"]["networks"]["pilot"]["ipv4_address"]
    assert network["name"] == "neurostep"
    # Docker hands out addresses from ip_range only, so nobody else can become the trusted proxy.
    assert ip_address(proxy) in ip_network(pool["subnet"])
    assert ip_address(proxy) not in ip_network(pool["ip_range"])
    setup = (ROOT / "ops/setup.sh").read_text("utf8")
    assert f"FORWARDED_ALLOW_IPS={proxy}\n" in setup and "CLAMD_HOST=clamav\n" in setup
    assert "clamav" in host["services"] and "ports" not in host["services"]["clamav"]
    assert "reverse_proxy neurostep:8560" in (ROOT / "ops/host/Caddyfile").read_text("utf8")
    assert "ConcurrentDatabaseReload no" in (ROOT / "ops/host/clamd.conf").read_text("utf8")


@pytest.mark.parametrize(
    "state,expected",
    [
        ("closed", ["cryptsetup open", "mount /dev/mapper/neurostep", "docker start neurostep"]),
        ("mounted", ["docker start neurostep"]),
        ("wrong", ["cryptsetup open"]),
    ],
)
def test_unlock_after_reboot(tmp_path, state, expected):
    """The site starts only after the owner has opened the encrypted storage."""
    script = tmp_path / "neurostep.sh"
    script.write_text(
        (ROOT / "ops/neurostep.sh").read_text("utf8").replace("\r\n", "\n"), "utf8", newline="\n"
    )
    prelude = """
export NEUROSTEP_HOME="$PWD" NEUROSTEP_VAULT="$PWD" NEUROSTEP_STORE="$PWD/store"
id(){ echo 0; }
findmnt(){ if [ "$STATE" = mounted ]; then echo /dev/mapper/neurostep; else return 1; fi; }
cryptsetup(){ echo "cryptsetup $*" >> calls; [ "$STATE" != wrong ]; }
mount(){ echo "mount $*" >> calls; }
docker(){ echo "docker $*" >> calls; echo healthy; }
sleep(){ :; }
source ./neurostep.sh unlock
"""
    result = subprocess.run(
        [str(bash()), "--noprofile", "--norc", "-c", prelude],
        cwd=tmp_path,
        env=dict(os.environ, STATE=state),
        timeout=25,
        check=False,
        capture_output=True,
    )
    calls = [c for c in (tmp_path / "calls").read_text().splitlines() if "inspect" not in c]
    assert len(calls) == len(expected) and all(c.startswith(e) for c, e in zip(calls, expected))
    assert (result.returncode == 0) is (state != "wrong")


def test_setup_never_formats_existing_storage():
    setup = (ROOT / "ops/setup.sh").read_text("utf8")
    before, _, rest = setup.partition('if [ ! -e "$store" ]; then\n')
    creation, _, after = rest.partition("\nfi\n")
    assert "cryptsetup luksFormat" in creation and "mkfs" in creation
    assert not any(tool in before + after for tool in ("luksFormat", "mkfs", 'fallocate -l "$'))


def test_release_round_trip(tmp_path):
    shell = bash()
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
    run) echo "$*" >> calls; if [ "$2" = "-d" ]; then echo "${!#}" > running; fi ;;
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
    for call in (tmp_path / "calls").read_text().splitlines():
        # A missing encrypted folder must stop the start. Docker creates a plain one for "-v".
        assert " -v " not in call and call.count("--mount type=bind,") == 2
        if call.startswith("run -d"):
            assert "--network neurostep " in call
            # Family photos in memory must not reach the unencrypted swap file.
            assert "--memory 1200m --memory-swap 1200m " in call
