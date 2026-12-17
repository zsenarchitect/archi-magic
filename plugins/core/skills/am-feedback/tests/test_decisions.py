# -*- coding: utf-8 -*-
"""Tests for decisions.py (issue #431). Uses only tmp_path, never the real store."""

import datetime
import io
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)

import decisions as d  # noqa: E402

SCRIPT = os.path.join(SCRIPTS, "decisions.py")


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    folder = tmp_path / "store"
    monkeypatch.setenv(d.ENV_DIR, str(folder))
    return folder


def rec(**over):
    args = dict(scope="office", rule="Use one toe kick height.",
                trigger="cabinet change", evidence="user edited two examples",
                confidence="medium", keys={"category": "Casework"})
    args.update(over)
    return d.make_record(**args)


def run_main(capsys, *argv):
    code = d.main(list(argv))
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else None)


# ---- paths

def test_store_dir_env(store):
    assert d.store_dir() == str(store)


def test_store_dir_default_windows_or_linux(monkeypatch, tmp_path):
    monkeypatch.delenv(d.ENV_DIR)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    got = d.store_dir()
    if os.name == "nt":
        assert got == os.path.join(str(tmp_path / "lad"), "archi-magic", "decisions")
    else:
        assert got.endswith(os.path.join(".local", "share", "archi-magic", "decisions"))


def test_slug_rules():
    assert d.slug("  Project A / Tower #2 ") == "project-a-tower-2"
    assert len(d.slug("x" * 100)) == 60


def test_project_files_never_collide(store):
    a = d.project_file("Project A")
    b = d.project_file("Project-A")
    c = d.project_file("project a")
    assert len({a, b, c}) == 3
    assert os.path.basename(a).startswith("project-project-a-")
    assert a.endswith(".jsonl")
    assert os.path.dirname(a) == str(store)


def test_project_file_non_ascii_title():
    p = d.project_file(u"北京")
    assert os.path.basename(p).startswith("project-")
    assert p != d.project_file(u"上海")


# ---- validation

def test_record_has_all_fields():
    r = rec()
    assert len(r["id"]) == 12
    assert r["status"] == "active" and r["supersedes"] is None
    assert r["last_used"] is None and r["project"] is None


def test_missing_keys_rejected():
    with pytest.raises(d.DecisionError) as e:
        rec(keys={})
    assert "key" in str(e.value)


def test_blank_keys_rejected():
    with pytest.raises(d.DecisionError):
        rec(keys={"category": "  ", "family": None})


def test_project_on_non_project_scope_rejected():
    with pytest.raises(d.DecisionError) as e:
        rec(scope="office", project="Project A")
    assert "project" in str(e.value)


def test_project_scope_needs_project():
    with pytest.raises(d.DecisionError):
        rec(scope="project")
    assert rec(scope="project", project="Project A")["project"] == "Project A"


def test_code_needs_clause():
    with pytest.raises(d.DecisionError) as e:
        rec(scope="code", rule="Use the clearance rule.")
    assert "clause" in str(e.value)


@pytest.mark.parametrize("rule", [
    "Door clear width is 34 in.", "Use 915 mm here.", "Set it to 34\".",
    "Counter at 3'.", "Reach 48 inches.", "Use 4 ft.",
])
def test_code_rule_with_value_rejected(rule):
    with pytest.raises(d.DecisionError) as e:
        rec(scope="code", rule=rule, clause="Clause 404")
    assert "value" in str(e.value)


def test_code_rule_without_value_ok():
    r = rec(scope="code", rule="Check the door clearance rule.",
            clause="Clause 404", keys={"category": "Doors"})
    assert r["clause"] == "Clause 404"
    # a unit word inside another word is not a value
    rec(scope="code", rule="Reach range applies to the minimum.", clause="C",
        keys={"task": "x"})


def test_bad_scope_and_confidence():
    with pytest.raises(d.DecisionError):
        rec(scope="world")
    with pytest.raises(d.DecisionError):
        rec(confidence="sure")


# ---- files

def test_utf8_round_trip(store):
    r = rec(rule=u"橱柜高度 stays unified — café",
            evidence=u"用户手动修改")
    path = d.office_file()
    d.append(path, r)
    raw = io.open(path, "rb").read()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert u"橱柜".encode("utf-8") in raw  # not escaped
    assert d.load(path)[0]["rule"] == r["rule"]


