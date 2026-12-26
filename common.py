"""Local configuration, safe diagnostics and atomic file writes."""
import logging
import json
from contextvars import ContextVar
from datetime import datetime, timezone

request_id = ContextVar("request_id", default="background")


class SafeFormat(logging.Formatter):
    def format(self, record):
        item = dict(time=datetime.now(timezone.utc).isoformat(), level=record.levelname,
                    request_id=request_id.get(), event=getattr(record,"event","service"))
        for name in ("component","reason","status"):
            if hasattr(record,name):
                item[name] = getattr(record,name)
        return json.dumps(item, ensure_ascii=False)

import os
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


def open_test():
    """The throwaway public site on free hosting, see render.yaml."""
    return os.getenv("OPEN_TEST") == "true"


if os.getenv("NEUROSTEP_STAGE", "dev") == "dev":
    load_dotenv(BASE_DIR / ".env")
    if open_test():
        # The free host assigns the public address itself.
        os.environ.setdefault("NEUROSTEP_ORIGIN", os.getenv("RENDER_EXTERNAL_URL", ""))
else:
    if os.getenv("OPEN_TEST"):
        raise RuntimeError("OPEN_TEST is only for a throwaway site without family data")
    if not os.getenv("NEUROSTEP_ORIGIN") or not os.getenv("PRIVACY_CONTACT") or not os.getenv("CLAMD_HOST"):
        raise RuntimeError("Configure HTTPS, the privacy contact and ClamAV before deployment")
    if os.getenv("ENCRYPTED_STORAGE_VERIFIED") != "true":
        raise RuntimeError("Verify the encrypted data mount before deployment")
    for name in ("OPENAI_API_KEY", "HF_TOKEN", "POLLINATIONS_API_KEY", "GROQ_API_KEY", "TIPTOP_TEST_SECRET",
                 "PADDLE_SANDBOX_API_KEY","PADDLE_SANDBOX_WEBHOOK_SECRET"):
        if os.getenv(name):
            raise RuntimeError("Use mounted secrets outside development")
        if os.getenv(name + "_FILE"):
            os.environ[name] = Path(os.environ[name + "_FILE"]).read_text("utf8").strip()
log = logging.getLogger("neurostep")
log.setLevel(logging.INFO)
log.propagate = False
handler: logging.Handler
if not log.handlers:
    try:
        folder = BASE_DIR / os.getenv("LOG_DIR", "logs")
        folder.mkdir(exist_ok=True, parents=True)
        handler = RotatingFileHandler(folder / "app.log", maxBytes=1_000_000,
                                      backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(SafeFormat())
    log.addHandler(handler)


def failure(service, exc):
    # Never include exception text, URLs, prompts or credentials in diagnostics.
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    code = code if isinstance(code, int) else None
    import re
    component = service if re.fullmatch(r"[A-Za-z _-]{1,32}", service) else "other"
    log.warning("operation failed", extra=dict(event="failure", component=component,
                                               reason=type(exc).__name__, status=code))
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
