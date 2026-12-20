"""A minimal organizer report without per-family activity or access to media."""
from datetime import date, datetime, timedelta
import json

import accounts
import events
import billing


def report(invitation):
    since = (date.today() - timedelta(days=6)).isoformat()
    with accounts.database() as db:
        total = active = completed = 0
        for row in db.execute("""SELECT profile FROM families
            WHERE id NOT IN (SELECT family FROM organizers)"""):
            total += 1
            history = json.loads(row["profile"]).get("history", {})
            count = sum(step["complete"] for day, records in history.items()
                        if day >= since for step in records.values())
            active += int(count > 0)
            completed += count
        notes = [dict(day=datetime.fromtimestamp(row["sent"]).strftime("%d.%m.%Y"),
                      topic=row["topic"], comment=row["comment"])
                 for row in db.execute("SELECT sent,topic,comment FROM feedback ORDER BY id DESC LIMIT 50")]
    return dict(budget=billing.daily(),services=events.performance(),total=total, active=active, completed=completed, notes=notes, invitation=invitation)
