"""Local configuration, safe diagnostics and atomic file writes."""
import logging
import os
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
log = logging.getLogger("neurostep")
log.setLevel(logging.INFO)
log.propagate = False
if not log.handlers:
    try:
        folder = BASE_DIR / os.getenv("LOG_DIR", "logs")
        folder.mkdir(exist_ok=True, parents=True)
        handler = RotatingFileHandler(folder / "app.log", maxBytes=1_000_000,
                                      backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)


def failure(service, exc):
    # Never include exception text, URLs, prompts or credentials in diagnostics.
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    code = code if isinstance(code, int) else None
    log.warning("%s: %s status=%s", service, type(exc).__name__, code)
    return code


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)

