#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rich", "tabulate", "prettytable"]
# ///
"""Render the same awkward table with each candidate library at a fixed width."""

import sys

WIDTH = 74

HEADERS = ["Library", "Auto-fit", "Wraps cells", "Notes"]
ROWS = [
    ["rich.table", "yes", "yes",
     "Computes column widths against a Console(width=N) budget and folds long "
     "cells itself; no measuring needed by the caller."],
    ["tabulate", "no", "with maxcolwidths",
     "Caller must compute per-column widths; tablefmt picks the box style."],
    ["prettytable", "partial", "via max_table_width",
     "Honours a total width but distributes it bluntly across columns."],
    ["textual DataTable", "n/a", "n/a",
     "Interactive TUI widget - needs a running app and a live terminal, so its "
     "output cannot be captured into a chat reply."],
]


def banner(name: str) -> None:
    print(f"\n===== {name} " + "=" * max(0, WIDTH - 8 - len(name)))


def do_rich() -> None:
    from rich.console import Console
    from rich.table import Table

    banner("rich.table")
    console = Console(width=WIDTH, no_color=True, highlight=False,
                      force_terminal=False, file=sys.stdout)
    table = Table(title="Terminal table renderers")
    for h in HEADERS:
        table.add_column(h)
    for r in ROWS:
        table.add_row(*r)
    console.print(table)


def do_tabulate() -> None:
    from tabulate import tabulate

    banner("tabulate (rounded_grid, hand-tuned maxcolwidths)")
    print(tabulate(ROWS, headers=HEADERS, tablefmt="rounded_grid",
                   maxcolwidths=[13, 8, 11, 26]))

    banner("tabulate (simple, no width control - what overflow looks like)")
    print(tabulate(ROWS, headers=HEADERS, tablefmt="simple"))


def do_prettytable() -> None:
    from prettytable import PrettyTable

    banner("prettytable (max_table_width)")
    pt = PrettyTable()
    pt.field_names = HEADERS
    for r in ROWS:
        pt.add_row(r)
    pt.max_table_width = WIDTH
    pt.align = "l"
    print(pt)


def do_markdown() -> None:
    banner("plain markdown (today's baseline)")
    print("| " + " | ".join(HEADERS) + " |")
    print("|" + "|".join(["---"] * len(HEADERS)) + "|")
    for r in ROWS:
        print("| " + " | ".join(r) + " |")


if __name__ == "__main__":
    do_rich()
    do_tabulate()
    do_prettytable()
    do_markdown()
