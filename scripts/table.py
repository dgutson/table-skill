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

# Past either of these a table reads badly in any terminal, so the HTML copy is
# written without being asked for. Both count the *parsed* shape -- the numbers
# the data actually has -- and not the orientation a terminal fallback settled
# on, which would invert the test for exactly the wide, shallow tables that need
# a browser most.
EXTERNAL_ROWS = 10
EXTERNAL_COLS = 5

# A cell is numeric-looking if it is only digits, separators and currency/sign
# decoration -- those columns read better right-aligned.
NUMERIC_RE = re.compile(r"^[-+(]?[$€£]?\s*\d[\d,_ ]*(\.\d+)?\s*[%)]?$")


# ---------------------------------------------------------------- links

# Cells may carry links. plain() below reduces `[label](url)` to `label` for the
# terminal; linkify() in table_html.py turns the same cell into an anchor. The
# grammar and the scheme check live here, in the base module, because both
# renderings need them and table_html.py already imports from this file --
# defining them there instead would close an import cycle.
LINK_SCHEMES = frozenset({"http", "https", "file", "mailto"})

LINK_RE = re.compile(
    r"""
    (?P<md>                                  # [label](target "optional title")
        \[ (?P<label> [^\[\]]* ) \]         # nested brackets stay literal text
        \( \s*
           (?: < (?P<angle> [^<>]* ) >
             # A target may legitimately end in ')' -- .../wiki/Foo_(bar) -- so
             # parens are balanced here rather than excluded. Spaces and quotes
             # are excluded, which is what makes an attribute break-out
             # unrepresentable rather than merely escaped later on.
             | (?P<bare> [^\s<>()]+ (?: \( [^\s<>()]* \) [^\s<>()]* )* ) )
           (?: \s+ (?P<title> "[^"]*" | '[^']*' | \( [^()]* \) ) )?
        \s* \)
    )
  | (?P<auto> < (?P<autourl>                 # <https://example.com> autolink
        (?i:https?|file)://[^\s<>]+ | (?i:mailto):[^\s<>]+ ) >
    )
  | (?P<url>                                 # a bare URL sitting in prose
        \b (?: (?i:https?|file):// | (?i:mailto): ) [^\s<>"'`]+
    )
    """,
    re.VERBOSE,
)
# The '+' on both bodies above is load-bearing where '*' would read more
# naturally: '*' makes a bare "https://" a link to nothing, and "[label]()" a
# link back to the page itself.

# Punctuation that reads as the sentence's rather than the URL's.
LINK_TRAILING = ".,;:!?'\"”’)]}>*_"

# \s misses the C0 characters, and an attribute value is entity-decoded before
# it is parsed as a URL, so "java\x01script:" has to be stripped before the
# scheme is read.
LINK_CTRL_RE = re.compile(r"[\x00-\x20\x7f]")


def trim_url(url: str) -> tuple[str, str]:
    """Split a URL from trailing punctuation that belongs to the prose."""
    tail = ""
    while url and url[-1] in LINK_TRAILING:
        # Keep a ')' that closes a '(' from inside the URL. Written the
        # intuitive way round -- count("(") > count(")") -- this silently
        # truncates .../wiki/Foo_(bar).
        if url[-1] == ")" and url.count(")") <= url.count("("):
            break
        tail = url[-1] + tail
        url = url[:-1]
    return url, tail


def safe_href(raw: str) -> str | None:
    """The only thing allowed to produce a link target; None means plain text.

    Returns the string it validated rather than the one it was handed:
    validating one spelling and emitting another is how allowlists get walked
    past.
    """
    probe = LINK_CTRL_RE.sub("", raw)
    scheme, sep, rest = probe.partition(":")
    if not sep or any(c in scheme for c in "/?#"):
        return None              # "//evil.com", "./rel", "a/b:c" -- not schemes
    scheme = scheme.lower()
    if scheme not in LINK_SCHEMES:
        return None              # javascript:, data:, vbscript:, ...
    if scheme == "mailto":
        return probe if rest else None
    if not rest.startswith("//"):
        return None              # require the authority form
    if scheme != "file" and rest[2:3] in ("", "/"):
        return None              # "https://" with no host
    return probe


def link_parts(m: re.Match) -> tuple[str, str, str] | None:
    """(href, text, trailing prose) for a LINK_RE match, or None if not a link.

    Shared so the two renderings agree about what counts as a link: a span this
    rejects stays literal in both.
    """
    if m.group("md") is not None:
        raw = m.group("angle")
        if raw is None:
            raw = m.group("bare") or ""
        href = safe_href(raw)
        return (href, m.group("label"), "") if href else None
    if m.group("auto") is not None:
        href = safe_href(m.group("autourl"))
        return (href, href, "") if href else None
    url, tail = trim_url(m.group("url"))
    href = safe_href(url)
    return (href, href, tail) if href else None


