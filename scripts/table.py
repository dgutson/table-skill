#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rich"]
# ///
"""Render tabular data as a width-fitted plain-text table.

Reads JSON, a markdown table, TSV or CSV from a file or stdin; writes a table
sized to the real terminal width so it can be pasted into a reply verbatim.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import io
import json
import os
import re
import struct
import sys
import termios

from rich import box
from rich.console import Console
from rich.table import Table

BOX_STYLES = {
    "heavy_head": box.HEAVY_HEAD,
    "rounded": box.ROUNDED,
    "simple_head": box.SIMPLE_HEAD,
    "ascii": box.ASCII,
    "markdown": box.MARKDOWN,
}

FALLBACK_WIDTH = 80
# Held back from the detected terminal width because a reply is indented and
# padded relative to the terminal it is printed in. Measured with --ruler on a
# 141-column terminal, where a 135-column line was still safe. Recalibrate with
# --ruler on a different setup rather than assuming. Do not raise
# this on a hunch: a too-large margin cramps every table for no reason, and a
# too-small one refolds every row and undoes the point of laying it out here.
DEFAULT_MARGIN = 6
MIN_WIDTH = 40

# A cell is numeric-looking if it is only digits, separators and currency/sign
# decoration -- those columns read better right-aligned.
NUMERIC_RE = re.compile(r"^[-+(]?[$€£]?\s*\d[\d,_ ]*(\.\d+)?\s*[%)]?$")


# ---------------------------------------------------------------- width


def _winsize(dev: str) -> int | None:
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NOCTTY)
    except OSError:
        return None
    try:
        _, cols, _, _ = struct.unpack(
            "HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        )
    except OSError:
        return None
    finally:
        os.close(fd)
    return cols or None


def _ppid(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/status") as fh:
            for line in fh:
                if line.startswith("PPid:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


def detect_width() -> tuple[int, str]:
    """Find the real terminal width.

    The agent's shell has no controlling tty, so `tput cols` there reports a
    fallback rather than the user's window. The terminal is still reachable: an
    ancestor process (the CLI itself) holds it open, so walk up the process tree
    and ioctl the first pty found on any of its stdio descriptors.
    """
    if os.isatty(1):
        cols = _winsize("/dev/tty") or os.get_terminal_size().columns
        return cols, "own tty"

    pid: int | None = os.getpid()
    for _ in range(12):
        pid = _ppid(pid)
        if not pid or pid <= 1:
            break
        for fd in (0, 1, 2):
            try:
                dev = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if not re.fullmatch(r"/dev/(pts/\d+|tty\d+)", dev):
                continue
            cols = _winsize(dev)
            if cols:
                return cols, f"pty of pid {pid} ({dev})"

    return FALLBACK_WIDTH, "fallback (no terminal found)"


def resolve_width(arg: int | None, margin: int) -> tuple[int, str]:
    if arg:
        return max(MIN_WIDTH, arg), "--width"
    env = os.environ.get("CLAUDE_TABLE_WIDTH")
    if env and env.strip().isdigit():
        return max(MIN_WIDTH, int(env)), "$CLAUDE_TABLE_WIDTH"
    detected, how = detect_width()
    return max(MIN_WIDTH, detected - margin), f"{how}, minus {margin} margin"


# ---------------------------------------------------------------- parsing


def _from_records(records: list[dict]) -> tuple[list[str], list[list[str]]]:
    headers: list[str] = []
    for rec in records:
        for key in rec:
            if key not in headers:
                headers.append(key)
    rows = [[_str(rec.get(h, "")) for h in headers] for rec in records]
    return headers, rows


def _str(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ", ".join(_str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def parse_markdown(text: str) -> tuple[list[str], list[list[str]]] | None:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    lines = [ln for ln in lines if ln.startswith("|") or "|" in ln]
    if len(lines) < 2:
        return None

    def cells(line: str) -> list[str]:
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        return [c.strip() for c in line.split("|")]

    sep = re.compile(r"^:?-{1,}:?$")
    if not all(sep.match(c.replace(" ", "")) for c in cells(lines[1]) if c):
        return None
    headers = cells(lines[0])
    rows = [cells(ln) for ln in lines[2:]]
    rows = [r + [""] * (len(headers) - len(r)) for r in rows]
    return headers, [r[: len(headers)] for r in rows]


def parse_delimited(text: str) -> tuple[list[str], list[list[str]]]:
    sample = text[:4096]
    delim = "\t" if "\t" in sample.splitlines()[0] else ","
    reader = list(csv.reader(io.StringIO(text), delimiter=delim))
    reader = [r for r in reader if any(c.strip() for c in r)]
    if not reader:
        raise ValueError("no rows found")
    headers = [c.strip() for c in reader[0]]
    rows = [[c.strip() for c in r] for r in reader[1:]]
    rows = [(r + [""] * len(headers))[: len(headers)] for r in rows]
    return headers, rows


def parse_input(text: str) -> tuple[list[str], list[list[str]], str | None]:
    """Return (headers, rows, title). Format is auto-detected."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("no input")

    if stripped[0] in "[{":
        data = json.loads(stripped)
        if isinstance(data, list):
            if data and isinstance(data[0], dict):
                return (*_from_records(data), None)
            if data and isinstance(data[0], list):
                return [_str(c) for c in data[0]], [
                    [_str(c) for c in r] for r in data[1:]
                ], None
            raise ValueError("JSON array must hold objects or arrays")
        cols = data.get("columns") or data.get("headers")
        rows = data.get("rows") or data.get("data")
        if cols is None and isinstance(rows, list) and rows and isinstance(rows[0], dict):
            return (*_from_records(rows), data.get("title"))
        if cols is None or rows is None:
            raise ValueError("JSON object needs 'columns' and 'rows'")
        headers = [_str(c) for c in cols]
        out = [
            [_str(r.get(h, "")) for h in headers] if isinstance(r, dict)
            else [_str(c) for c in r]
            for r in rows
        ]
        out = [(r + [""] * len(headers))[: len(headers)] for r in out]
        return headers, out, data.get("title")

    md = parse_markdown(stripped)
    if md:
        return (*md, None)
    return (*parse_delimited(stripped), None)


