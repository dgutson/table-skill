# table skill

## Roadmap

This repo is governed by ROADMAP.md (pending work) and HISTORY.md (completed work).

- **Start here for context.** ROADMAP.md is the durable record of work that is established
  but unfinished. Read it rather than reconstructing the state of play from git history,
  old conversations, or a sweep of the code.
- Items are grouped **Now / Next / Later**. To choose what to work on, take the first item
  under the earliest horizon whose **Blocked-by** entries are no longer present in the file.
- When you finish an item: delete it from ROADMAP.md, add a line under today's date at the
  top of HISTORY.md recording the outcome **actually** achieved, and drop its ID from the
  **Blocked-by** list of every item it was blocking.
- When **Now** empties, promote the readiest items from **Next**, so the file keeps
  answering "what should I be doing" rather than going quiet.
- ROADMAP.md holds pending work only. Never mark an item done in place — removal is what
  "done" means here.

## Running the tests

```bash
uv run --with pytest --with rich pytest tests/ -q     # 86 tests
```

`--with rich` is required: `scripts/table.py` normally gets `rich` from its own PEP-723
header, so a bare `pytest` run fails at import and looks like a broken test module.

Three layers, and the reason for each is worth knowing before adding a fourth:

- **`test_links.py`** — unit tests of the pure functions (`plain`, `safe_href`, `trim_url`,
  `linkify`, `wants_external`). These check answers that can be predicted in advance,
  which is also their limit: on 2026-09-02 two regressions shipped past 70 of them,
  because both lived in the seams between functions rather than inside one.
- **`test_golden.py`** — characterisation snapshots of what the command actually emits:
  stdout, stderr, exit code, per fixture × width × style, plus the whole HTML page. These
  encode no opinion about what is correct, so they catch changes nobody predicted, which
  is the only kind that causes a regression. Regenerate deliberately:

  ```bash
  REGEN_GOLDEN=1 uv run --with pytest --with rich pytest tests/test_golden.py
  git diff tests/golden/          # READ THIS before committing
  ```

  A golden updated without reading the diff launders the regression into the expected
  output, which is worse than having no golden.
- **`dev/differential.py`** — compares this tree against an older git ref across the
  fixtures plus generated shapes, classifying findings as LAYOUT / RULES / CHANNEL / EXIT
  (structural, almost always bugs) versus CONTENT (usually intended). This is what found
  the 2026-09-02 regressions once the unit tests had missed them. Run it before shipping a
  change to layout, width or output routing:

  ```bash
  uv run dev/differential.py <ref-you-trust>      # e.g. the last release tag
  ```

  LAYOUT or RULES above zero means a reader somewhere gets a worse shape than before.
