# table.py / table_html.py reference

## Contents

- [Input formats](#input-formats)
- [When it cannot be a table](#when-it-cannot-be-a-table)
- [table.py flags](#tablepy-flags)
- [table_html.py — the link escape hatch](#table_htmlpy--the-link-escape-hatch)
- [Links in cells](#links-in-cells)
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

**But that is the trade, not a free win, and never a default.** `simple_head`
removes the vertical rules *and* the separators between rows, so a reader whose
eye was following a column loses the thing it was following. Applied to a table
that already fit, it reads as the skill having regressed — that has actually
happened here, and cost an investigation into a defect that did not exist. Reach
for it only when the alternative is `records` or `transpose`.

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
| `--html` | Force the HTML copy for a table under the threshold. |
| `--no-html` | Suppress it. Both spell one option, so `--html --no-html` is ordinary last-one-wins. |

## table_html.py — the link escape hatch

The page is written automatically at **≥ 10 rows or ≥ 5 columns** — the two
numbers that predict a table won't read well in any terminal — so `--html` is only
for forcing it onto a smaller one. Both thresholds count the shape that was
*parsed*, not the orientation a fallback layout settled on; a 2×6 table transposes
to 6×3, and counting that would deny a page to exactly the wide, shallow tables
that need a browser most. For the same reason the page always uses the original
orientation, even when the terminal got a `transpose`.

It is a self-contained page (sticky sortable headers, zebra rows, right-aligned
numeric columns, light/dark by system preference, no network requests, nothing
editable). The filename is a hash of the data, so re-rendering the same table
reuses the file instead of littering, and the directory is pruned to the 20
newest.

**The link goes to stdout, after the table.** It was briefly moved to stderr on
the theory that a `file://` URL is not clickable inside a code fence. That was a
bad trade: `SKILL.md` has the caller paste stdout, so on stderr the link reached
the user only when the agent happened to mention it, and the external table
stopped showing up at all. Guaranteed delivery beats tidiness — paste the table
into the fence and put the link on its own line after it. Only the layout note
and the write-failure note go to stderr.

Writing the page can fail — a read-only `$HOME`, a full disk. When it was
automatic that is a note on stderr and exit 0, because the table itself already
succeeded and output nobody asked for must not fail a run. With an explicit
`--html` it is an error and a non-zero exit.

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

## Links in cells

Recognised in a cell: `[label](url)` (inline or whole-cell), `<https://…>`, and a
bare `http://`, `https://`, `file://` or `mailto:` URL sitting in prose.

- **Plain text** reduces `[label](url)` to `label` — the label is what the reader wants, and it keeps a long URL from dominating the column. A bare URL is left visible, since dropping it would strand information the scrollback has no other route to.
- **The layout is chosen from the text as parsed, not from the labels.** Sizing on the shortened labels let a borderline table squeeze into a width it could not really use: it stopped transposing and became a grid of columns shredded mid-word, which is worse than the fallback it skipped. So whether a cell holds a link never changes which layout you get. This cost a regression once; don't "simplify" it back.
- **The HTML page** hyperlinks both, with the URL in a `title` so hover reveals it. That matters because the sort handler keys on the cell's text, which is now the label: a linked cell sorts by what the reader sees, and copy-paste yields the label rather than the URL.

Only `http`, `https`, `file` and `mailto` ever become a link target. Everything
else — `javascript:`, `data:`, a protocol-relative `//host` — stays literal text
in *both* renderings, so the two never disagree about what is a link. A rejected
span is never re-scanned either: `[x](javascript:https://y)` renders whole rather
than becoming a link labelled `x` that points at `y`.

Two limits worth knowing rather than working around: a label containing brackets
(`[a [b] c](url)`) falls back to literal text, and `example.com` with no scheme is
never a link — version strings, filenames like `config.py` and bare hostnames in a
Notes column would all become false positives.

Unrelated but in the same area: `rich` reads square brackets as style tags, so the
plain-text renderer runs with `markup=False`. Without it a cell of
`[x](https://e.com)` renders as `(https://e.com)` — label silently gone, no
warning.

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