# ---------------------------------------------------------------- layout


def numeric_columns(headers: list[str], rows: list[list[str]]) -> set[int]:
    numeric = set()
    for i in range(len(headers)):
        values = [r[i].strip() for r in rows if i < len(r) and r[i].strip()]
        if values and all(NUMERIC_RE.match(v) for v in values):
            numeric.add(i)
    return numeric


def min_widths(headers: list[str], rows: list[list[str]], cap: int) -> list[int]:
    """Narrowest width per column that avoids breaking words mid-token."""
    widths = []
    for i, header in enumerate(headers):
        longest = len(max(header.split() or [""], key=len, default=""))
        for row in rows:
            if i < len(row):
                for word in row[i].split():
                    longest = max(longest, len(word))
        widths.append(max(3, min(longest, cap)))
    return widths


def fits(headers, rows, width, box_style, cap) -> bool:
    mins = min_widths(headers, rows, cap)
    n = len(headers)
    # Each column carries one space of padding either side; a boxed style adds a
    # vertical rule per column plus a trailing one.
    borders = (n + 1) if box_style is not box.SIMPLE_HEAD else 1
    return sum(mins) + 2 * n + borders <= width


def render_table(headers, rows, width, box_style, title, aligns,
                 row_lines=True) -> str:
    console = Console(width=width, no_color=True, highlight=False,
                      force_terminal=False, file=io.StringIO())
    table = Table(box=box_style, title=title, title_justify="left",
                  show_lines=row_lines)
    for i, header in enumerate(headers):
        table.add_column(header, justify=aligns.get(i, "left"), overflow="fold")
    for row in rows:
        table.add_row(*row)
    console.print(table)
    return console.file.getvalue()


def render_records(headers, rows, width, title) -> str:
    """One block per row -- the honest layout when no table can fit."""
    from textwrap import wrap

    label = max(len(h) for h in headers)
    body_width = max(20, width - label - 3)
    out: list[str] = []
    if title:
        out.append(title)
        out.append("")
    for n, row in enumerate(rows, 1):
        head = f"── {n} " + "─" * max(0, width - 5 - len(str(n)))
        out.append(head)
        for i, header in enumerate(headers):
            value = row[i] if i < len(row) else ""
            lines = wrap(value, body_width) or [""]
            out.append(f"{header.rjust(label)} : {lines[0]}")
            for cont in lines[1:]:
                out.append(f"{' ' * label}   {cont}")
        out.append("")
    return "\n".join(out)


def transpose(headers, rows) -> tuple[list[str], list[list[str]]]:
    """Turn columns into rows -- fits a wide, few-row table into a narrow space."""
    new_headers = ["Field"] + [f"{i}" for i in range(1, len(rows) + 1)]
    new_rows = [
        [headers[i]] + [(r[i] if i < len(r) else "") for r in rows]
        for i in range(len(headers))
    ]
    return new_headers, new_rows


# ---------------------------------------------------------------- main


