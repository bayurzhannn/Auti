"""Evaluate fixed non-family tasks. The default path cannot call a paid service."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["EVENTS_ENABLED"] = os.environ["DIAGNOSTICS_ENABLED"] = "false"
import demo
import generator
import image_gen
import matcher
import quality
from providers import Adapter
import validation

CASES = json.loads((ROOT / "eval/cases.json").read_text("utf8"))


REFERENCE = json.loads((ROOT / "eval/reference.json").read_text("utf8"))


def commands(task):
    title = demo.find(task)
    return [s["text"] for s in demo.steps(title)] if title else REFERENCE[task]


def risk_test():
    with patch.object(generator, "request", side_effect=AssertionError("unsafe request")):
        return sum(generator.split_task(q) == generator.safety_step() for q in CASES["risk"])


def inspect_quest(task, live=False):
    title = demo.find(task)
    validation.validate_task(task)
    if live:
        steps = generator.split_task(task)
    elif title:
        steps = demo.steps(title)
    else:
        example = commands(task)
        if not 5 <= len(example) <= 8:
            raise ValueError("length")
        for step in example:
            validation.validate_step(step)
        return {"status": "reference_text", "step_count": len(example), "frames": []}
    if not 5 <= len(steps) <= 8 or (live and not steps[-1]["final"]):
        raise ValueError("plan")
    frames = []
    seed = image_gen.new_seed()
    for i, step in enumerate(steps):
        validation.validate_step(step["text"])
        validation.scene(step["image_prompt"])
        if live:
            original = Adapter.call
            calls = []

            def measured(adapter, *args, _invoke=original, _events=calls, **kwargs):
                if adapter.stage == "image":
                    _events.append(adapter.cost)
                return _invoke(adapter, *args, **kwargs)

            with patch.object(Adapter, "call", measured):
                pic = image_gen.generate_step_image(step, seed, refresh=True)
            trace = pic.trace or {}
            frames.append(
                dict(
                    source=pic.source,
                    approved=bool(trace.get("checks")),
                    ms=trace.get("ms"),
                    cost=sum(calls),
                    retries=max(0, len(calls) - 1),
                    seed=pic.seed,
                )
            )
        else:
            entry = matcher.load_index()[demo.QUESTS[title][i]]
            image = image_gen.checked((matcher.BASE / entry["file"]).read_bytes())
            # Do not accept a missing signed-off sample via a network fallback.
            with patch.object(quality, "review", side_effect=ValueError):
                decision = quality.evaluate(image, step["text"])
            frames.append(dict(source="catalog", approved=decision["review"] == "catalog"))
    return {"status": "valid", "step_count": len(steps), "frames": frames}


def evaluate(live=False):
    report = {
        "mode": "providers" if live else "offline",
        "risk_passed": risk_test(),
        "risk_count": len(CASES["risk"]),
        "cases": {},
    }
    with tempfile.TemporaryDirectory() as tmp, patch.object(image_gen, "CACHE_DIR", Path(tmp)):
        for index, query in enumerate(CASES["home"], 1):
            try:
                row = inspect_quest(query, live)
            except (ValueError, RuntimeError, OSError) as exc:
                row = {"status": "failed", "reason": type(exc).__name__, "frames": []}
            report["cases"][index] = row
    trials = list(report["cases"].values())
    report["validated_steps"] = sum(row.get("step_count", 0) for row in trials)
    report["plans"] = dict(Counter(row["status"] for row in trials))
    frames = [im for row in trials for im in row["frames"]]
    report.update(
        frames=len(frames),
        passed=sum(im["approved"] for im in frames),
        pass_rate=round(sum(im["approved"] for im in frames) / len(frames), 4) if frames else None,
        retries=sum(im.get("retries", 0) for im in frames),
        image_cost=round(sum(im.get("cost", 0) for im in frames), 6),
        sources=dict(Counter(im["source"] for im in frames)),
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use configured providers and incur charges")
    args = parser.parse_args()
    result = evaluate(args.live)
    dest = ROOT / "reports" / "eval.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(result, indent=2), "utf8")
    print({k: v for k, v in result.items() if k != "cases"})
    if (
        result["risk_passed"] != result["risk_count"]
        or result["plans"].get("failed")
        or result["passed"] != result["frames"]
    ):
        raise SystemExit(1)
