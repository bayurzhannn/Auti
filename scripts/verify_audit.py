"""Fail CI if a MUST identifier or a Definition of Done row is missing in the audit."""

from collections import Counter
from pathlib import Path
import re

docs = Path(__file__).resolve().parents[1] / "docs"
spec = (docs / "TECH_REQUIREMENTS.md").read_text("utf8")
audit = (docs / "MUST_AUDIT.md").read_text("utf8")
must = re.findall(r"^\| ([A-Z]+\d+) MUST \|", spec, re.M)
rows = re.findall(r"^\| ([A-Z]+\d+) \| (Готово[^|]*|Частично) \|", audit, re.M)
actual = Counter(key for key, status in rows)
if not must or actual != Counter(must):
    raise SystemExit(f"Audit differs from MUST table: {Counter(must) - actual}, {actual - Counter(must)}")
criteria = spec.split("## 14.", 1)[1].split("## 15.", 1)[0]
labels = re.findall(r"^\| ([^|]+?) \|", criteria, re.M)[1:]
if len(labels) != 7 or any(f"| {label} |" not in audit for label in labels):
    raise SystemExit("Review the Definition of Done mapping")
print(
    f"{len(rows)} MUST items, {sum(status == 'Частично' for key, status in rows)} partial, {len(labels)} criteria"
)
