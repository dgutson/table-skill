# Triggering measurements

Model: `claude-opus-5`. 3 runs per query, each in a throwaway directory.

## Decision

**Leave the description alone.** Recall 30/30 on self-contained positives, and
0/30 false fires on adversarial near-misses. There is nothing to fix, and editing
a description that measures perfectly would risk trading away the near-miss
behaviour for no gain.

Revisit only if real usage produces a miss. A miss is diagnosable: the skill
either fires (`Skill(skill="table")` appears) or it doesn't, and only the
description governs that.

## Runs

| Run | What it measured | Result | Valid? |
| --- | --- | --- | --- |
| skill-creator `run_eval.py` | trigger rate via a temp clone | 0/60 | **No — broken instrument** |
| `measure_triggering.py`, v1 queries | real skill, empty working dir | recall 16.7%, false fire 0% | Recall no, false fire yes |
| `measure_triggering.py`, v2 positives + fixture | real skill, data present | recall 100% (30/30) | Yes |

### Why run_eval.py could not measure this skill

It writes a temporary command file named `<skill>-skill-<hash>` and counts a
trigger only when *that* name is invoked. With the real skill installed, the model
invokes `table`, so `clean_name in tool_input["skill"]` never matches: `"table-
skill-a1b2c3" in "table"` is false. Every genuine trigger scored as a miss.

It reported 0/60 with "10 passed" — the ten passes being negatives that pass
trivially by never firing. Taken at face value it would have justified rewriting a
description that in fact works. A verified counter-example: running the redis /
memcached query directly showed `Skill: {"skill": "table"}`, then the script being
run, then a box-drawn table with no markdown pipe table in the answer.

It also resolves "project root" by walking up for a `.claude/` directory, which
from inside the plugin cache lands on `$HOME` — so queries ran with no project
context.

### Why v1 recall was not a real number

Nine of the ten positives asked the model to tabulate files that did not exist in
an empty directory: no `pyproject.toml`, no pytest output, no `settings.json`, no
actually-pasted table. Declining to render data you cannot obtain is correct, so
those runs measured the fixture, not the description. The one positive answerable
from knowledge alone (redis vs memcached) fired 3/3 even in v1.

### v2: same phrasing, data supplied

`trigger-eval-positives-v2.json` keeps the casual wording and supplies what each
query needs — `evals/fixture/` (pyproject, pytest log, nine-hook settings.json,
benchmark JSON) copied fresh per run, or data pasted inline. `--max-turns 6` so a
run can reach the point of formatting an answer.

Every positive fired 3/3, and **8 of the 10 never say "table" or "tabulate"** —
they ask to "scan it quickly", "put the tradeoffs side by side", "show me the
delta", "one-glance overview". Firing on intent rather than keyword is the
behaviour that matters, since that is how tables actually get requested.

## What is still unmeasured

- **Recall here is a floor.** These are one-shot runs with no conversation history. In a real session the strongest signal — the user having just complained about a mangled table — exists only in context.
- **Negatives were not re-run against the fixture.** A near-miss should be ignored regardless of context, but the 0/30 was measured on an empty directory.
- **Only triggering was scored, not adherence.** The one hand-inspected run followed the workflow correctly (script invoked, box-drawn output, no markdown pipe table). That is a single observation, not a rate.
- **There is now more adherence to miss.** The skill tells the agent to offer the `html:` link that tables past 10 rows or 5 columns print on stderr, and to write URLs in cells as `[label](url)`. Both are instructions this harness cannot see: it scores whether the skill fired, not what the agent did once it had. A link the script wrote and the agent never mentioned is invisible to every number in this file.

## Reproducing

```bash
python3 evals/measure_triggering.py \
  --eval-set evals/trigger-eval-positives-v2.json \
  --out evals/results-positives-v2.json \
  --fixture evals/fixture --runs-per-query 3 --workers 6 --max-turns 6
```

`trigger-eval.json` holds the full 20-query set (10 positive, 10 near-miss) used
for the false-fire measurement. Do not use skill-creator's `run_eval.py` on an
installed skill; see above.
