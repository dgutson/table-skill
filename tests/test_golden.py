"""Characterisation tests: pin what the renderer actually produces.

Why these exist, plainly. The unit tests in test_links.py check functions whose
answers I could predict. Both regressions this suite failed to catch lived in
the seams between those functions -- plain() feeding the width arithmetic, and
which stream carries the html link -- and neither was something I thought to
assert, because if I had thought of it I would not have broken it.

A golden file encodes no opinion about what is correct. It records what the
command did, so any change to rendering, layout choice, stream routing or exit
code becomes a diff that a human has to read and accept. That is the only kind
of test that catches a regression nobody predicted.

Regenerating is deliberately a separate step:

    REGEN_GOLDEN=1 uv run --with pytest --with rich pytest tests/test_golden.py

Then read `git diff tests/golden/` before committing. A golden updated without
reading the diff is worse than no golden at all -- it launders the regression
into the expected output.
"""

import os

import pytest

from snapshot import snapshot

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
GOLDEN = os.path.join(HERE, "golden")

CASES = sorted(f for f in os.listdir(FIXTURES) if f.endswith((".json", ".md")))


@pytest.mark.parametrize("fixture", CASES)
def test_golden(fixture, table_env):
    got = snapshot(os.path.join(FIXTURES, fixture), table_env)
    expected_path = os.path.join(GOLDEN, fixture.rsplit(".", 1)[0] + ".txt")

    if os.environ.get("REGEN_GOLDEN"):
        with open(expected_path, "w") as fh:
            fh.write(got)
        pytest.skip(f"regenerated {os.path.basename(expected_path)}")

    assert os.path.exists(expected_path), (
        f"no golden for {fixture}; run with REGEN_GOLDEN=1 and read the diff")
    with open(expected_path) as fh:
        expected = fh.read()
    if got != expected:
        import difflib
        diff = "\n".join(difflib.unified_diff(
            expected.split("\n"), got.split("\n"),
            "golden", "actual", lineterm=""))
        pytest.fail(f"rendering changed for {fixture}:\n{diff}")


def test_golden_html_page():
    """The page's markup was only covered by linkify() unit tests.

    A change to build_html or the stylesheet -- a lost border, a dropped
    rel=noopener, a broken sort handler -- would not have shown up anywhere.
    This pins the whole document.
    """
    import json

    from table import parse_input
    from table_html import build_html

    with open(os.path.join(FIXTURES, "links.json")) as fh:
        headers, rows, title = parse_input(fh.read())
    got = build_html(headers, rows, title)
    expected_path = os.path.join(GOLDEN, "links.html")

    if os.environ.get("REGEN_GOLDEN"):
        with open(expected_path, "w") as fh:
            fh.write(got)
        pytest.skip("regenerated links.html")

    with open(expected_path) as fh:
        expected = fh.read()
    if got != expected:
        import difflib
        pytest.fail("the HTML page changed:\n" + "\n".join(difflib.unified_diff(
            expected.split("\n"), got.split("\n"), "golden", "actual", lineterm="")))
