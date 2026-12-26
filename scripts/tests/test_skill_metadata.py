"""Tests for scripts/build-skill-index.py (metadata parser and --check rules).

Run: py -3 -m pytest -q scripts/tests/test_skill_metadata.py
"""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "build-skill-index.py"
spec = importlib.util.spec_from_file_location("build_skill_index", str(SCRIPT))
bsi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsi)

BASE = {"layer": "L2", "app": "revit", "mode": "read", "consumes": "", "produces": "", "next": ""}


def meta_block(**over):
    m = dict(BASE)
    m.update(over)
    return "metadata:\n" + "".join('  %s: "%s"\n' % (k, v) for k, v in m.items())


def write_skill(root, name, meta=None, body="Body text.\n", extra=""):
    d = root / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    text = "---\nname: %s\ndescription: Skill %s.\n%s%s---\n\n%s" % (
        name, name, meta if meta is not None else meta_block(), extra, body)
    (d / "SKILL.md").write_bytes(text.encode("utf-8"))


def run_check(root, capsys):
    code = bsi.main(["--root", str(root), "--check"])
    return code, [l for l in capsys.readouterr().out.splitlines() if not l.startswith("wrote ")]


def build_all(root):
    assert bsi.main(["--root", str(root)]) == 0


@pytest.fixture
def repo(tmp_path):
    write_skill(tmp_path, "am-one", meta_block(produces="findings", next="am-two"))
    write_skill(tmp_path, "am-two", meta_block(consumes="findings"))
    build_all(tmp_path)
    return tmp_path


def test_parse_metadata_reads_block():
    text = "---\nname: x\ndescription: d\n" + meta_block(next="am-a am-b") + "other: 1\n---\nbody"
    m = bsi.parse_metadata(text)
    assert m["layer"] == "L2"
    assert m["next"] == "am-a am-b"
    assert m["consumes"] == ""
    assert "other" not in m


def test_parse_metadata_none_without_block():
    assert bsi.parse_metadata("---\nname: x\ndescription: d\n---\nbody") is None
    assert bsi.parse_metadata("no frontmatter") is None


def test_parse_metadata_crlf_and_keys_after_block():
    text = ("---\r\nname: x\r\ndescription: d\r\n" + meta_block().replace("\n", "\r\n")
            + "disable-model-invocation: true\r\n---\r\nbody")
    m = bsi.parse_metadata(text)
    assert m["app"] == "revit"
    assert "disable-model-invocation" not in m
    assert bsi.parse_frontmatter(text)["disable-model-invocation"] == "true"


def test_check_passes_on_valid_repo(repo, capsys):
    code, out = run_check(repo, capsys)
    assert code == 0
    assert out[0].startswith("OK")


def test_check_fails_when_index_stale(repo, capsys):
    (repo / bsi.INDEX).write_bytes(b"old\n")
    code, out = run_check(repo, capsys)
    assert code == 1
    assert any(l.startswith("STALE") and "skills-index.md" in l for l in out)


def test_check_fails_when_tree_stale(repo, capsys):
    (repo / bsi.TREE).write_bytes(b"old\n")
    code, out = run_check(repo, capsys)
    assert code == 1
    assert any(l.startswith("STALE") and "skill-family-tree.md" in l for l in out)


def test_check_fails_without_metadata(repo, capsys):
    write_skill(repo, "am-three", meta="")
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert out == ["am-three : no metadata block in skills/am-three/SKILL.md"]


@pytest.mark.parametrize("key,value", [("layer", "L9"), ("app", "word"), ("mode", "edit"),
                                       ("consumes", "findings bogus"), ("produces", "bogus")])
def test_check_fails_on_value_outside_allowed_set(repo, capsys, key, value):
    write_skill(repo, "am-three", meta_block(**{key: value}))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert any(l.startswith("am-three :") and "'%s'" % value.split()[-1] in l for l in out)


def test_check_fails_on_missing_field(repo, capsys):
    write_skill(repo, "am-three", meta='metadata:\n  layer: "L2"\n')
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert len([l for l in out if l.startswith("am-three : metadata has no")]) == 5