def test_load_missing_file_is_empty(store):
    assert d.load(d.office_file()) == []


def test_bad_json_line_rejected(store):
    os.makedirs(str(store))
    with io.open(d.office_file(), "w", encoding="utf-8") as fh:
        fh.write(u"{not json\n")
    with pytest.raises(d.DecisionError):
        d.load(d.office_file())


# ---- match

def seed(store_records):
    for r in store_records:
        d.append(d.file_for(r), r)


def test_match_rules_and_order():
    r1 = rec(rule="one key", keys={"category": "Casework"}, created="2026-01-01T00:00:00Z")
    r2 = rec(rule="two keys", keys={"category": "casework", "family": "Base"},
             created="2026-01-02T00:00:00Z")
    r3 = rec(rule="newer one key", keys={"category": "Casework"},
             created="2026-03-01T00:00:00Z")
    r4 = rec(rule="other family", keys={"category": "Casework", "family": "Wall"})
    r5 = rec(rule="needs a parameter", keys={"parameter": "Height"})
    got = d.match([r1, r2, r3, r4, r5], {"category": "CASEWORK", "family": "base"})
    assert [r["rule"] for r in got] == ["two keys", "newer one key", "one key"]


def test_match_needs_shared_key_and_skips_inactive():
    r1 = rec(keys={"category": "Casework"})
    r2 = rec(keys={"category": "Casework"})
    r2["status"] = "superseded"
    assert d.match([r1, r2], {"family": "Base"}) == []
    assert d.match([r1, r2], {}) == []
    assert d.match([r1, r2], {"category": "casework"}) == [r1]


def test_match_ignores_keys_only_the_record_has():
    # Found in a live run: the caller knew category, family and parameter,
    # but not the free-text task of the saved record.
    r1 = rec(keys={"category": "Detail Items", "family": "Door",
                   "parameter": "Door_Height", "task": "base cabinet height"})
    r2 = rec(keys={"category": "Detail Items", "parameter": "Door_Height",
                   "task": "dry run side effects"})
    r3 = rec(keys={"category": "Detail Items", "family": "Window"})
    got = d.match([r1, r2, r3], {"category": "detail items", "family": "door",
                                 "parameter": "door_height"})
    assert got == [r1, r2]


def test_match_reads_office_and_project_only(store):
    seed([rec(rule="office rule"),
          rec(scope="project", project="Project A", rule="a rule"),
          rec(scope="project", project="Project B", rule="b rule")])
    got = d.match(d.load_scope("Project A"), {"category": "Casework"})
    assert sorted(r["rule"] for r in got) == ["a rule", "office rule"]
    got = d.match(d.load_scope(None), {"category": "Casework"})
    assert [r["rule"] for r in got] == ["office rule"]


# ---- supersede, touch, stale

def test_supersede_keeps_history(store):
    old = rec(scope="project", project="Project A")
    seed([old])
    new = d.supersede(old["id"], "New rule.", now="2026-05-05T00:00:00Z")
    recs = d.load(d.project_file("Project A"))
    assert len(recs) == 2
    assert recs[0]["status"] == "superseded"
    assert recs[1]["id"] == new["id"] and recs[1]["status"] == "active"
    assert recs[1]["supersedes"] == old["id"]
    assert recs[1]["project"] == "Project A"
    assert recs[1]["keys"] == old["keys"] and recs[1]["scope"] == "project"
    with pytest.raises(d.DecisionError):
        d.supersede(old["id"], "Again.")


def test_supersede_unknown_id(store):
    with pytest.raises(d.DecisionError):
        d.supersede("deadbeef0000", "x")


def test_supersede_code_still_checks_value(store):
    old = rec(scope="code", rule="Check the rule.", clause="C1")
    seed([old])
    with pytest.raises(d.DecisionError):
        d.supersede(old["id"], "Use 36 in.")


