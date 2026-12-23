"""Reusable day plans. Only adult accounts can write named slots."""

import json

import subscriptions

# Fixed labels keep child names and other free text out of the extra profiles.
SLOTS = {
    "weekday": "Будний день",
    "weekend": "Выходной",
    "morning": "Утро",
    "evening": "Вечер",
    "school": "Перед школой",
    "after": "После школы",
    "trip": "Поездка",
    "visit": "В гостях",
}


def templates(db, owner):
    return {
        row["slot"]: json.loads(row["items"])
        for row in db.execute("SELECT slot,items FROM day_templates WHERE family=?", (owner,))
    }


def remap(db, owner, old, new):
    for slot, items in templates(db, owner).items():
        if old not in items:
            continue
        ids = list(dict.fromkeys(new if key == old else key for key in items if key != old or new))
        if not ids:
            db.execute("DELETE FROM day_templates WHERE family=? AND slot=?", (owner, slot))
        else:
            db.execute(
                "UPDATE day_templates SET items=? WHERE family=? AND slot=?", (json.dumps(ids), owner, slot)
            )


def change(db, owner, action, slot, data, choices):
    if not owner or not isinstance(slot, str) or slot not in SLOTS:
        raise ValueError("Выберите название распорядка.")
    current = templates(db, owner)
    if action == "template_save":
        if slot not in current and len(current) >= subscriptions.limit(db, owner):
            raise ValueError("Свободных мест нет. Замените один из сохранённых распорядков.")
        plan = [key for key in data["plan"] if key in choices]
        if not plan:
            raise ValueError("Сначала добавьте дела в план.")
        db.execute("INSERT OR REPLACE INTO day_templates VALUES(?,?,?)", (owner, slot, json.dumps(plan)))
    elif action == "template_remove":
        db.execute("DELETE FROM day_templates WHERE family=? AND slot=?", (owner, slot))
    elif action == "template_load":
        plan = [k for k in current.get(slot, []) if k in choices]
        if not plan:
            raise ValueError("В этом распорядке больше нет доступных дел.")
        data["plan"] = plan
    else:
        raise ValueError("Проверьте действие.")
