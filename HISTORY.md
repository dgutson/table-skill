# History

> Completed roadmap items, newest first.

## 2026-09-02

- **Layout no longer changes because a cell holds a link.** A real regression, reported as
  "the inner borders are gone". `plain()` reduces `[label](url)` to `label`, which shrank
  `min_widths` and flipped `fits()` from false to true — so borderline tables stopped
  transposing and rendered as grids of columns shredded mid-word, losing the per-field
  rules the transpose had. The layout decision is now taken on the text as parsed.
  Confirmed across 460 old-vs-new render pairs: zero layout mismatches, zero rule
  regressions. Pinned by `test_layout_is_decided_on_the_parsed_text_not_the_labels`,
  which fails against the defect.
- **The external table shows up again.** A real regression, reported as "it doesn't show
  up besides a large number of rows". The `html: file://` link had been moved to stderr,
  but `SKILL.md` has the caller paste stdout — so the link only reached the user when the
  agent happened to mention it. Back on stdout. Pinned by `test_html_link_is_on_stdout`.
- **R-001 — precedence over another skill's table format.** `SKILL.md` now says that when
  another skill prescribes markdown-table output, the render still goes through
  `table.py` and its layout replaces the prescribed markup.
- **R-002 — the cost of `simple_head` is stated.** `SKILL.md` says not to reach for
  `--style` unless a table genuinely doesn't fit; `references/options.md` records that it
  removes the row separators as well as the vertical rules, and that applying it to a
  table which already fit has already been misread here as a defect.
- **Correction to an earlier entry.** A prior session recorded both reported symptoms as
  "not defects, misdiagnoses by the caller", which would have suppressed re-investigation.
  One of the two was a genuine defect (the layout regression above). The emoji finding was
  correct and still holds: `rich` accounts for east-asian width, output is byte-identical
  to the pre-change commit, and rules land at the same display columns on every row,
  including a VS16 emoji. Record a symptom as "not a defect" only with a differential
  against the pre-change code, not by inspecting the current output alone.
