"""Static checks for am-sketchup-scripting. No SketchUp and no Ruby are needed.

Run with pytest (as CI does). Ruby is not executed: these tests only read the text.
"""

import re
from pathlib import Path

SKILL = Path(__file__).parents[1]
RUBY = SKILL / "scripts" / "ruby"


def code_lines(path):
    """Ruby code without comment lines and without trailing comments."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    lines = []
    for line in text.splitlines():
        stripped = re.sub(r"\s#.*$", "", line)
        if stripped.strip().startswith("#"):
            continue
        lines.append(stripped)
    return "\n".join(lines)


def test_inventory_has_no_save_call():
    code = code_lines(RUBY / "inventory.rb")
    assert not re.search(r"\bsave(_copy)?\b", code), "inventory.rb must never save"
    assert "export(" not in code
    assert "write_image" not in code


def test_export_never_saves_the_model():
    code = code_lines(RUBY / "export.rb")
    assert not re.search(r"\bsave(_copy)?\b", code), "export.rb must never save"


def test_quit_only_when_the_helper_asks():
    for name in ("inventory.rb", "export.rb"):
        code = code_lines(RUBY / name)
        assert "Sketchup.quit" in code
        assert "AM_SKP_QUIT" in code
        assert code.index("AM_SKP_QUIT") < code.index("Sketchup.quit")


def test_ruby_files_are_ascii():
    for path in RUBY.glob("*.rb"):
        path.read_bytes().decode("ascii")


def test_ps1_is_ascii_and_has_no_comma_array_return():
    path = SKILL / "scripts" / "skp-run.ps1"
    text = path.read_bytes().decode("ascii")
    assert "return ," not in text


def test_skill_has_not_verified_banner():
    with open(SKILL / "SKILL.md", encoding="utf-8") as handle:
        head = "".join(handle.readlines()[:30])
    assert "Not verified on a live SketchUp" in head
