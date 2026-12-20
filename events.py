"""Opt-in technical instrumentation. No captions, contact data or media in event rows."""

import os
import time
from uuid import uuid4

import accounts
from common import request_id

NAMES = {
    "quest_created",
    "quest_started",
    "step_shown",
    "step_done",
    "step_back",
    "help_pressed",
    "pause",
    "audio_played",
    "quest_completed",
    "quest_abandoned",
    "image_regenerated",
    "support_recorded",
}


def enabled():
    return os.getenv("EVENTS_ENABLED") == "true"


def emit(owner, state, name, pos=None, duration=0, uid=None, support=None):
    if not enabled():
        return
    assert name in NAMES
    with accounts.database(True) as db:
        db.execute("INSERT OR IGNORE INTO event_profiles VALUES(?,?)", (uuid4().hex, owner))
        profile = db.execute("SELECT profile FROM event_profiles WHERE family=?", (owner,)).fetchone()[0]
        quest = accounts.digest(profile + (uid or state.get("uid") or state.get("workflow", "")))
        now = int(time.time() * 1000)
        db.execute(
            """INSERT INTO events(profile,quest,run,name,step,ts_ms,duration_ms,support)
                      VALUES(?,?,?,?,?,?,?,?)""",
            (profile, quest, state.get("run", ""), name, pos, now, max(0, round(duration * 1000)), support),
        )
        db.execute("DELETE FROM events WHERE profile=? AND ts_ms<?", (profile, now - 28 * 86400000))


def transition(owner, before, state, action, event):
    if not enabled() or state.get("error"):
        return
    screen = state.get("screen")
    prev = before.get("screen")
    step = before.get("index", 0) + 1
    now = time.monotonic()
    elapsed = max(0, now - before.get("shown_at", now))
    if action in ("create", "manual", "open", "ref_start"):
        state["workflow"] = uuid4().hex
    if action in ("redraw", "replay_frame"):
        state["regenerating"] = event.get("index", 0) + 1
    if action == "tick" and screen == "preview" and state.get("regenerating"):
        position = state.pop("regenerating")
        if not state["steps"][position - 1].get("retry"):
            emit(owner, state, "image_regenerated", position)
    if (
        action in ("save", "play", "duplicate", "ref_commit")
        and state.get("directory")
        and (not before.get("directory") or before["directory"] != state["directory"])
    ):
        emit(owner, state, "quest_created")
    if screen == "player" and prev != "player":
        state.update(run=uuid4().hex, started=now, shown_at=now, spent=0)
        emit(owner, state, "quest_started")
        emit(owner, state, "step_shown", state["index"] + 1)
    if prev != "player":
        return
    if action == "unlock":
        emit(owner, before, "quest_abandoned", step, now - before.get("started", now))
    elif action in ("pause", "help") and not before.get("paused"):
        state["spent"] = state.get("spent", 0) + elapsed
        emit(owner, state, "pause" if action == "pause" else "help_pressed", step, elapsed)
    elif action == "continue":
        state["shown_at"] = now
    elif action in ("next", "previous") and state.get("index") != before["index"]:
        emit(
            owner,
            state,
            "step_done" if action == "next" else "step_back",
            step,
            elapsed + state.get("spent", 0),
        )
        state.update(shown_at=now, spent=0)
        if screen == "finale":
            emit(owner, state, "quest_completed", duration=now - before.get("started", now))
        else:
            emit(owner, state, "step_shown", state["index"] + 1)


def report(owner, choices):
    if not enabled():
        return None
    with accounts.database() as db:
        row = db.execute("SELECT profile FROM event_profiles WHERE family=?", (owner,)).fetchone()
        if not row:
            return None
        keys = {accounts.digest(row[0] + uid): uid for uid in choices}
        rows = db.execute(
            """SELECT quest,step,name,duration_ms,support FROM events
                WHERE profile=? AND ts_ms>=? ORDER BY id""",
            (row[0], int(time.time() * 1000) - 7 * 86400000),
        ).fetchall()
    total = 0
    steps = {}
    for r in rows:
        uid = keys.get(r["quest"])
        if not uid:
            continue
        total += int(r["name"] == "quest_completed")
        if r["step"] is None:
            continue
        item = steps.setdefault(
            (uid, r["step"]), dict(uid=uid, step=r["step"], help=0, seconds=0, count=0, support="")
        )
        if r["name"] == "step_done":
            item["seconds"] += r["duration_ms"] / 1000
            item["count"] += 1
        elif r["name"] == "help_pressed":
            item["help"] += 1
        elif r["name"] == "support_recorded":
            item["support"] = r["support"]
    return dict(total=total, steps=sorted(steps.values(), key=lambda r: -r["help"]))


def diagnostic(stage, provider, elapsed, ok, retry=False, cost=0):
    if os.getenv("DIAGNOSTICS_ENABLED") != "true":
        return
    try:
        with accounts.database(True) as db:
            db.execute(
                """INSERT INTO diagnostics(request_id,ts,stage,provider,duration_ms,ok,retry,cost)
                          VALUES(?,?,?,?,?,?,?,?)""",
                (request_id.get(), int(time.time()), stage, provider, int(elapsed * 1000), ok, retry, cost),
            )
            db.execute("DELETE FROM diagnostics WHERE ts<?", (time.time() - 7 * 86400,))
    except Exception:
        # Diagnostics must never interrupt playback or a fallback.
        from common import log

        log.warning("diagnostics unavailable")


def performance():
    if os.getenv("DIAGNOSTICS_ENABLED") != "true":
        return []
    with accounts.database() as db:
        return [
            dict(r)
            for r in db.execute("""SELECT stage, count(*) calls,
            round(avg(duration_ms)) ms, sum(1-ok) errors, sum(retry) retries, round(sum(cost),4) cost
            FROM diagnostics GROUP BY stage ORDER BY stage""")
        ]