def test_check_fails_when_next_is_unknown(repo, capsys):
    write_skill(repo, "am-three", meta_block(next="am-ghost"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert out == ["am-three : next names 'am-ghost', which is not a skill"]


def test_check_fails_when_next_lists_itself(repo, capsys):
    write_skill(repo, "am-three", meta_block(next="am-three"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert out == ["am-three : next lists the skill itself"]


def test_check_fails_when_consumed_kind_has_no_producer(repo, capsys):
    write_skill(repo, "am-three", meta_block(consumes="tracker"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert out == ["am-three : consumes 'tracker' but no skill produces it"]


def test_check_write_mode_needs_gate_or_copies_rule(repo, capsys):
    write_skill(repo, "am-three", meta_block(mode="write"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert len(out) == 1 and out[0].startswith("am-three : mode is write")


@pytest.mark.parametrize("body", ["Send every change through am-safe-change.\n",
                                  "This skill edits copies only.\n",
                                  "Work on a copy of the file.\n"])
def test_check_write_mode_passes_with_gate_or_copy(repo, capsys, body):
    write_skill(repo, "am-three", meta_block(mode="write"), body=body)
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 0, out


def test_write_mode_word_copy_must_be_a_whole_word(repo, capsys):
    write_skill(repo, "am-three", meta_block(mode="write"), body="Copyright and copying notes.\n")
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1


def test_index_has_layer_and_app_columns(repo):
    text = (repo / bsi.INDEX).read_text(encoding="utf-8")
    assert "| Skill | Layer | App | What it does | Path |" in text
    assert "| `am-one` | L2 | revit | Skill am-one. | `skills/am-one/SKILL.md` |" in text


def test_tree_has_subgraphs_labelled_edge_and_table(repo):
    text = (repo / bsi.TREE).read_text(encoding="utf-8")
    assert "Do not edit by hand" in text
    assert "flowchart TB" in text
    for layer in ("L0", "L1", "L2", "L3", "L4"):
        assert "subgraph %s[" % layer in text
    assert "am_one -->|findings| am_two" in text
    assert "| `am-one` | L2 | revit | read | - | findings | am-two |" in text


def test_tree_edge_without_label_when_target_does_not_consume(tmp_path):
    write_skill(tmp_path, "am-one", meta_block(produces="findings", next="am-two"))
    write_skill(tmp_path, "am-two", meta_block())
    text = bsi.build_tree(bsi.find_skills(tmp_path))
    assert "am_one --> am_two" in text


def test_build_accepts_root_path_or_skill_list(repo):
    assert bsi.build(repo) == bsi.build(str(repo)) == bsi.build(bsi.find_skills(repo))


def test_every_producing_or_consuming_skill_has_handoff_files():
    live_root = Path(__file__).resolve().parents[2]
    skills = bsi.find_skills(live_root)
    checked = 0
    missing = []
    for s in skills:
        meta = s["meta"] or {}
        if not (bsi.words(meta.get("produces")) or bsi.words(meta.get("consumes"))):
            continue
        checked += 1
        skill_dir = (live_root / s["path"]).parent
        if not (skill_dir / "scripts" / "handoff.py").is_file():
            missing.append("%s: missing scripts/handoff.py" % s["name"])
        if not (skill_dir / "references" / "handoff.md").is_file():
            missing.append("%s: missing references/handoff.md" % s["name"])
    assert checked > 0
    assert missing == [], "\n".join(missing)


def test_app_may_name_two_hosts(repo, capsys):
    write_skill(repo, "am-three", meta_block(app="revit rhino"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 0, out


def test_check_names_the_app_word_outside_the_allowed_set(repo, capsys):
    write_skill(repo, "am-three", meta_block(app="revit cad"))
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert len(out) == 1 and out[0].startswith("am-three : app 'cad' is not one of")


def test_check_fails_when_apps_pages_differ_from_app(repo, capsys):
    write_skill(repo, "am-three", meta_block(app="revit rhino"))
    pages = repo / "skills" / "am-three" / "apps"
    pages.mkdir()
    (pages / "revit.md").write_bytes(b"Revit page.\n")
    build_all(repo)
    code, out = run_check(repo, capsys)
    assert code == 1
    assert out == ["am-three : apps/ has revit, metadata app says revit rhino"]


def test_check_reads_no_apps_pages_without_an_apps_folder(repo, capsys):
    write_skill(repo, "am-three", meta_block(app="revit rhino"))
    build_all(repo)
    assert bsi.find_skills(repo)[1]["name"] == "am-three"
    assert bsi.find_skills(repo)[1]["pages"] is None
    code, out = run_check(repo, capsys)
    assert code == 0, out
