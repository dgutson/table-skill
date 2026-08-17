# table.py / table_html.py / table_qt.py reference

## Contents

- [Input formats](#input-formats)
- [When it cannot be a table](#when-it-cannot-be-a-table)
- [table.py flags](#tablepy-flags)
- [table_html.py — the link escape hatch](#table_htmlpy--the-link-escape-hatch)
- [table_qt.py flags](#table_qtpy-flags)
- [Width calibration](#width-calibration)

## Input formats

Auto-detected from the content, so pass whatever you already have.

- **JSON object** — `{"columns": [...], "rows": [[...]], "title": "..."}`. `headers`/`data` are accepted aliases. Rows may be objects keyed by column name instead of arrays.
- **JSON array of objects** — `[{"name": "a", "size": 12}, ...]`. Columns come from keys in first-seen order, so records needn't be uniform.
- **JSON array of arrays** — first inner array is the header row.
- **Markdown table** — reflows an existing table. The fastest fix for one that came out broken.
- **TSV / CSV** — first row is the header. Convenient for piping other tools' output.

Ragged rows are padded, nulls render empty, booleans become `true`/`false`, and
nested lists/objects flatten to a short string rather than raising.

## When it cannot be a table

A table only works if every column can hold its longest word unbroken. Past that,
a grid of shredded three-character columns is worse than admitting defeat, so
`--layout auto` switches:

- **transpose** — columns become rows. Picked when the table is too wide but has ≤4 rows, where it usually reads better than the original would have.
- **records** — one labelled block per row. The fallback for many wide rows.

The chosen layout and the alternative are named on stderr. If the choice reads
badly, force it with `--layout transpose|records|table`. Forcing `table` is
allowed and will break words mid-token — occasionally right for a column of
hashes or paths nobody reads letter by letter.

Before reaching for a fallback, consider whether `--style simple_head` solves it:
dropping the vertical rules returns roughly one column of width per table column,
which is often enough to keep a real table.

## table.py flags

| Flag | Effect |
| --- | --- |
| `--title TEXT` | Caption above the table. Also read from a `title` key in JSON. |
| `--style NAME` | `heavy_head` (default), `rounded`, `simple_head`, `ascii`, `markdown`. `simple_head` buys width back; `ascii` for anywhere Unicode box characters might be mangled. |
| `--no-row-lines` | Drop the rule between rows. Denser, but rows with wrapped cells become hard to tell apart, so keep the rules whenever any cell wraps. |
| `--align SPEC` | `--align Cost=right,3=center`, by column name or 0-based index. Columns whose values are all numeric are right-aligned already; this overrides that or aligns text. |
| `--layout NAME` | `auto` (default), `table`, `records`, `transpose`. |
| `--max-word N` | How long a word a column must hold unbroken before the table counts as not fitting (default 14). Lower it to keep a wide table as a table. |
| `--width N` | Override the detected width. Only when the user reports the result is wrong. |
| `--margin N` | Columns held back from the detected width (default 6, measured). |
| `--ruler` | Print exact-width test lines to paste into a reply, for recalibrating the margin. |
| `--report-width` | Print the resolved width and how it was found, then exit. Use this to diagnose a width complaint. |
| `--html` | Also write a self-contained HTML copy and print a `file://` link after the table. |

## table_html.py — the link escape hatch

`--html` on table.py, or `table_html.py` standalone, writes a self-contained page
(sticky sortable headers, zebra rows, right-aligned numeric columns, light/dark by
system preference, no network requests, nothing editable) and prints a `file://`
link. The filename is a hash of the data, so re-rendering the same table reuses
the file instead of littering, and the directory is pruned to the 20 newest.

**Files go to `~/claude-tables/`, not `/tmp`, and this matters.** A snap-packaged
browser (Firefox on Ubuntu is one) runs with a private `/tmp`, so a page written
to the host `/tmp` exists on disk yet the browser reports "File not found". The
snap `home` interface only grants access to non-hidden files under `$HOME`, which
rules out dot-directories too. Override with `CLAUDE_TABLE_DIR` if needed, but
don't "tidy" this back to `/tmp` or `~/.cache` — it silently breaks the link.

The pattern this exists for: paste the plain-text table so it stays in the
scrollback, then offer the link for the reader who wants to sort it or who needs
the columns a terminal cannot fit. A browser has no width ceiling, so this is the
answer for tables that would otherwise fall back to `records`.

## table_qt.py flags

A read-only desktop window: click headers to sort, `ctrl +/-` to resize text,
`ctrl+c` copies the selection as TSV, `esc` closes. Nothing is editable by
design. Takes the same input formats.

| Flag | Effect |
| --- | --- |
| `--title TEXT` | Window title and heading. |
| `--font-size N` | Base point size; everything else scales off it (default 16). |
| `--no-wrap` | Keep every row one line tall. |

Needs a graphical session — useless over plain SSH, and the table vanishes when
the window closes, so it leaves no record in the transcript. Launch it in the
background; it blocks until closed.

## Width calibration

`--margin` exists because the reply area is narrower than the terminal: replies
are indented and padded. The margin is a measured constant, not a guess —
overrunning by even one column refolds every row and undoes the whole point of
laying the table out here, while an over-large margin cramps every table for
nothing.

Measured value: on the author's 141-column terminal, a 135-column line rendered
without folding, giving a margin of 6. Note what this means — fenced code blocks
render *correctly* at that width. When a user says tables "break", the culprit is
markdown table syntax, which the terminal refolds; it is not the code block, and
the fix is never to emit markdown table syntax in the first place.

To recalibrate (new terminal, new font, a user reporting wrapped tables):

1. Run `uv run scripts/table.py --ruler`.
2. Paste the printed block into a reply, in a plain fence.
3. Ask which is the widest line whose closing `|` stays on its own row.
4. `margin = terminal columns − that width`. Update `DEFAULT_MARGIN` in `table.py`.

A previously rejected approach, recorded so it isn't retried: writing the table
straight to the terminal device found via the process tree. It costs almost no
tokens and does reach the screen, but it collides with the CLI's own redraw —
overlapping the spinner and leaving debris in the scrollback. Cheapness is not
worth corrupting the display.
