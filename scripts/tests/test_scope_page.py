"""The scope page (shared/thinking/scope.md): no app word, and its examples agree with scope_of."""
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "shared" / "thinking" / "scope.md"
HEADER = "| Words in the markup | Scope | Asked set |"
APP_WORDS = re.compile(r"\b(revit|rhino|blocks?|family|families|types?|layers?|instancedefinitions?)\b", re.I)

sys.path.insert(0, str(ROOT / "plugins" / "core" / "skills" / "am-markup-intake" / "scripts"))
from consolidate import scope_of  # noqa: E402


def examples():
    """(example, scope) for each quoted example in the scope table."""
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    found = []
    for line in lines[lines.index(HEADER) + 2:]:
        if not line.startswith("|"):
            break
        words, scope = [cell.strip() for cell in line.strip("|").split("|")][:2]
        quoted = re.findall(r'"([^"]+)"', words)
        assert quoted, line
        found.extend((example, scope.strip("`")) for example in quoted)
    return found


def test_page_exists():
    assert PAGE.is_file()


def test_no_app_word():
    assert not APP_WORDS.findall(PAGE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("phrase", [
    "Signs when the markup has no scope word",
    "Look for these words first.",
    'In "match the typical detail" it is the name of a drawing',
    "at each location that the typical drawing stands for",
    "Use the first row that fits.",
    "Do not ask about the scope again.",
    "through a property that the markup does not name",
    "Words that only point to an object give no scope",
    "marked places only",
    "Which 4 places do you mean?",
    "also name the places",
])
def test_page_sentences(phrase):
    assert phrase in PAGE.read_text(encoding="utf-8")


@pytest.mark.parametrize("example", ["match the typical detail", "make this wider", "align the two doors with each other"])
def test_examples_with_no_scope(example):
    assert '"%s"' % example in PAGE.read_text(encoding="utf-8")
    assert scope_of(example) == ("", "")
    assert scope_of(example.capitalize()) == ("", "")


def test_examples_agree_with_scope_of():
    rows = examples()
    assert {scope for _, scope in rows} == {"every", "group", "one"}
    wrong = [(text, scope, scope_of(text)[0]) for text, scope in rows if scope_of(text)[0] != scope]
    assert not wrong, wrong
