#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["rich"]
# ///
"""Write tabular data to a self-contained HTML file and print a file:// link.

The point is that a browser has no width ceiling, so a table too big for any
terminal still reads properly -- while the cheap plain-text version stays in the
transcript. Nothing is loaded from the network and nothing is editable.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from table import numeric_columns, parse_input  # noqa: E402

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{
    --bg: #ffffff; --fg: #1a1c1e; --muted: #5c6370; --line: #d7dae0;
    --head: #f2f4f7; --zebra: #fafbfc; --accent: #2f6fb0;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #1e1f22; --fg: #e6e6e6; --muted: #8a8f98; --line: #3a3d43;
      --head: #2b2d31; --zebra: #24262a; --accent: #6aa8e0;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 24px 48px; background: var(--bg); color: var(--fg);
    font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif;
  }}
  h1 {{ font-size: 21px; margin: 0 0 4px; font-weight: 600; }}
  p.meta {{ color: var(--muted); font-size: 13px; margin: 0 0 20px; }}
  .scroll {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{
    text-align: left; vertical-align: top; padding: 10px 14px;
    border-bottom: 1px solid var(--line); border-right: 1px solid var(--line);
  }}
  th:last-child, td:last-child {{ border-right: none; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  thead th {{
    position: sticky; top: 0; background: var(--head); font-weight: 600;
    cursor: pointer; user-select: none; white-space: nowrap;
    border-bottom: 2px solid var(--line);
  }}
  thead th:hover {{ color: var(--accent); }}
  thead th::after {{ content: " \\2195"; color: var(--muted); font-size: 11px; }}
  thead th.asc::after {{ content: " \\2191"; color: var(--accent); }}
  thead th.desc::after {{ content: " \\2193"; color: var(--accent); }}
  tbody tr:nth-child(even) {{ background: var(--zebra); }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums;
            white-space: nowrap; font-family: ui-monospace, monospace; }}
</style></head>
<body>
<h1>{heading}</h1>
<p class="meta">{count} rows &middot; {cols} columns &middot; click a column
heading to sort</p>
<div class="scroll">
<table><thead><tr>{head}</tr></thead><tbody>
{body}
</tbody></table>
</div>
<script>
// Sorting is the one thing a static page cannot express, and the reason to open
// a big table here rather than read it in the terminal.
const table = document.querySelector('table');
const tbody = table.tBodies[0];
const numeric = new Set({numeric});
table.tHead.querySelectorAll('th').forEach((th, col) => {{
  th.addEventListener('click', () => {{
    const desc = th.classList.contains('asc');
    table.tHead.querySelectorAll('th').forEach(o =>
      o.classList.remove('asc', 'desc'));
    th.classList.add(desc ? 'desc' : 'asc');
    const key = tr => tr.children[col].textContent.trim();
    const rows = [...tbody.rows].sort((a, b) => {{
      if (numeric.has(col)) {{
        const na = parseFloat(key(a).replace(/[^0-9.eE+-]/g, ''));
        const nb = parseFloat(key(b).replace(/[^0-9.eE+-]/g, ''));
        if (!isNaN(na) && !isNaN(nb)) return desc ? nb - na : na - nb;
      }}
      return desc ? key(b).localeCompare(key(a)) : key(a).localeCompare(key(b));
    }});
    rows.forEach(r => tbody.appendChild(r));
  }});
}});
</script>
</body></html>
"""


def build_html(headers, rows, title) -> str:
    numeric = numeric_columns(headers, rows)
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body_rows = []
    for row in rows:
        cells = []
        for i in range(len(headers)):
            value = html.escape(row[i] if i < len(row) else "")
            cells.append(f'<td class="num">{value}</td>' if i in numeric
                         else f"<td>{value}</td>")
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    heading = title or "Table"
    return PAGE.format(
        title=html.escape(heading), heading=html.escape(heading),
        count=len(rows), cols=len(headers), head=head,
        body="\n".join(body_rows), numeric=sorted(numeric),
    )


# Not /tmp, and not a dot-directory. The default browser here is a snap, and
# snap confinement gives each snap a private /tmp -- a file written to the host
# /tmp exists but is invisible to the browser, which reports "File not found".
# The snap "home" interface grants access to non-hidden files under $HOME only,
# so a visible directory there is the one location both sides can see.
OUTPUT_DIR = os.environ.get("CLAUDE_TABLE_DIR") or os.path.expanduser(
    "~/claude-tables")
KEEP = 20


def prune(directory: str) -> None:
    """Keep the directory from growing without bound; it lives in $HOME."""
    try:
        files = [os.path.join(directory, f) for f in os.listdir(directory)
                 if f.startswith("table-") and f.endswith(".html")]
    except OSError:
        return
    for stale in sorted(files, key=os.path.getmtime, reverse=True)[KEEP:]:
        try:
            os.remove(stale)
        except OSError:
            pass


def default_path(headers, rows, title) -> str:
    """Stable per-table name, so re-rendering the same data reuses the file."""
    digest = hashlib.sha1(
        (str(title) + str(headers) + str(rows)).encode()).hexdigest()[:10]
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    prune(OUTPUT_DIR)
    return os.path.join(OUTPUT_DIR, f"table-{digest}.html")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", default="-")
    p.add_argument("--title")
    p.add_argument("-o", "--out", help=f"output path (default: {OUTPUT_DIR}/table-<hash>.html)")
    args = p.parse_args()

    text = sys.stdin.read() if args.input == "-" else open(args.input).read()
    headers, rows, title = parse_input(text)
    if not rows:
        print("table_html.py: no rows to write", file=sys.stderr)
        return 2

    title = args.title or title
    path = args.out or default_path(headers, rows, title)
    with open(path, "w") as fh:
        fh.write(build_html(headers, rows, title))
    print(f"file://{os.path.abspath(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
