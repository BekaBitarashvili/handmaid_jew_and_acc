"""Django's {# #} comments are single-line only: a multi-line one renders as visible text."""

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


@pytest.mark.parametrize(
    "path", sorted(TEMPLATES.rglob("*.html")), ids=lambda p: p.relative_to(TEMPLATES).as_posix()
)
def test_no_multiline_hash_comments(path):
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(r"\{#(.*?)#\}|\{#", text, re.S):
        assert "\n" not in match.group(0) and match.group(0).endswith("#}"), (
            f"{path.name}: multi-line {{# #}} comment (use {{% comment %}}) near "
            f"{match.group(0)[:60]!r}"
        )