def main() -> int:
    p = argparse.ArgumentParser(
        description="Render tabular data as a width-fitted plain-text table.")
    p.add_argument("input", nargs="?", default="-",
                   help="file holding JSON / markdown / TSV / CSV, or - for stdin")
    p.add_argument("--width", type=int,
                   help="total columns to fit (default: detect the terminal)")
    p.add_argument("--margin", type=int, default=DEFAULT_MARGIN,
                   help=f"columns held back from the detected width "
                        f"(default: {DEFAULT_MARGIN}); the reply area is "
                        f"narrower than the terminal, so some must be. Run "
                        f"--ruler to measure the right value.")
    p.add_argument("--style", choices=sorted(BOX_STYLES), default="heavy_head")
    p.add_argument("--no-row-lines", dest="row_lines", action="store_false",
                   help="drop the rule between rows (denser, but rows with "
                        "wrapped cells become hard to tell apart)")
    p.add_argument("--title")
    p.add_argument("--layout", choices=["auto", "table", "records", "transpose"],
                   default="auto")
    p.add_argument("--align", default="",
                   help="comma-separated col=left|right|center; col is a name "
                        "or 0-based index")
    p.add_argument("--max-word", type=int, default=14,
                   help="longest word a column is required to hold unbroken "
                        "when deciding whether a table fits (default: 14)")
    p.add_argument("--html", action="store_true",
                   help="also write a self-contained HTML copy and print a "
                        "file:// link after the table; offer the link for "
                        "tables a terminal cannot do justice to")
    p.add_argument("--ruler", action="store_true",
                   help="print exact-width rulers to paste into a reply; the "
                        "widest one that does not fold is the usable width")
    p.add_argument("--report-width", action="store_true",
                   help="print the resolved width and how it was found, then exit")
    args = p.parse_args()

    if args.ruler:
        detected, how = detect_width()
        print(f"# terminal reports {detected} columns ({how}).")
        print("# Paste the block below into a reply. The widest line whose "
              "closing | stays on its own")
        print(f"# row is the usable width; margin = {detected} - that number.")
        print("```")
        for w in sorted({detected - m for m in (4, 6, 8, 10, 12, 16, 20)
                         if detected - m >= MIN_WIDTH}):
            label = f" {w} "
            dashes = w - 2 - len(label)
            left = dashes // 2
            print("|" + "-" * left + label + "-" * (dashes - left) + "|")
        print("```")
        return 0

    width, how = resolve_width(args.width, args.margin)

    if args.report_width:
        print(f"width={width} source={how}")
        return 0

    text = sys.stdin.read() if args.input == "-" else open(args.input).read()
    try:
        headers, rows, title = parse_input(text)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"table.py: could not parse input: {exc}", file=sys.stderr)
        return 2

    title = args.title or title
    if not rows or len(headers) < 2:
        print("table.py: input does not look tabular (parsed "
              f"{len(headers)} column(s), {len(rows)} row(s)); expected JSON, a "
              "markdown table, TSV or CSV", file=sys.stderr)
        return 2

    aligns: dict[int, str] = {i: "right" for i in numeric_columns(headers, rows)}
    for item in filter(None, (s.strip() for s in args.align.split(","))):
        key, _, value = item.partition("=")
        key = key.strip()
        idx = int(key) if key.isdigit() else (
            headers.index(key) if key in headers else None)
        if idx is None:
            print(f"table.py: unknown column {key!r} in --align", file=sys.stderr)
            return 2
        aligns[idx] = value.strip() or "left"

    box_style = BOX_STYLES[args.style]
    layout = args.layout
    if layout == "auto":
        if fits(headers, rows, width, box_style, args.max_word):
            layout = "table"
        else:
            # A wide table with few rows still reads as a table once turned on
            # its side; past that, one block per row is the only honest layout.
            t_headers, t_rows = transpose(headers, rows)
            if len(rows) <= 4 and fits(t_headers, t_rows, width, box_style,
                                       args.max_word):
                layout = "transpose"
                alt = "records"
            else:
                layout = "records"
                alt = "transpose"
            print(f"table.py: {len(headers)} columns will not fit {width} "
                  f"columns without breaking words; using {layout} layout "
                  f"(--layout {alt} is the other option)", file=sys.stderr)

    def emit(text: str) -> int:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
        if args.html:
            from table_html import build_html, default_path
            path = default_path(headers, rows, title)
            with open(path, "w") as fh:
                fh.write(build_html(headers, rows, title))
            print(f"\nhtml: file://{os.path.abspath(path)}")
        return 0

    if layout == "records":
        return emit(render_records(headers, rows, width, title))
    if layout == "transpose":
        headers, rows = transpose(headers, rows)
        aligns = {i: "right" for i in numeric_columns(headers, rows)}

    return emit(render_table(headers, rows, width, box_style, title,
                             aligns, args.row_lines))


if __name__ == "__main__":
    sys.exit(main())
