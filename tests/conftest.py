"""Shared fixtures.

Every test that runs table.py as a subprocess gets CLAUDE_TABLE_DIR pointed at
a temp directory: the default is ~/claude-tables, and a test suite has no
business writing into the user's home or pruning files there.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts"))


@pytest.fixture
def table_env(tmp_path):
    env = dict(os.environ)
    env["CLAUDE_TABLE_DIR"] = str(tmp_path / "tables")
    return env
