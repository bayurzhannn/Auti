"""Account controls. Remote checks are off in the offline demonstration."""

import hashlib
import hmac
import io
import os
import re
import secrets
import time
import base64
from datetime import date
from urllib.request import Request, urlopen

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from PIL import Image, ImageDraw, ImageFont

import accounts
from common import BASE_DIR

VERSION = "2026-01"
HASHER = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
DUMMY = HASHER.hash(secrets.token_urlsafe(32))
QUOTAS = {"create": 30, "prepare": 50, "redraw": 50, "ref_generate": 15, "ref_retry": 15}
PRIVATE = re.compile(
    r"(?i)(?:\b(?:имя|фамилия|дата рождения|меня зовут|реб[её]нка зовут|фио)\b|"
    r"\b\d{1,2}[-./]\d{1,2}[-./]\d{2,4}\b|\S+@\S+|\d(?:[ ()+-]*\d){8,})"
)


def no_identity(value):
    if PRIVATE.search(value):
        raise ValueError("Уберите из текста личные данные ребёнка и контакты.")


def verify(encoded, candidate):
    try:
        return HASHER.verify(encoded, candidate)
    except (VerificationError, InvalidHashError):
        return False


def check_breach(password):
    if not os.getenv("NEUROSTEP_ORIGIN") and os.getenv("HIBP_ENABLED") != "true":
        return
    # Pwned Passwords range protocol. Never log or persist the prefix.
    token = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    req = Request(
        "https://api.pwnedpasswords.com/range/" + token[:5],
        headers={"Add-Padding": "true", "User-Agent": "NeuroStep"},
    )
    try:
        # Fixed HTTPS origin and hex prefix.
        with urlopen(req, timeout=5) as response:  # nosec B310
            rows = response.read(512000).decode("ascii").splitlines()
        if not rows or not all(re.fullmatch(r"[A-F0-9]{35}:\d+", line) for line in rows):
            raise ValueError()
    except (OSError, ValueError):
        raise accounts.Problem(
            "Не удалось проверить пароль по базе утечек. Попробуйте позже.", 503
        ) from None
    if any(line[:35] == token[5:] and int(line[36:]) for line in rows):
        raise accounts.Problem("Этот пароль встречался в утечках. Придумайте другой.")


def consent(db, owner, purpose, detail=""):
    db.execute(
        "INSERT INTO consents(family,purpose,version,accepted_at,detail) VALUES(?,?,?,?,?)",
        (owner, purpose, VERSION, int(time.time()), detail),
    )


def options(owner):
    with accounts.database() as db:
        return db.execute("SELECT * FROM users WHERE id=?", (owner,)).fetchone()


def configure(owner, pin, local, blur):
    if pin and (not re.fullmatch(r"[0-9]{6}", pin) or len(set(pin)) < 3 or pin in ("123456", "654321")):
        raise accounts.Problem("Задайте шесть цифр PIN без простых последовательностей.")
    encoded = HASHER.hash(pin) if pin else None
    with accounts.database(True) as db:
        db.execute(
            "UPDATE users SET local_only=?,blur=?,pin=COALESCE(?,pin) WHERE id=?",
            (local, blur, encoded, owner),
        )
        consent(db, owner, "preferences", f"local={int(local)},blur={int(blur)}")


def quota(owner, kind):
    if kind == "replay_frame":
        kind = "redraw"
    if kind not in QUOTAS:
        return
    limit = int(os.getenv("LIMIT_" + kind.upper(), QUOTAS[kind]))
    with accounts.database(True) as db:
        row = db.execute(
            """INSERT INTO usage VALUES(?,?,?,1)
             ON CONFLICT(family,day,kind) DO UPDATE SET units=units+1 RETURNING units""",
            (owner, date.today().isoformat(), kind),
        ).fetchone()
        if row[0] > limit:
            raise accounts.Problem("Лимит на сегодня исчерпан. Используйте готовые квесты.", 429)


def scan(raw):
    """Scan before decoding. Production fails closed if the private clamd is unavailable."""
    import socket
    import struct

    host = os.getenv("CLAMD_HOST")
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in raw:
        raise ValueError("Файл заблокирован.")
    if os.getenv("OPEN_TEST") == "true":
        raise accounts.Problem("В тестовой версии загрузка фото и видео отключена.")
    if not host and not os.getenv("NEUROSTEP_ORIGIN"):
        return
    try:
        if not host:
            raise OSError()
        with socket.create_connection((host, 3310), timeout=5) as sock:
            sock.sendall(b"zINSTREAM\0")
            for start in range(0, len(raw), 65536):
                block = raw[start : start + 65536]
                sock.sendall(struct.pack(">I", len(block)) + block)
            sock.sendall(b"\0" * 4)
            if sock.recv(1024).rstrip(b"\0") != b"stream: OK":
                raise ValueError("Не удалось подтвердить безопасность файла.")
    except OSError:
        raise ValueError("Антивирус недоступен. Попробуйте позже.") from None


def challenge(bucket, data):
    """One use, short-lived local image challenge after repeated failed logins."""
    now = int(time.time())
    with accounts.database(True) as db:
        row = db.execute("SELECT attempts FROM limits WHERE bucket=? AND until>?", (bucket, now)).fetchone()
        if not row or row[0] < 4 or row[0] >= 10:
            return None
        db.execute("DELETE FROM challenges WHERE expires<=?", (now,))
        old = db.execute(
            "DELETE FROM challenges WHERE digest=? AND bucket=? RETURNING answer",
            (accounts.digest(str(data.get("challenge", ""))), bucket),
        ).fetchone()
        if old and hmac.compare_digest(old[0], accounts.digest(str(data.get("answer", "")))):
            return None
        code = "".join(secrets.choice("23456789") for _ in range(5))
        key = secrets.token_urlsafe(20)
        db.execute(
            "INSERT INTO challenges VALUES(?,?,?,?)",
            (accounts.digest(key), bucket, accounts.digest(code), now + 120),
        )
    image = Image.new("RGB", (175, 65), "#edf6ed")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(BASE_DIR / "static/Nunito.ttf"), 33)
    for i, digit in enumerate(code):
        draw.text((12 + i * 31, 3 + secrets.randbelow(14)), digit, font=font, fill="#154839")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return dict(
        challenge=key,
        image=base64.b64encode(buf.getvalue()).decode(),
        error="Введите цифры с картинки и повторите вход.",
    )