def test_touch_sets_last_used_and_leaves_no_temp(store):
    r = rec()
    seed([r, rec(rule="other", keys={"family": "X"})])
    out = d.touch(r["id"], now="2026-06-01T10:00:00Z")
    assert out["last_used"] == "2026-06-01T10:00:00Z"
    recs = d.load(d.office_file())
    assert recs[0]["last_used"] == "2026-06-01T10:00:00Z"
    assert recs[1]["last_used"] is None
    assert [n for n in os.listdir(str(store)) if n.endswith(".tmp")] == []


def test_stale_uses_last_used_or_created():
    now = datetime.datetime(2026, 12, 1)
    a = rec(created="2026-01-01T00:00:00Z")
    b = rec(created="2026-01-01T00:00:00Z", rule="used")
    b["last_used"] = "2026-11-25T00:00:00Z"
    c = rec(created="2026-11-30T00:00:00Z", rule="new")
    e = rec(created="2026-01-01T00:00:00Z", rule="old but retired")
    e["status"] = "retired"
    got = d.stale([a, b, c, e], 30, now=now)
    assert [r["rule"] for r in got] == [a["rule"]]


# ---- public view

def test_public_view_drops_office_and_project_and_strips_fields():
    g = rec(scope="general", rule="Show where examples disagree.")
    c = rec(scope="code", rule="Check the rule.", clause="C1")
    o = rec(scope="office", rule="office only")
    p = rec(scope="project", project="Project A", rule="project only")
    sup = rec(scope="general", rule="old general")
    sup["status"] = "superseded"
    view = d.public_view([g, c, o, p, sup])
    assert [r["rule"] for r in view] == [g["rule"], c["rule"]]
    for r in view:
        assert "project" not in r and "evidence" not in r
    assert view[1]["clause"] == "C1"
    assert "evidence" in g  # the source record is not changed


def test_public_cli_never_reads_project_files(store, capsys):
    seed([rec(scope="project", project="Project A", rule="secret project rule")])
    seed([rec(scope="general", rule="open rule", evidence="private words")])
    code, out = run_main(capsys, "public")
    assert code == 0
    assert [r["rule"] for r in out] == ["open rule"]
    assert "private words" not in json.dumps(out)


# ---- CLI

def test_cli_add_list_match_flow(store, capsys):
    code, r = run_main(capsys, "add", "--scope", "project", "--project", "Project A",
                       "--rule", "Unify toe kick.", "--trigger", "cabinets",
                       "--evidence", "two examples", "--category", "Casework",
                       "--confidence", "high")
    assert code == 0 and r["status"] == "active"
    code, out = run_main(capsys, "list", "--project", "Project A")
    assert code == 0 and len(out) == 1
    code, out = run_main(capsys, "list", "--project", "Project A", "--status", "retired")
    assert out == []
    code, out = run_main(capsys, "match", "--project", "Project A", "--category", "casework")
    assert [x["id"] for x in out] == [r["id"]]
    code, out = run_main(capsys, "match", "--category", "casework")
    assert out == []  # no project given: project file is not read
    code, t = run_main(capsys, "touch", r["id"])
    assert code == 0 and t["last_used"]
    code, s = run_main(capsys, "supersede", r["id"], "--rule", "Different.")
    assert code == 0 and s["supersedes"] == r["id"]
    code, out = run_main(capsys, "stale", "--days", "0")
    assert code == 0 and isinstance(out, list)


def test_cli_bad_input_exit_2(store, capsys):
    code, out = d.main(["add", "--scope", "code", "--rule", "x", "--trigger", "t",
                        "--evidence", "e", "--category", "c",
                        "--confidence", "low"]), capsys.readouterr().out
    assert code == 2 and "clause" in json.loads(out)["error"]
    assert d.main(["add", "--scope", "office", "--rule", "x", "--trigger", "t",
                   "--evidence", "e", "--confidence", "low"]) == 2  # no key
    assert d.main(["match"]) == 2
    assert d.main(["touch", "nothere"]) == 2
    assert d.main(["supersede", "nothere", "--rule", "x"]) == 2
    assert d.main(["stale", "--days", "-1"]) == 2
    assert d.main(["nonsense"]) == 2
    assert d.main([]) == 2
    capsys.readouterr()
    assert not os.path.exists(str(store))  # nothing was written


