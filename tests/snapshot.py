"""Render a fixture across a matrix and return one normalised text block.

Used by both the golden test and its regeneration, so what is checked and what
is written can never drift apart. No oracle is involved: the point of a
characterisation test is that it encodes no opinion about what the output
*should* be, only what it *was* -- which is exactly the kind of change the unit
tests missed twice (a link that moved streams, and a layout that quietly
stopped transposing).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts"))

# Widths, not the detected terminal: a snapshot has to be reproducible on any
# machine, and detect_width() walks the process tree.
WIDTHS = (135, 100, 70)
FLAGSETS: tuple[tuple[str, ...], ...] = (
    (),
    ("--style", "simple_head"),
    ("--no-row-lines",),
)
# The absolute path is machine-specific; the presence and shape of the line is
# what matters, so keep a marker rather than dropping it.
LINK_RE = re.compile(r"file://\S+")


def render(fixture: str, width: int, flags, env) -> tuple[str, str, int]:
    r = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "table.py"), fixture,
         "--width", str(width), *flags],
        capture_output=True, text=True, env=env)
    return r.stdout, r.stderr, r.returncode


def snapshot(fixture: str, env) -> str:
    from importlib.metadata import version
    out = [f"# rich {version('rich')} -- regenerate with REGEN_GOLDEN=1",
           "# A diff here is a rendering change. Read it before accepting it."]
    for width in WIDTHS:
        for flags in FLAGSETS:
            label = " ".join(flags) or "default"
            stdout, stderr, rc = render(fixture, width, flags, env)
            out.append(f"\n=== width={width} flags={label} exit={rc} ===")
            out.append("--- stdout")
            out.append(LINK_RE.sub("file://<PATH>", stdout).rstrip("\n"))
            out.append("--- stderr")
            out.append(LINK_RE.sub("file://<PATH>", stderr).rstrip("\n"))
    return "\n".join(out) + "\n"
