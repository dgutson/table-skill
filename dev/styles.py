#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rich"]
# ///
"""Render one compact table in each candidate rich box style."""

import sys

from rich import box
from rich.console import Console
from rich.table import Table

WIDTH = 66

HEADERS = ["Check", "Status", "Detail"]
ROWS = [
    ["fit to width", "pass", "columns sized against the budget"],
    ["wrap long cells", "pass", "folds on word boundaries, never mid-token"],
    ["numeric align", "pass", "right-aligns columns that are all numbers"],
]

STYLES = [
    ("HEAVY_HEAD (rich default)", box.HEAVY_HEAD),
    ("ROUNDED", box.ROUNDED),
    ("SIMPLE_HEAD (minimal ink)", box.SIMPLE_HEAD),
    ("ASCII (max compatibility)", box.ASCII),
]

console = Console(width=WIDTH, no_color=True, highlight=False,
                  force_terminal=False, file=sys.stdout)

for name, style in STYLES:
    print(f"\n--- {name}")
    table = Table(box=style)
    for h in HEADERS:
        table.add_column(h)
    for r in ROWS:
        table.add_row(*r)
    console.print(table)
