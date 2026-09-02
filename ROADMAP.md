# Roadmap

> Pending work only — finished items move to HISTORY.md.
> This is the durable record of what's outstanding. Read it instead of reconstructing
> the state of play from git history, old conversations, or a sweep of the code.
> Next thing to work on: the first item under the earliest horizon whose **Blocked-by**
> entries are no longer present in this file.

Format: 1
Next ID: R-003

## Not broken — checked 2026-09-02, recorded so it is not re-investigated

Two things looked like regressions from the linkify change and are not. Both were
misdiagnoses by the caller, not defects:

- **Emoji column width is handled correctly.** `rich` does east-asian width accounting. A
  row containing `❌` is one *character* shorter than its neighbours and exactly the same
  number of *display columns*, which is why the rules still line up. Measured by comparing
  vertical-rule positions across every line of a rendered table.
- **Inner borders are intact.** They disappear only under `--style simple_head`, which is
  what that style is for. The default `heavy_head` renders full box rules.
- The test suite passes: 70 tests. A bare `pytest` run fails to *collect* because
  `scripts/table.py` gets `rich` from its own PEP-723 header; use
  `uv run --with pytest --with rich pytest tests/ -q`.

---

## Now

### R-001 — Say what wins when another skill prescribes a markdown table

- **Category:** Triggering
- **What:** State precedence in `SKILL.md`: when another skill's instructions specify
  markdown-table output, `scripts/table.py` still renders it, and its own layout replaces
  the prescribed markup. Name the case explicitly, since a caller following a second set of
  instructions has no reason to look here.
- **Why:** `/roadmap:list` documents its output as markdown tables with a `|---|---|`
  header rule. Nothing in either skill reconciles that with this one, so a caller obeying
  the roadmap skill emits exactly the markdown-table syntax this skill exists to prevent —
  the terminal refolds it and the alignment collapses. On 2026-09-02 the tables were only
  laid out here because the caller chose to override the roadmap skill on its own
  initiative, which is not a mechanism that can be relied on. Other skills that emit
  tables will have the same collision.
- **Outcome:** A caller following another skill's table format still routes the render
  through `table.py`, and the precedence is written down where that caller will see it.
- **Blocked-by:** —
- **Enables:** —

## Next

### R-002 — Say when NOT to use `--style simple_head`

- **Category:** Docs
- **What:** In `SKILL.md` and `references/options.md`, state that `simple_head` is a
  response to a table that does not otherwise fit, not a default — and that it removes the
  vertical rules and row separators, which is the trade being made for the width.
- **Why:** `references/options.md` describes what the style buys ("roughly one column of
  width per table column") but never what it costs, and `SKILL.md` does not mention it at
  all. On 2026-09-02 a caller applied it reflexively to a table that fit comfortably, the
  missing rules were read as a regression in the skill, and time went into investigating a
  defect that did not exist. A style that silently removes structure needs its cost stated
  next to its benefit.
- **Outcome:** The flag is described with both its benefit and its cost, and a caller
  reaches for it only when a table would otherwise fall back to `records` or `transpose`.
- **Blocked-by:** —
- **Enables:** —
