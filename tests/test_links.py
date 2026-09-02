"""Tests for the link grammar, the scheme allowlist and the size threshold.

These four functions are the parts of the plugin that a wrong answer makes
*unsafe* rather than ugly: safe_href is the only thing standing between a cell
of arbitrary parsed CSV and a clickable `javascript:` URL in a local file://
page. Table rendering itself stays untested on purpose -- it is judged by eye,
against a real terminal, which no assertion here could stand in for.

    uv run --with pytest --with rich pytest tests/
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import pytest  # noqa: E402

from table import (  # noqa: E402
    EXTERNAL_COLS, EXTERNAL_ROWS, plain, safe_href, trim_url, wants_external,
)
from table_html import linkify  # noqa: E402


# ------------------------------------------------------------- safe_href

@pytest.mark.parametrize("raw", [
    "javascript:alert(1)",
    "JAVASCRIPT:alert(1)",
    "JavaScript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox",
    "//evil.com",                  # protocol-relative: no scheme at all
    "./relative/path",
    "plain text",
    "a/b:c",                       # a path with a colon, not a scheme
    "https:/onlyoneslash",
    "https://",                    # no host
    "https:///nohost",
    "http://",
    "mailto:",                     # no recipient
    "java\x01script:alert(1)",     # C0 characters \s does not cover
    "\x00javascript:alert(1)",
])
def test_safe_href_rejects(raw):
    assert safe_href(raw) is None


@pytest.mark.parametrize("raw", [
    "https://example.com",
    "http://example.com/a?b=c#d",
    "HTTPS://EXAMPLE.COM",
    "file:///home/daniel/x.html",  # file:// legitimately has an empty host
    "mailto:a@b.com",
])
def test_safe_href_accepts(raw):
    assert safe_href(raw) == raw


def test_safe_href_returns_what_it_validated():
    """Validating one spelling and emitting another is how allowlists are had."""
    assert safe_href("https://x.com/\x01a") == "https://x.com/a"


# -------------------------------------------------------------- trim_url

@pytest.mark.parametrize("url, kept, tail", [
    ("https://x.com/a.", "https://x.com/a", "."),
    ("https://x.com/a,", "https://x.com/a", ","),
    ("https://x.com/a)", "https://x.com/a", ")"),
    ("https://x.com/a?!", "https://x.com/a", "?!"),
    # The paren belongs to the URL here, and the naive balance test drops it.
    ("https://en.wikipedia.org/wiki/Foo_(bar)",
     "https://en.wikipedia.org/wiki/Foo_(bar)", ""),
    ("https://x.com/a", "https://x.com/a", ""),
])
def test_trim_url(url, kept, tail):
    assert trim_url(url) == (kept, tail)


# ----------------------------------------------------------------- plain

@pytest.mark.parametrize("cell, want", [
    # The point of the feature: the label is what the column is sized from.
    ("[docs](https://example.com/very/long/path)", "docs"),
    ("see [docs](https://e.com) and [api](https://e.com/api)",
     "see docs and api"),
    ("[docs](https://e.com \"title\")", "docs"),        # title is discarded
    ("<https://x.com/a>", "https://x.com/a"),            # brackets dropped
    ("[](https://x.com/a)", "https://x.com/a"),          # empty label
    # A bare URL stays visible: dropping it would lose information the reader
    # has no other way to reach from the scrollback.
    ("go to https://x.com/a now", "go to https://x.com/a now"),
    # Anything safe_href rejects reads the same in both renderings.
    ("[x](javascript:alert(1))", "[x](javascript:alert(1))"),
    ("[x](//evil.com)", "[x](//evil.com)"),
    ("[label]()", "[label]()"),
    ("[a [b] c](https://x.com)", "[a [b] c](https://x.com)"),
    ("https://", "https://"),
    ("no links here", "no links here"),
])
def test_plain(cell, want):
    assert plain(cell) == want


def test_plain_is_shorter_than_the_url():
    """The width win is the whole reason plain() exists."""
    cell = "[docs](https://example.com/a/very/long/path/indeed)"
    assert len(plain(cell)) < len("https://example.com/a/very/long/path/indeed")


# --------------------------------------------------------------- linkify

def anchors(markup):
    return markup.count("<a href=")


@pytest.mark.parametrize("cell", [
    "[x](javascript:alert(1))",
    "[x](JAVASCRIPT:alert(1))",
    "[x](data:text/html,y)",
    "[x](vbscript:msgbox)",
    "[x](//evil.com)",
    "[label]()",
    "https://",
])
def test_linkify_emits_no_anchor(cell):
    assert anchors(linkify(cell)) == 0


def test_linkify_does_not_rescan_a_rejected_span():
    """A link labelled x pointing at y is worse than the raw text."""
    out = linkify("[x](javascript:https://y)")
    assert anchors(out) == 0
    assert "https://y" in out          # still visible, just not clickable


def test_linkify_escapes_ampersand_once():
    out = linkify("[docs](https://e.com/a?x=1&y=2)")
    assert 'href="https://e.com/a?x=1&amp;y=2"' in out
    assert "&amp;amp;" not in out


def test_linkify_escapes_plain_text():
    assert linkify("a & b < c") == "a &amp; b &lt; c"


def test_linkify_cannot_break_out_of_the_attribute():
    out = linkify('[x](https://a" onmouseover=alert(1) x=")')
    tag = out[out.index("<a "):out.index(">", out.index("<a ")) + 1]
    assert tag == ('<a href="https://a" title="https://a" target="_blank" '
                   'rel="noopener noreferrer">')
    # The rest of the input survives as text -- it is not censored -- but with
    # its quotes escaped, so it cannot start an attribute of its own.
    assert "&quot; onmouseover=alert(1) x=&quot;" in out
    assert '" onmouseover' not in out


def test_linkify_blocks_entity_smuggling():
    """An attribute value is entity-decoded before it is parsed as a URL."""
    out = linkify("[x](java&#9;script:alert(1))")
    assert anchors(out) == 0
    assert "&amp;#9;" in out           # decodes back to inert characters


def test_linkify_escapes_a_quote_in_the_label():
    assert "&quot;" in linkify('[a"b](https://x.com)')


@pytest.mark.parametrize("cell, href", [
    ("see https://x.com/a.", "https://x.com/a"),
    ("(see https://x.com/a)", "https://x.com/a"),
    ("<https://x.com/a>", "https://x.com/a"),
    ("https://en.wikipedia.org/wiki/Foo_(bar)",
     "https://en.wikipedia.org/wiki/Foo_(bar)"),
    ("mail mailto:a@b.com now", "mailto:a@b.com"),
])
def test_linkify_href(cell, href):
    assert f'href="{href}"' in linkify(cell)


def test_linkify_keeps_trailing_punctuation_outside_the_anchor():
    assert linkify("see https://x.com/a.").endswith("</a>.")


def test_linkify_carries_the_url_in_a_title():
    """textContent is the label now, so hover is what gives the URL back."""
    out = linkify("[docs](https://e.com/a)")
    assert 'title="https://e.com/a"' in out


def test_linkify_marks_links_safe_to_open():
    assert 'rel="noopener noreferrer"' in linkify("[d](https://e.com)")


# -------------------------------------------------------- wants_external

def shape(nrows, ncols):
    return [f"c{i}" for i in range(ncols)], [["x"] * ncols] * nrows


@pytest.mark.parametrize("nrows, ncols, want", [
    (EXTERNAL_ROWS - 1, EXTERNAL_COLS - 1, False),   # 9 x 4
    (EXTERNAL_ROWS, EXTERNAL_COLS - 1, True),        # 10 x 4 -- row rule
    (EXTERNAL_ROWS - 1, EXTERNAL_COLS, True),        # 9 x 5  -- column rule
    (EXTERNAL_ROWS, EXTERNAL_COLS, True),
    (2, 2, False),
])
def test_threshold_boundary(nrows, ncols, want):
    headers, rows = shape(nrows, ncols)
    assert wants_external(headers, rows, None) is want


@pytest.mark.parametrize("flag", [True, False])
def test_explicit_flag_wins_either_way(flag):
    for nrows, ncols in ((2, 2), (50, 9)):
        headers, rows = shape(nrows, ncols)
        assert wants_external(headers, rows, flag) is flag


# ------------------------------------------------------------ rich markup

def test_render_table_does_not_eat_square_brackets():
    """rich reads "[x]" as a style tag and drops it unless markup is off.

    The one rendering test here, because the failure is silent data loss in the
    exact syntax this feature tells the caller to use: "[x](https://e.com)"
    rendered as "(https://e.com)", label gone, no warning.
    """
    from table import render_table

    out = render_table(["A", "B"], [["[x](https://e.com)", "[FAILED]"]],
                       80, __import__("rich").box.HEAVY_HEAD, None, {})
    assert "[x](https://e.com)" in out
    assert "[FAILED]" in out


# ------------------------------------------------- regressions, both real

def _run(tmp_path, data, *flags):
    """Invoke table.py as a subprocess, the way a caller actually does."""
    import json as _json
    import subprocess
    fixture = tmp_path / "t.json"
    fixture.write_text(_json.dumps(data))
    script = os.path.join(os.path.dirname(__file__), "..", "scripts", "table.py")
    return subprocess.run([sys.executable, script, str(fixture), *flags],
                          capture_output=True, text=True)


def test_html_link_is_on_stdout(tmp_path):
    """It was briefly moved to stderr, and the external table stopped appearing.

    SKILL.md has the caller paste stdout, so a link on stderr only reaches the
    user if the agent happens to mention it. stdout is the delivery guarantee.
    """
    r = _run(tmp_path, {"columns": ["A", "B"], "rows": [["a", "b"]]}, "--html")
    assert "file://" in r.stdout
    assert "file://" not in r.stderr


def test_auto_threshold_link_is_also_on_stdout(tmp_path):
    rows = [[f"a{i}", f"b{i}"] for i in range(EXTERNAL_ROWS)]
    r = _run(tmp_path, {"columns": ["A", "B"], "rows": rows})
    assert "file://" in r.stdout


def test_no_link_below_threshold(tmp_path):
    r = _run(tmp_path, {"columns": ["A", "B"], "rows": [["a", "b"]]})
    assert "file://" not in r.stdout and "file://" not in r.stderr


def test_layout_is_decided_on_the_parsed_text_not_the_labels(tmp_path):
    """Sizing on shortened labels let a table squeeze into a width it can't use.

    Six columns of long-URL links: measured as parsed the table cannot fit 100
    columns and must turn on its side, but measured on the labels ("a", one
    character) it appears to fit easily. Before the fix this rendered as six
    columns shredded mid-word instead of a readable transpose.
    """
    cell = "[a](https://example.com/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa)"
    data = {"columns": [f"C{i}" for i in range(6)],
            "rows": [[cell] * 6, [cell] * 6]}
    r = _run(tmp_path, data, "--width", "100")
    assert "Field" in r.stdout, "expected the transpose layout, got:\n" + r.stdout
    # And the labels are still what gets rendered, not the raw markdown.
    assert "[a](" not in r.stdout


def test_rules_survive_a_link_bearing_table(tmp_path):
    """The reported symptom was 'inner borders gone'."""
    data = {"columns": ["Item", "Where", "Note"],
            "rows": [["R-001", "[docs](https://example.com/a)", "first"],
                     ["R-002", "https://example.com/b", "second"],
                     ["R-003", "plain text", "third"]]}
    r = _run(tmp_path, data, "--width", "100")
    assert r.stdout.count("├") == 2, r.stdout      # a rule between each row
    assert "┡" in r.stdout                          # and under the header
