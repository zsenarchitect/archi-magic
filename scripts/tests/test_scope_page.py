"""The scope page (shared/thinking/scope.md): no app word, and its examples agree with scope_of."""
import pathlib
import re
import sys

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


def test_examples_agree_with_scope_of():
    rows = examples()
    assert {scope for _, scope in rows} == {"every", "group", "one"}
    wrong = [(text, scope, scope_of(text)[0]) for text, scope in rows if scope_of(text)[0] != scope]
    assert not wrong, wrong
