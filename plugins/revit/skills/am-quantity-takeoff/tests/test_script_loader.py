"""SKILL.md loaders (issue #297): each loader runs the file with `inputs` and `result`, names a file
that exists, and the versioned scripts keep ASCII text, a SCRIPT_VERSION and the scriptVersion stamp.
VERSIONED lists the scripts that carry SCRIPT_VERSION. It comes from a scan of scripts/, not from a hand list."""
import re
import textwrap
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
DOCS = [SKILL / "SKILL.md"] + sorted((SKILL / "recipes").glob("*.md")) + sorted((SKILL / "apps").glob("*.md"))
def _versioned_scripts():
    found = []
    for p in sorted((SKILL / "scripts").rglob("*.py")):
        src = p.read_text(encoding="ascii", errors="replace")
        if re.search(r'^SCRIPT_VERSION = "[0-9-]+"\r?$', src, re.M):
            found.append(p.relative_to(SKILL / "scripts").as_posix())
    return found


VERSIONED = _versioned_scripts()
LOADER_MARK = 'exec(compile(src, p, "exec"), globals())'


def loader_blocks():
    found = []
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8")
        for block in re.findall(r"```python\r?\n(.*?)```", text, re.S):
            code = textwrap.dedent(block)
            if LOADER_MARK in code and 'r"<skill dir>' in code:
                found.append((doc, code))
    return found


def test_the_docs_have_a_loader():
    assert loader_blocks()


def test_each_loader_names_an_existing_file_or_a_placeholder():
    for doc, code in loader_blocks():
        name = re.search(r'r"<skill dir>.scripts.([^"]+)"', code).group(1).replace("\\", "/")
        if not name.startswith("<script>"):
            assert (SKILL / "scripts" / name).is_file(), (doc.name, name)


def test_each_loader_runs_the_file_with_inputs_and_result(tmp_path):
    fake = tmp_path / "fake_script.py"
    fake.write_text('result = {"mode": inputs["mode"], "doc": doc}\n', encoding="ascii")
    for doc_path, code in loader_blocks():
        stub = re.sub(r'r"<skill dir>[^"]*"', lambda m: 'r"%s"' % fake, code, count=1)
        namespace = {"inputs": {"mode": "read"}, "doc": "model"}
        exec(compile(stub, "<loader>", "exec"), namespace)
        assert namespace["result"] == {"mode": "read", "doc": "model"}, doc_path.name


def test_versioned_scripts_are_ascii_and_return_their_version():
    for name in VERSIONED:
        raw = (SKILL / "scripts" / name).read_bytes()
        raw.decode("ascii")
        assert b"coding" not in raw.splitlines()[0]
        src = raw.decode("ascii")
        assert re.search(r'^SCRIPT_VERSION = "[0-9-]+"\r?$', src, re.M), name
        assert 'result["scriptVersion"] = SCRIPT_VERSION' in src, name


def test_skill_doc_tells_the_agent_to_compare_the_version_when_scripts_are_versioned():
    if VERSIONED:
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        assert "scriptVersion" in text and "SCRIPT_VERSION" in text