def plain(text: str) -> str:
    """Reduce links to what a terminal can show: the label, or the bare URL.

    A markdown link's target is dropped because the label is what the reader
    wants and the URL is what wrecks the column width; the HTML page keeps
    both. Anything safe_href rejects is left exactly as written.
    """
    out: list[str] = []
    at = 0
    for m in LINK_RE.finditer(text):
        out.append(text[at:m.start()])
        at = m.end()
        parts = link_parts(m)
        if parts is None:
            out.append(m.group(0))
            continue
        href, label, tail = parts
        out.append((label or href) + tail)
    out.append(text[at:])
    return "".join(out)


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
    # markup=False because rich reads square brackets as style tags: a cell of
    # "[x](https://e.com)" renders as "(https://e.com)", the label silently
    # gone, and so does anything else shaped like a tag. Cells are data here,
    # never markup.
    console = Console(width=width, no_color=True, highlight=False,
                      force_terminal=False, file=io.StringIO(), markup=False)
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


def wants_external(headers, rows, flag: bool | None) -> bool:
    """Whether to write the HTML copy. `flag` is --html/--no-html; None = auto.

    Counts the parsed shape, so it must be called before a layout fallback
    reassigns headers/rows: a 2x6 table transposes to 6x3 and would stop
    qualifying, which is backwards -- wide and shallow is the shape that needs
    a browser most.
    """
    if flag is not None:
        return flag
    return len(rows) >= EXTERNAL_ROWS or len(headers) >= EXTERNAL_COLS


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
    p.add_argument("--html", action=argparse.BooleanOptionalAction, default=None,
                   help=f"write a self-contained HTML copy and print a file:// "
                        f"link on stderr. Automatic at >= {EXTERNAL_ROWS} rows "
                        f"or >= {EXTERNAL_COLS} columns, where no terminal does "
                        f"the table justice; --html forces it for a smaller "
                        f"table, --no-html suppresses it.")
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

    external = wants_external(headers, rows, args.html)
    # Three forms of the same data, and which one each stage gets matters.
    #   raw_*  exactly as parsed -- the HTML page needs the URLs, and the layout
    #          decision needs the widths the caller actually handed over.
    #   plain  labels only -- what the terminal renders.
    # Headings are reduced for both renderings, because neither links one: an
    # anchor in a th would swallow the HTML page's sort click.
    raw_headers, raw_rows = headers, rows
    headers = [plain(h) for h in headers]
    rows = [[plain(c) for c in r] for r in rows]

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
        # Measured on raw_*, deliberately. Sizing on the shortened labels lets a
        # borderline table squeeze into a width it cannot really use: it stops
        # transposing and becomes a grid of columns shredded mid-word, which is
        # worse than the fallback it skipped. The layout a caller gets must not
        # change just because a cell happens to hold a link.
        if fits(raw_headers, raw_rows, width, box_style, args.max_word):
            layout = "table"
        else:
            # A wide table with few rows still reads as a table once turned on
            # its side; past that, one block per row is the only honest layout.
            t_headers, t_rows = transpose(raw_headers, raw_rows)
            if len(rows) <= 4 and fits(t_headers, t_rows, width, box_style,
                                       args.max_word):
                layout = "transpose"
                alt = "records"
            else:
                layout = "records"
                alt = "transpose"
            note = (f"table.py: {len(headers)} columns will not fit {width} "
                    f"columns without breaking words; using {layout} layout "
                    f"(--layout {alt} is the other option)")
            if external:
                # Otherwise this reads as advice to add --html, which is already
                # on, and the agent re-runs for nothing.
                note += "; the html link below has the table in full"
            print(note, file=sys.stderr)

    def emit(text: str) -> int:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
        if not external:
            return 0
        # The import stays local: table_html imports from this module, so a
        # top-level import here would close the cycle and fail.
        from table_html import build_html, default_path
        # raw_rows, and the untransposed headers: the terminal may have been
        # given a fallback layout, and a browser has no width ceiling to fit.
        try:
            path = default_path(headers, raw_rows, title)
            with open(path, "w") as fh:
                fh.write(build_html(headers, raw_rows, title))
        except OSError as exc:
            # The table itself is already out. Failing to produce output that
            # was asked for is an error; failing to produce output nobody asked
            # for must not take down the run.
            print(f"table.py: could not write the HTML copy: {exc}",
                  file=sys.stderr)
            return 2 if args.html else 0
        # stdout, with the table. It was briefly moved to stderr on the theory
        # that a file:// URL is not clickable inside a code fence -- but SKILL.md
        # has the caller paste stdout, so moving it there meant the link only
        # reached the user if the agent happened to mention it, and the external
        # table stopped showing up at all. Guaranteed delivery beats tidiness.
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
