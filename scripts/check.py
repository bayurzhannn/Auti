"""One command for development, pre-commit and CI."""

from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
formatted = "paddle_api.py paddle_billing.py tests/test_paddle.py subscriptions.py payment_events.py routines.py tiptop.py tests/test_membership.py tests/test_removal.py tests/test_release.py billing.py tests/test_budget.py accounts.py editor.py events.py guard.py maintenance.py providers.py quality.py registry.py eval scripts tests/test_editor.py tests/test_events.py tests/test_evaluation.py tests/test_guard.py tests/test_planner.py tests/test_quality.py tests/test_registry.py tests/test_responsive.py tests/browser_quality.py".split()
files = sorted(p.name for p in ROOT.glob("*.py"))
checks = [
    [sys.executable, "scripts/verify_audit.py"],
    [sys.executable, "-m", "ruff", "check", *files, "tests", "scripts", "eval"],
    [sys.executable, "-m", "ruff", "format", "--check", *formatted],
    [sys.executable, "-m", "mypy", *files],
    [shutil.which("node") or "node", "node_modules/eslint/bin/eslint.js", "static", "scripts"],
    [sys.executable, "-m", "bandit", "-q", "-ll", "-ii", *files],
]
if __name__ == "__main__":
    for cmd in checks:
        subprocess.run(cmd, cwd=ROOT, check=True)
