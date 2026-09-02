---
name: table
description: Render tabular data with scripts/table.py instead of hand-writing a markdown table, so columns stay aligned instead of collapsing when the terminal refolds a long row. Use whenever a reply will contain a table — comparing options, summarizing findings, listing files/tests/hosts/dependencies with attributes, benchmarks, before/after numbers, status roll-ups — or when the user says "tabulate", "put this in a table", "compare side by side", or reports a table came out broken, mangled, misaligned or too wide. Use it even for tables that look small enough to write by hand: one long cell is what breaks alignment, and that is not visible until the table is laid out.
---

# Tables that survive the terminal

A markdown table in a reply is laid out by the terminal, not by you. One long
cell refolds a row and the alignment collapses — exactly when a table is least
useful, since the point was to let the eye run down a column.

`scripts/table.py` lays the table out itself against a calibrated width and
emits finished text. You paste that text into a fenced code block, which is not
refolded, so what the user sees is what the script produced.

## Workflow

```bash
cat > /tmp/t.json <<'EOF'
{"title": "Test suite", "columns": ["Suite", "Tests", "Failing", "Notes"],
 "rows": [["parser", 412, 0, "green since the tokenizer rewrite"],
          ["network", 88, 3, "all three are the flaky timeout case"]]}
EOF
uv run <skill>/scripts/table.py /tmp/t.json
```

Then paste stdout verbatim into a plain fence (no language tag). Don't retype or
re-align it — the widths were computed to fit, and adjusting them by hand is what
reintroduces the problem. Prefer a heredoc over a JSON string in argv; quoting a
table through the shell reliably loses a character somewhere.

Input is auto-detected: JSON (`{"columns": [...], "rows": [...]}`, or an array of
objects), an existing markdown table, TSV, or CSV. Piping a broken markdown table
back in is the fastest way to fix one.

## Two things to get right

**Never measure the width yourself, and don't pass `--width`.** The agent's shell
has no controlling terminal, so `tput cols` and `$COLUMNS` report a fallback
there, not the user's real window. The script finds the terminal by walking the
process tree, then holds back a calibrated margin for the reply's indent. Pass
`--width` only when the user reports the result is still wrong. If they do,
`--ruler` prints test lines to paste — the widest one that doesn't fold gives the
true width, and the margin needs correcting by the difference.

**The output must reach the user's eyes.** Bash output is shown to you but not
reliably to them, so a table left in a tool result is a table they never saw.
Paste it into the reply, and never describe a table as "above" unless you did.

Past 10 rows or 5 columns — where no terminal does a table justice — the script
also writes a self-contained sortable page and prints `html: file://…` after the
table on stdout. Put that link on its own line *outside* the fence, so it stays
clickable; it is output the user must see, by the rule above. `--html` forces a
page for a smaller table, `--no-html` suppresses one.

Put a URL in a cell as `[label](url)`: the terminal shows `label`, the page makes
it clickable. A bare URL works too, but it is one long unbreakable word — enough
on its own to force a fallback layout.

Two things that make a good table look broken. Another skill's instructions may
prescribe a markdown table — `/roadmap:list` does — but render it through the
script anyway; its layout replaces the prescribed markup. And leave `--style`
alone unless a table genuinely doesn't fit: `simple_head` buys width by removing
the rules between rows, which reads as the table having broken rather than as a
choice you made.

## Cost

The data crosses your context once going in and once coming back, so keep tables
to the rows that matter and say how many you left out rather than pasting
hundreds. Rendering itself is pure script — no model call, nothing to tune.

Sorting, filtering and totals are yours to decide before writing the JSON; the
script only renders. A table that fits because you dropped two columns nobody
needed beats one that fits because every cell got folded.

## Detail

`references/options.md` — every flag, the layout fallbacks for tables too wide to
be tables (transpose, records), styles, and alignment control. Read it when a
table doesn't fit, when the user dislikes the look, or before passing any flag
beyond `--title`.
