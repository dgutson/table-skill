#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rich"]
# ///
"""Compare this working tree's renderer against an older git ref.

This is the instrument that found the two 2026-09-02 regressions after the unit
tests missed them, kept here so the next change has it to hand. The goldens in
tests/ pin behaviour going forward; this answers the different question "what
did I change relative to a release I trust", including for inputs nobody
thought to add a fixture for.

    uv run dev/differential.py a3097fe            # vs a specific ref
    uv run dev/differential.py HEAD~1 --random 60 # plus generated shapes

Findings are classified, because most differences are intended:

  LAYOUT   the table/transpose/records choice changed -- almost always a bug,
           since it decides whether the reader gets a readable shape at all
  RULES    same layout, fewer row separators -- reads as "the borders vanished"
  CHANNEL  a file:// link moved between stdout and stderr, or appeared/vanished
  EXIT     the exit code changed
  CONTENT  cells differ but the structure holds -- usually an intended change,
           listed last and only counted

Nothing in scripts/ may import this file.
"""

from __future__ import annotations

import argparse
import glob
import concurrent.futures
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIDTHS = (135, 100, 70)
FLAGSETS = ((), ("--no-row-lines",), ("--html",))


def checkout_ref(ref: str, into: str) -> str:
    """Materialise that ref's scripts/ so it can be run side by side."""
    out = os.path.join(into, "old")
    os.makedirs(out, exist_ok=True)
    for name in ("table.py", "table_html.py"):
        blob = subprocess.run(["git", "-C", ROOT, "show", f"{ref}:scripts/{name}"],
                              capture_output=True, text=True)
        if blob.returncode:
            sys.exit(f"differential: cannot read scripts/{name} at {ref}")
        with open(os.path.join(out, name), "w") as fh:
            fh.write(blob.stdout)
    return out


def generate(into: str, count: int, seed: int = 7) -> list[str]:
    """Shapes nobody wrote a fixture for -- where both regressions were hiding."""
    random.seed(seed)
    words = ["parser", "network", "tokenizer", "flaky", "timeout", "green", "—",
             "[FAILED]", "[ok]", "[x]", "❌", "✅", "⚠️", "R-001",
             "https://example.com/a/b", "[docs](https://example.com/x)",
             "a fairly long description of the thing that happened here"]
    made = []
    for n in range(count):
        ncols, nrows = random.randint(2, 8), random.randint(1, 14)
        data = {"columns": [f"Column {i}" for i in range(ncols)],
                "rows": [[" ".join(random.choices(words, k=random.randint(1, 4)))
                          for _ in range(ncols)] for _ in range(nrows)]}
        path = os.path.join(into, f"gen{n:03d}.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        made.append(path)
    return made


def run(script: str, fixture: str, width: int, flags, env) -> tuple[str, str, int]:
    r = subprocess.run([sys.executable, script, fixture, "--width", str(width), *flags],
                       capture_output=True, text=True, env=env)
    return r.stdout, r.stderr, r.returncode


def layout_of(out: str) -> str:
    if "── 1 " in out:
        return "records"
    if "┃ Field" in out or "  Field " in out:
        return "transpose"
    return "table"


def rule_count(out: str) -> int:
    return out.count("├") + out.count("┼")


def link_channel(stdout: str, stderr: str) -> str:
    return f"stdout={'file://' in stdout} stderr={'file://' in stderr}"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ref", help="git ref to compare against, e.g. a3097fe")
    p.add_argument("--random", type=int, default=40,
                   help="generated shapes in addition to tests/fixtures (default 40)")
    p.add_argument("--show", type=int, default=3, help="diffs to print per class")
    p.add_argument("--jobs", type=int, default=min(16, (os.cpu_count() or 4) * 2),
                   help="parallel renders; each pair is two python starts")
    args = p.parse_args()

    tmp = tempfile.mkdtemp(prefix="differential-")
    old = checkout_ref(args.ref, tmp)
    env = dict(os.environ)
    env["CLAUDE_TABLE_DIR"] = os.path.join(tmp, "tables")

    fixtures = sorted(glob.glob(os.path.join(ROOT, "tests", "fixtures", "*.json")))
    fixtures += sorted(glob.glob(os.path.join(ROOT, "tests", "fixtures", "*.md")))
    fixtures += generate(tmp, args.random)

    findings: dict[str, list] = {k: [] for k in
                                 ("LAYOUT", "RULES", "CHANNEL", "EXIT", "CONTENT")}
    combos = list(itertools.product(fixtures, WIDTHS, FLAGSETS))
    pairs = len(combos)

    def compare(combo):
        fixture, width, flags = combo
        label = f"{os.path.basename(fixture)} w={width} {' '.join(flags) or 'default'}"
        return (label,
                run(os.path.join(old, "table.py"), fixture, width, flags, env),
                run(os.path.join(ROOT, "scripts", "table.py"), fixture, width, flags, env))

    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(compare, combos))

    for label, (o_out, o_err, o_rc), (n_out, n_err, n_rc) in results:
        if o_rc != n_rc:
            findings["EXIT"].append((label, o_rc, n_rc))
        lo, ln = layout_of(o_out), layout_of(n_out)
        if lo != ln:
            findings["LAYOUT"].append((label, lo, ln))
        elif rule_count(n_out) < rule_count(o_out):
            findings["RULES"].append((label, rule_count(o_out), rule_count(n_out)))
        co, cn = link_channel(o_out, o_err), link_channel(n_out, n_err)
        if co != cn:
            findings["CHANNEL"].append((label, co, cn))
        if o_out != n_out and lo == ln:
            findings["CONTENT"].append((label, None, None))

    print(f"{pairs} render pairs, this tree vs {args.ref}\n")
    serious = 0
    for kind in ("LAYOUT", "RULES", "CHANNEL", "EXIT", "CONTENT"):
        hits = findings[kind]
        print(f"{kind:8} {len(hits)}")
        if kind != "CONTENT":
            serious += len(hits)
            for label, a, b in hits[:args.show]:
                print(f"         {label}: {a} -> {b}")
    print("\nno structural differences" if not serious else
          "\nread every LAYOUT/RULES/CHANNEL/EXIT line above before shipping")
    return 0


if __name__ == "__main__":
    sys.exit(main())
