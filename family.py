"""Local, anonymous planning and usage counters for one family."""
from datetime import date, timedelta
import hashlib
import json
from threading import RLock

from uuid import uuid4
from common import atomic_write, failure
from contextlib import nullcontext

import accounts
import routines
import workspace
import library

DEFAULTS = {"notify": False, "volume": 75, "speed": 90, "voice": "button", "next": False, "calm": True,
            "color": "mint", "model": False, "large": False, "symbols": False, "reward": "star"}
COLORS = {"mint": "turquoise", "blue": "royal blue", "pink": "bubblegum pink"}
SUPPORT = {"alone", "hint", "together"}
_lock = RLock()


def key(choice):
    if isinstance(choice, str):
        return "demo-" + library.slug(choice)
    return "saved-" + hashlib.sha256(choice.name.encode()).hexdigest()[:24]


def settings(data):
    result = {k: bool(data.get(k, v)) for k, v in DEFAULTS.items()}
    result["volume"] = data.get("volume") if data.get("volume") in (25, 50, 75, 100) else 75
    result["speed"] = data.get("speed") if data.get("speed") in (70, 90, 100, 110) else 90
    result["voice"] = data.get("voice") if data.get("voice") in ("off", "button", "auto") else "button"
    result["color"] = data.get("color") if data.get("color") in COLORS else "mint"
    result["reward"] = data.get("reward") if data.get("reward") in ("star", "check", "plain") else "star"
    return result


def read(db=None):
    with _lock:
        uid = workspace.family_id.get()
        if uid and db is None:
            with accounts.database() as conn:
                return read(conn)
        path = library.root() / ".family.json"
        try:
            if uid:
                raw = db.execute("SELECT profile FROM families WHERE id=?", (uid,)).fetchone()
                data = json.loads(raw[0])
            else:
                data = json.loads(path.read_text("utf8")) if path.exists() else {}
            if not isinstance(data, dict) or not isinstance(data.get("settings", {}), dict):
                raise ValueError()
            for name in ("stars", "plan"):
                if not isinstance(data.get(name, []), list) or not all(isinstance(k, str) for k in data.get(name, [])):
                    raise ValueError()
            if not all(isinstance(pos, int) and pos >= 0 for pos in data.get("resume", {}).values()):
                raise ValueError()
            for day, records in data.get("history", {}).items():
                date.fromisoformat(day)
                for item in records.values():
                    if not all(isinstance(item[k], int) and item[k] >= 0 for k in ("complete", "help", "back")):
                        raise ValueError()
        except (ValueError, AttributeError, TypeError, KeyError) as exc:
            failure("family data", exc)
            if uid:
                raise OSError("Повреждён профиль семьи") from exc
            path.rename(path.with_name(f".family-damaged-{uuid4().hex}.json"))
            data = {}
        return dict(settings=settings(data.get("settings", {})), plan=data.get("plan", []),
                    stars=data.get("stars", []), history=data.get("history", {}),
                    resume=data.get("resume", {}))


def change(action, uid="", value=None):
    owner = workspace.family_id.get()
    with _lock, (accounts.database(True) if owner else nullcontext()) as db:
        data = read(db)
        today = date.today().isoformat()
        if action == "settings":
            data["settings"] = settings(value)
        elif action == "plan":
            data["plan"] = list(dict.fromkeys(value))
        elif action in ("template_load", "template_save", "template_remove"):
            routines.change(db,owner,action,uid,data,value)
        elif action == "star":
            if uid in data["stars"]:
                data["stars"].remove(uid)
            else:
                data["stars"].append(uid)
        elif action in {"migrate", "remove"}:
            if owner:
                routines.remap(db,owner,uid,value)
            for group in ("plan", "stars"):
                data[group] = list(dict.fromkeys(value if k == uid else k for k in data[group]
                                                if k != uid or value))
            for values in [data["resume"], *data["history"].values()]:
                if uid in values:
                    item = values.pop(uid)
                    if value:
                        values[value] = item
        elif action == "resume":
            data["resume"][uid] = value
        elif action == "restart":
            data["resume"].pop(uid, None)
        elif action == "support":
            entry = data["history"].get(today, {}).get(uid, {})
            if not entry.get("complete") or value not in SUPPORT | {""}:
                raise ValueError("Сначала завершите квест сегодня.")
            if value:
                entry["support"] = value
            else:
                entry.pop("support", None)
        elif action in ("complete", "help", "back"):
            day = data["history"].setdefault(today, {})
            counts = day.setdefault(uid, {"complete": 0, "help": 0, "back": 0})
            counts[action] += 1
            if action == "complete":
                data["resume"].pop(uid, None)
        else:
            raise ValueError("Неверная команда.")
        cutoff = (date.today() - timedelta(days=27)).isoformat()
        data["history"] = {k: v for k, v in data["history"].items() if k >= cutoff}
        raw = json.dumps(data, ensure_ascii=False)
        if owner:
            db.execute("UPDATE families SET profile=? WHERE id=?", (raw, owner))
        else:
            atomic_write(library.root() / ".family.json", raw.encode())
        return data


def summary(data):
    today = date.today()
    days = []
    by_quest = {}
    for n in range(6, -1, -1):
        day = today - timedelta(days=n)
        records = data["history"].get(day.isoformat(), {})
        days.append(dict(day=day.strftime("%d.%m"), label=("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")[day.weekday()],
                         total=sum(item["complete"] for item in records.values())))
        for uid, counts in records.items():
            row = by_quest.setdefault(uid, {"complete": 0, "help": 0, "back": 0})
            for field in row:
                row[field] += counts[field]
    done = [k for k, v in data["history"].get(today.isoformat(), {}).items() if v["complete"]]
    notes = {k: v["support"] for k, v in data["history"].get(today.isoformat(), {}).items()
             if v.get("support") in SUPPORT}
    return dict(days=days, records=by_quest, done=done, notes=notes)
