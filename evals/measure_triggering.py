#!/usr/bin/env python3
"""Measure whether the installed `table` skill fires for realistic queries.

Written because skill-creator's run_eval.py could not measure this skill: it
registers a temporary clone named `<skill>-skill-<hash>` and counts a trigger
only when that name is invoked. With the real skill installed, the model invokes
`table` instead, so every genuine trigger was scored as a miss -- 0/60 including
ten queries that demonstrably do fire.

This runs the real skill as the user actually has it installed, and counts a
trigger when the model calls Skill(skill="table") or reads its SKILL.md.

Each run gets a fresh empty working directory so a query that asks for file
changes cannot touch a real repo, and --max-turns keeps runs short: the skill
decision happens in the first turn or two, and completing the whole task adds
cost without adding signal.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

SKILL_NAME = "table"
SKILL_PATH = os.path.expanduser("~/.claude/skills/table")


def fired(query: str, model: str, max_turns: int, timeout: int,
          fixture: str | None = None) -> bool | None:
    """True if the skill fired, False if not, None if the run failed."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    with tempfile.TemporaryDirectory(prefix="trigger-eval-") as cwd:
        if fixture:
            # A copy per run, so a query that asks for edits cannot affect the
            # next run or the fixture itself.
            shutil.copytree(fixture, cwd, dirs_exist_ok=True)
        cmd = ["claude", "-p", query, "--output-format", "stream-json",
               "--verbose", "--max-turns", str(max_turns), "--model", model]
        try:
            out = subprocess.run(cmd, cwd=cwd, env=env, timeout=timeout,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL).stdout
        except subprocess.TimeoutExpired:
            return None

    for line in out.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "tool_use":
                continue
            data = item.get("input") or {}
            if item.get("name") == "Skill" and \
                    data.get("skill", "") == SKILL_NAME:
                return True
            if item.get("name") == "Read" and \
                    SKILL_PATH in str(data.get("file_path", "")):
                return True
    return False


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--eval-set", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--runs-per-query", type=int, default=3)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--max-turns", type=int, default=3)
    p.add_argument("--timeout", type=int, default=240)
    p.add_argument("--model", default="claude-opus-5")
    p.add_argument("--fixture", help="directory copied into each run's cwd, so "
                                     "queries that reference project files have "
                                     "them to read")
    args = p.parse_args()

    queries = json.load(open(args.eval_set))
    jobs = [(i, q) for i, q in enumerate(queries)
            for _ in range(args.runs_per_query)]

    def work(job):
        i, q = job
        return i, fired(q["query"], args.model, args.max_turns, args.timeout,
                        args.fixture)

    outcomes: dict[int, list] = {i: [] for i in range(len(queries))}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for n, (i, result) in enumerate(pool.map(work, jobs), 1):
            outcomes[i].append(result)
            print(f"[{n}/{len(jobs)}] q{i + 1} fired={result}",
                  file=sys.stderr, flush=True)

    results = []
    for i, query in enumerate(queries):
        got = outcomes[i]
        ok = [r for r in got if r is not None]
        hits = sum(1 for r in ok if r)
        rate = hits / len(ok) if ok else None
        want = query["should_trigger"]
        results.append({
            "query": query["query"],
            "should_trigger": want,
            "triggers": hits,
            "runs": len(ok),
            "errors": len(got) - len(ok),
            "trigger_rate": rate,
            # A borderline description is worse than a clean miss: the behaviour
            # is unpredictable run to run, so score consistency, not majority.
            "pass": rate is not None and (rate == 1.0 if want else rate == 0.0),
            "split": rate is not None and 0.0 < rate < 1.0,
        })

    scored = [r for r in results if r["trigger_rate"] is not None]
    positives = [r for r in scored if r["should_trigger"]]
    negatives = [r for r in scored if not r["should_trigger"]]
    summary = {
        "model": args.model,
        "fixture": args.fixture,
        "runs_per_query": args.runs_per_query,
        "queries": len(results),
        "recall": (sum(r["trigger_rate"] for r in positives) / len(positives)
                   if positives else None),
        "false_fire_rate": (sum(r["trigger_rate"] for r in negatives)
                            / len(negatives) if negatives else None),
        "clean_pass": sum(1 for r in scored if r["pass"]),
        "split": sum(1 for r in scored if r["split"]),
        "errored_runs": sum(r["errors"] for r in results),
    }
    json.dump({"summary": summary, "results": results},
              open(args.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
