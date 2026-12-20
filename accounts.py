"""SQLite persistence for the single-host pilot. No personal files in the web root."""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from threading import BoundedSemaphore
from uuid import uuid4

import guard
from common import BASE_DIR

INSTANCE = (BASE_DIR / os.getenv("NEUROSTEP_DATA", "instance")).resolve()
IDLE = 8 * 3600
LIFETIME = 7 * 86400
_hash_slots = BoundedSemaphore(3)


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@contextmanager
def database(write=False):
    db = sqlite3.connect(INSTANCE / "neurostep.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def init():
    if INSTANCE.is_relative_to(BASE_DIR / "static"):
        raise RuntimeError("Private storage must be outside static")
    INSTANCE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS families (
          id TEXT PRIMARY KEY, login TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
          joined INTEGER NOT NULL, profile TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS sessions (
          digest TEXT PRIMARY KEY, family TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
          created INTEGER NOT NULL, touched INTEGER NOT NULL, child INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS session_family ON sessions(family);
        CREATE TABLE IF NOT EXISTS limits (bucket TEXT PRIMARY KEY, until INTEGER, attempts INTEGER);
        CREATE TABLE IF NOT EXISTS invitations (digest TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS organizers (
          family TEXT PRIMARY KEY REFERENCES families(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS feedback (
          id INTEGER PRIMARY KEY, family TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
          sent INTEGER NOT NULL, topic TEXT NOT NULL, comment TEXT NOT NULL
        );
        """)

        db.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
        for path in sorted((BASE_DIR / "migrations").glob("*.sql")):
            if not db.execute("SELECT 1 FROM migrations WHERE name=?", (path.name,)).fetchone():
                db.executescript("BEGIN IMMEDIATE;\n" + path.read_text("utf8"))
                db.execute("INSERT INTO migrations VALUES(?)", (path.name,))
                db.commit()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def login_name(value):
    return unicodedata.normalize("NFKC", value.strip()).casefold()


def password_hash(password, salt=None):
    # OWASP scrypt profile with 32 MiB per verification. Limit simultaneous work.
    salt = salt or secrets.token_hex(16)
    with _hash_slots:
        result = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=3, maxmem=64 * 1024**2
        )
    return "scrypt-v1$" + salt + "$" + result.hex()


def new_password(password):
    if not 12 <= len(password) <= 128 or not password.strip():
        raise Problem("Придумайте пароль от 12 до 128 символов.")
    guard.check_breach(password)
    with _hash_slots:
        return guard.HASHER.hash(password)


def matches(row, password):
    saved = row["password"] if row else guard.DUMMY
    if not saved.startswith("scrypt-v1$"):
        with _hash_slots:
            return guard.verify(saved, password) and row is not None
    actual = password_hash(password, saved.split("$")[1])
    return hmac.compare_digest(saved, actual) and row is not None


def throttle(bucket, maximum, seconds=600):
    now = int(time.time())
    with database(True) as db:
        db.execute("DELETE FROM limits WHERE until<=?", (now,))
        row = db.execute("SELECT attempts FROM limits WHERE bucket=?", (bucket,)).fetchone()
        if row and row[0] >= maximum:
            raise Problem("Слишком много попыток. Подождите несколько минут.", 429)
        db.execute(
            """INSERT INTO limits VALUES(?,?,1) ON CONFLICT(bucket)
                      DO UPDATE SET attempts=attempts+1""",
            (bucket, now + seconds),
        )


def invite():
    code = secrets.token_urlsafe(15)
    with database(True) as db:
        db.execute("DELETE FROM invitations WHERE expires<=?", (time.time(),))
        db.execute("INSERT INTO invitations VALUES(?,?)", (digest(code), int(time.time()) + 7 * 86400))
    return code


def issue(db, family):
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE created<=? OR touched<=?", (now - LIFETIME, now - IDLE))
    db.execute(
        "INSERT INTO sessions(digest,family,created,touched) VALUES(?,?,?,?)",
        (digest(token), family, now, now),
    )
    return token


def register(login, password, code=None):
    if not re.fullmatch(r"[a-zа-яё0-9][a-zа-яё0-9_.-]{2,31}", login):
        raise Problem(
            "Логин от 3 до 32 символов. Используйте буквы, цифры, точку, дефис или подчёркивание."
        )
    hashed = new_password(password)
    family = uuid4().hex
    with database(True) as db:
        if (
            code is not None
            and not db.execute(
                "DELETE FROM invitations WHERE digest=? AND expires>?", (digest(code), time.time())
            ).rowcount
        ):
            raise Problem("Проверьте код приглашения или запросите новый у организатора.")
        try:
            db.execute(
                "INSERT INTO families(id,login,password,joined) VALUES(?,?,?,?)",
                (family, login, hashed, int(time.time())),
            )
        except sqlite3.IntegrityError:
            raise Problem("Не удалось зарегистрировать этот логин. Выберите другой.") from None
        guard.consent(db, family, "adult-terms-privacy")
        return issue(db, family)


def lookup(login):
    with database() as db:
        return db.execute("SELECT * FROM families WHERE login=?", (login,)).fetchone()


def authenticate(login, password):
    bucket = "login:" + digest(login)
    throttle(bucket, 10)
    row = lookup(login)
    if not matches(row, password):
        raise Problem("Логин или пароль не подошёл.")
    with database(True) as db:
        if not db.execute(
            "SELECT 1 FROM families WHERE id=? AND password=?", (row["id"], row["password"])
        ).fetchone():
            raise Problem("Пароль изменился. Войдите заново.")
        db.execute("DELETE FROM limits WHERE bucket=?", (bucket,))
        if row["password"].startswith("scrypt-v1$"):
            db.execute(
                "UPDATE families SET password=? WHERE id=?", (guard.HASHER.hash(password), row["id"])
            )
        return issue(db, row["id"])


def session(key):
    now = int(time.time())
    with database() as db:
        user = db.execute(
            """SELECT s.family, s.child, s.touched, f.login,
            EXISTS(SELECT 1 FROM organizers WHERE family=s.family) AS organizer FROM sessions s
            JOIN families f ON f.id=s.family WHERE s.digest=? AND s.touched>? AND s.created>?""",
            (key, now - IDLE, now - LIFETIME),
        ).fetchone()
        if user and now - user["touched"] >= 60:
            db.execute("UPDATE sessions SET touched=? WHERE digest=?", (now, key))
        return user


def revoke(key):
    with database(True) as db:
        db.execute("DELETE FROM sessions WHERE digest=?", (key,))


def child_lock(key, value):
    with database(True) as db:
        db.execute("UPDATE sessions SET child=? WHERE digest=?", (int(value), key))


def verify_adult(user, password, pin=False):
    bucket = "adult:" + user["family"]
    throttle(bucket, 10)
    row = lookup(user["login"])
    code = options["pin"] if pin and (options := guard.options(user["family"])) else None
    if not (guard.verify(code, password) if code else matches(row, password)):
        raise Problem("Проверьте PIN или пароль родителя.")
    with database(True) as db:
        db.execute("DELETE FROM limits WHERE bucket=?", (bucket,))
    return row


def replace_password(row, password):
    hashed = new_password(password)
    with database(True) as db:
        if not db.execute(
            "UPDATE families SET password=? WHERE id=? AND password=?", (hashed, row["id"], row["password"])
        ).rowcount:
            raise Problem("Пароль изменился. Войдите заново.")
        db.execute("DELETE FROM sessions WHERE family=?", (row["id"],))


def feedback(family, topic, comment):
    if topic not in ("idea", "issue", "success") or not 1 <= len(comment.strip()) <= 1000:
        raise Problem("Выберите тему и напишите от 1 до 1000 символов.")
    throttle("feedback:" + family, 5)
    with database(True) as db:
        db.execute(
            "INSERT INTO feedback(family,sent,topic,comment) VALUES(?,?,?,?)",
            (family, int(time.time()), topic, comment.strip()),
        )
