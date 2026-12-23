"""CVE-2026-137940 is ignored in CI only because ImageMath is never used here."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent


def test_only_the_agreed_vulnerability_is_ignored():
    workflow = (ROOT / ".github/workflows/security.yml").read_text("utf8")
    assert re.findall(r"--ignore-vuln[ =](\S+)", workflow) == ["CVE-2026-137940"]


def test_vulnerable_pillow_module_is_not_used():
    files = [*ROOT.glob("*.py"), *(ROOT / "scripts").glob("*.py"), *(ROOT / "eval").glob("*.py")]
    assert len(files) > 10
    assert not [f.name for f in files if "ImageMath" in f.read_text("utf8")]
