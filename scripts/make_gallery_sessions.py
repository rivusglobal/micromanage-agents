"""Writes examples/gallery/: three made-up Claude Code sessions, each wasting time in a different way.

Nothing here comes from a real session. Same layout as Claude Code's (``<id>.jsonl`` plus ``<id>/subagents/``),
deterministic (fixed seed). ``build(root)`` returns the list of ``(file, slug)`` it wrote.
"""

import json
import random
import shutil
import sys
from pathlib import Path

from make_showcase import Log

rng = random.Random(11)
MIN = 60.0


def burst(log: Log, t: float, end: float, n: int, files: list[str], greps: list[str], edits: int = 0, test: str = "") -> None:
    """``n`` short tool calls spread over [t, end]; the first ``edits`` are edits, and ``test`` runs once in the middle."""
    step = (end - t) / n
    for i in range(n):
        if i < edits:
            tool = ("Edit", {"file_path": rng.choice(files), "old_string": "a", "new_string": "b"})
        elif test and i == n // 2:
            tool = ("Bash", {"command": test, "description": "Run the tests"})
        elif i % 3 == 1:
            tool = ("Grep", {"pattern": rng.choice(greps)})
        else:
            tool = ("Read", {"file_path": rng.choice(files)})
        dur = step * 0.5 if tool[0] == "Bash" else rng.uniform(1, 2.5)
        log.calls(t, t + dur, [tool])
        t += step


def subagent(root: Path, sid: str, key: str, kind: str, desc: str, start: float, end: float, files: list[str], greps: list[str]) -> None:
    log = Log(key)
    log.human(start, desc)
    burst(log, start + 3, end - 12, 10, files, greps, edits=3)
    log.say(end - 4, "Done.")
    folder = root / sid / "subagents"
    log.write(folder / f"agent-{key}.jsonl")
    (folder / f"agent-{key}.meta.json").write_text(json.dumps({"agentType": kind, "description": desc}), encoding="utf-8")


def sleep_loop(root: Path) -> None:
    """One agent, three rounds of: push, then ``sleep 90; gh run view`` until CI answers."""
    files = ["web/checkout/cart.ts", "web/checkout/pay.ts", "web/checkout/pay.test.ts", "web/api/orders.ts", "web/ui/Summary.tsx"]
    greps = ["flaky", "waitFor", "setTimeout", "retries", "data-testid"]
    lead = Log("L")
    lead.human(0, "The checkout test fails about one run in four on CI. Fix it and get the pipeline green.")
    burst(lead, 6, 520, 14, files, greps)
    t = 540.0
    for rnd in range(3):
        burst(lead, t, t + 200, 6, files, greps, edits=3, test="npx vitest run web/checkout")
        t += 220
        lead.calls(t, t + 3, [("Bash", {"command": "git push", "description": "Push the fix"})])
        t += 12
        for _ in range(9 + rnd * 3):
            lead.calls(t, t + 93, [("Bash", {"command": "sleep 90; gh run view --json status", "description": "Wait for CI"})])
            t += 98
        lead.say(t + 4, "CI failed again on a different test." if rnd < 2 else "Green on three runs in a row.")
        t += 20
    lead.write(root / "c41d7b02.jsonl")


def waits_on_you(root: Path) -> None:
    """Short bursts of work, each ending in a question the human answers 9 to 28 minutes later."""
    files = ["server/auth/session.go", "server/auth/token.go", "server/auth/middleware.go", "server/db/users.sql", "docs/auth.md"]
    greps = ["func Verify", "ErrExpired", "cookie", "HttpOnly", "refresh"]
    lead = Log("L")
    lead.human(0, "Move session cookies to rotating refresh tokens.")
    t = 5.0
    questions = [("Should the old cookies keep working for a week, or cut over now?", 9), ("Rotate on every request, or only near expiry?", 22),
                 ("OK to add a column to users? It needs a migration.", 14), ("Run the integration suite against staging?", 28),
                 ("Tests pass. Want me to update docs/auth.md too?", 11), ("Open the pull request now?", 17)]
    for q, wait in questions:
        burst(lead, t, t + 260, 8, files, greps, edits=2)
        t += 270
        lead.say(t, q)
        t += wait * MIN
        lead.human(t, rng.choice(["yes", "go ahead", "do it", "now is fine"]))
        t += 5
    lead.calls(t, t + 3, [("Bash", {"command": "gh pr create --fill", "description": "Open the pull request"})])
    lead.say(t + 8, "Opened.")
    lead.write(root / "e90a35f6.jsonl")


def one_at_a_time(root: Path) -> None:
    """Six subagents on six unrelated endpoints, each waited for before the next starts."""
    sid = "b27e18d4"
    files = ["api/users.py", "api/orders.py", "api/search.py", "api/export.py", "api/webhooks.py", "tests/test_api.py"]
    greps = ["def validate", "raise HTTPException", "pydantic", "limit", "offset"]
    lead = Log("L")
    lead.human(0, "Add input validation to every public endpoint. They don't depend on each other.")
    burst(lead, 5, 150, 6, files, greps)
    t = 160.0
    for i, area in enumerate(["users", "orders", "search", "export", "webhooks", "admin"]):
        desc = f"add input validation to the {area} endpoint"
        end = t + rng.uniform(9, 13) * MIN
        lead.calls(t, end, [("Task", {"description": desc, "subagent_type": "general-purpose"})])
        subagent(root, sid, f"s{i}", "general-purpose", desc, t + 3, end - 3, files, greps)
        t = end + 25
        burst(lead, t - 20, t + 40, 2, files, greps)
        t += 50
    lead.calls(t, t + 150, [("Bash", {"command": "pytest -q", "description": "Run the whole suite"})])
    lead.say(t + 160, "All six endpoints validate their input and the suite passes.")
    lead.write(root / f"{sid}.jsonl")


BUILDS = [(sleep_loop, "c41d7b02", "ci-watcher"), (waits_on_you, "e90a35f6", "asks-and-waits"),
          (one_at_a_time, "b27e18d4", "one-at-a-time")]


def build(root: Path) -> list[tuple[Path, str]]:
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    for fn, _, _ in BUILDS:
        fn(root)
    return [(root / f"{sid}.jsonl", slug) for _, sid, slug in BUILDS]


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "examples/gallery")
    print(*[p for p, _ in build(out)], sep="\n")