def test_cli_subprocess_utf8(store, tmp_path):
    env = dict(os.environ)
    env[d.ENV_DIR] = str(store)
    env["PYTHONIOENCODING"] = "utf-8"
    rule = u"橱柜 stays unified"
    p = subprocess.run(
        [sys.executable, "-I", SCRIPT, "add", "--scope", "office", "--rule", rule,
         "--trigger", "t", "--evidence", u"手动", "--task", "cabinets",
         "--confidence", "low"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout.decode("utf-8"))["rule"] == rule
    p = subprocess.run([sys.executable, "-I", SCRIPT, "add", "--scope", "bad"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert p.returncode == 2


# ---------------------------------------------------------------- upstream (bulk distill)

def add_general(rule, **over):
    r = rec(scope="general", rule=rule, **over)
    d.append(d.office_file(), r)
    return r


def test_upstream_defaults_to_none_and_old_records_still_work(capsys):
    r = rec(scope="general")
    assert r["upstream"] is None
    old = dict(r)
    del old["upstream"]
    d.validate(old)
    d.append(d.office_file(), old)
    code, out = run_main(capsys, "covered", old["id"], "--upstream", "am-safe-change")
    assert code == 0 and out["upstream"] == "am-safe-change"
    code, out = run_main(capsys, "public")
    assert out[0]["upstream"] == "am-safe-change"


def test_make_record_takes_upstream():
    assert rec(scope="general", upstream="#12")["upstream"] == "#12"


def test_covered_unknown_id_is_an_error(capsys):
    code, out = run_main(capsys, "covered", "nope", "--upstream", "x")
    assert code == 2 and "no record" in out["error"]


def test_covered_rewrites_only_that_record(capsys):
    a = add_general("Rule one is here.")
    b = add_general("Rule two is here.")
    run_main(capsys, "covered", a["id"], "--upstream", "am-markup-intake")
    recs = d.load(d.office_file())
    assert [r["upstream"] for r in recs] == ["am-markup-intake", None]


def test_public_new_only_skips_covered(capsys):
    a = add_general("Rule one is here.")
    add_general("Rule two is here.")
    run_main(capsys, "covered", a["id"], "--upstream", "#5")
    code, out = run_main(capsys, "public")
    assert len(out) == 2
    code, out = run_main(capsys, "public", "--new-only")
    assert [r["rule"] for r in out] == ["Rule two is here."]


def test_upstream_check_scores_skill_files(tmp_path, capsys):
    skills = tmp_path / "skills"
    (skills / "am-one").mkdir(parents=True)
    (skills / "am-two" / "recipes").mkdir(parents=True)
    (skills / "am-one" / "SKILL.md").write_text(
        "Number the sheets. Check every sheet number before renumbering.", encoding="utf-8")
    (skills / "am-two" / "recipes" / "x.md").write_text("Only sheets here.", encoding="utf-8")
    (skills / "am-two" / "notes.txt").write_text("sheets renumbering number", encoding="utf-8")
    a = add_general("Always check sheet number before renumbering sheets.")
    b = add_general("Covered rule about renumbering.")
    run_main(capsys, "covered", b["id"], "--upstream", "am-one")
    code, out = run_main(capsys, "upstream-check", "--skills", str(skills))
    assert code == 0 and len(out) == 1 and out[0]["id"] == a["id"]
    top = out[0]["top"]
    assert top[0]["file"] == "am-one/SKILL.md"
    # "sheets" is in both .md files (weight 0); the 4 other words only in am-one (weight ln 2 each).
    assert top[0]["score"] == round(4 * 0.693147, 2)
    assert top[0]["matched"] == ["check", "number", "renumbering", "sheet", "sheets"]
    assert top[1]["file"] == "am-two/recipes/x.md" and top[1]["score"] == 0
    code, out = run_main(capsys, "upstream-check", "--skills", str(skills), "--top", "1")
    assert len(out[0]["top"]) == 1


def test_upstream_check_bad_folder(tmp_path, capsys):
    code, out = run_main(capsys, "upstream-check", "--skills", str(tmp_path / "none"))
    assert code == 2 and "not found" in out["error"]


# ---------------------------------------------------------------- kind: heuristic

def test_kind_defaults_to_rule_and_old_records_still_work():
    r = rec()
    assert r["kind"] == "rule"
    assert r["concern"] is None and r["resolution_criteria"] is None
    # a record saved before `kind` existed has none of the three fields
    old = dict(r)
    del old["kind"]
    del old["concern"]
    del old["resolution_criteria"]
    d.validate(old)  # must not raise: missing kind reads back as "rule"


def test_heuristic_needs_concern_and_resolution_criteria():
    with pytest.raises(d.DecisionError) as e:
        rec(kind="heuristic")
    msg = str(e.value)
    assert "concern is required" in msg
    assert "resolution_criteria is required" in msg
    r = rec(kind="heuristic", concern="Why it matters.",
            resolution_criteria="Done when the gap closes.")
    assert r["kind"] == "heuristic"


def test_concern_and_resolution_criteria_forbidden_on_a_rule():
    with pytest.raises(d.DecisionError) as e:
        rec(concern="Should not be here.")
    assert "concern is allowed only for kind heuristic" in str(e.value)
    with pytest.raises(d.DecisionError) as e:
        rec(resolution_criteria="Should not be here.")
    assert "resolution_criteria is allowed only for kind heuristic" in str(e.value)


def test_bad_kind_rejected():
    with pytest.raises(d.DecisionError):
        rec(kind="opinion")


def test_heuristic_text_length_capped():
    long_text = "x" * (d.HEURISTIC_TEXT_MAX + 1)
    with pytest.raises(d.DecisionError) as e:
        rec(kind="heuristic", concern=long_text, resolution_criteria="short")
    assert "concern must be" in str(e.value)
    with pytest.raises(d.DecisionError) as e:
        rec(kind="heuristic", concern="short", resolution_criteria=long_text)
    assert "resolution_criteria must be" in str(e.value)


def test_heuristic_resolution_criteria_code_scope_still_checks_value():
    with pytest.raises(d.DecisionError) as e:
        rec(scope="code", clause="C1", kind="heuristic",
            concern="Why it matters.",
            resolution_criteria="Resolved at 36 in.")
    assert "value" in str(e.value)
    # no value: fine
    rec(scope="code", clause="C1", kind="heuristic",
        concern="Why it matters.", resolution_criteria="Resolved once flush.")


def test_supersede_carries_heuristic_fields(store):
    old = rec(kind="heuristic", concern="Why it matters.",
             resolution_criteria="Done when flush.")
    seed([old])
    new = d.supersede(old["id"], "Better wording.")
    assert new["kind"] == "heuristic"
    assert new["concern"] == "Why it matters."
    assert new["resolution_criteria"] == "Done when flush."


def test_public_view_strips_concern_keeps_resolution_criteria():
    g = rec(scope="general", rule="A heuristic rule.", kind="heuristic",
            concern="Private narrative detail.",
            resolution_criteria="Done when the gap closes.")
    view = d.public_view([g])
    assert len(view) == 1
    assert "concern" not in view[0]
    assert view[0]["resolution_criteria"] == "Done when the gap closes."
    assert "concern" in g  # the source record is not changed


def test_cli_add_heuristic_and_kind_filter(store, capsys):
    code, r = run_main(capsys, "add", "--scope", "office", "--rule", "Rule A.",
                       "--trigger", "t", "--evidence", "e", "--task", "x",
                       "--confidence", "low")
    assert code == 0 and r["kind"] == "rule"
    code, h = run_main(capsys, "add", "--scope", "office", "--rule", "Rule B.",
                       "--trigger", "t2", "--evidence", "e2", "--task", "y",
                       "--confidence", "low", "--kind", "heuristic",
                       "--concern", "Why it matters.",
                       "--resolution-criteria", "Done when resolved.")
    assert code == 0 and h["kind"] == "heuristic"
    code, out = run_main(capsys, "list", "--kind", "heuristic")
    assert [x["id"] for x in out] == [h["id"]]
    code, out = run_main(capsys, "list", "--kind", "rule")
    assert [x["id"] for x in out] == [r["id"]]
    code, out = run_main(capsys, "match", "--task", "x", "--kind", "rule")
    assert [x["id"] for x in out] == [r["id"]]
    code, out = run_main(capsys, "match", "--task", "x", "--kind", "heuristic")
    assert out == []
