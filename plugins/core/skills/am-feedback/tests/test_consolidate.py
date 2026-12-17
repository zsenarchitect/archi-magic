# -*- coding: utf-8 -*-
"""Tests for "consolidate, do not duplicate" in the decision store.

Covers `retire`, `similar`, the near-duplicate check of `add`, `supersede
--keep-upstream` and the `similar_existing` lists of `distill_sessions.py
merge`. Uses only tmp_path and ARCHI_MAGIC_DECISIONS_DIR, never the real store.
All rules below are neutral examples.
"""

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
import distill_sessions as ds  # noqa: E402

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


def seed(*records):
    for r in records:
        d.append(d.file_for(r), r)
    return records


def run_main(capsys, *argv):
    code = d.main(list(argv))
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip() else None)


def add_args(rule, trigger="a task", scope="office", **extra):
    argv = ["add", "--scope", scope, "--rule", rule, "--trigger", trigger,
            "--evidence", "user said so", "--task", "t", "--confidence", "high"]
    for k, v in extra.items():
        argv += ["--" + k.replace("_", "-"), v]
    return argv


# Pairs of (new rule, new trigger, old rule, old trigger). The wording is
# neutral. Each pair holds the same rule in other words, or the same rule with
# fewer details in the old record, or one more detail in the new one.
DUPLICATES = [
    ("Show an HTML mockup first.", "new layout draft",
     "Build and get approval on a local mockup first.", "layout work before final"),
    ("Do not leave a last line with one word.", "text block layout",
     "Avoid a single-word last line in text blocks.", "laying out paragraphs"),
    ("Pantry counters should be 34 in high.", "pantry elevation",
     "Pantry counter height is 34 in, microwave cabinet 15 in off the floor, "
     "sink bowl 6 in deep.", "pantry counters"),
    ("Tag every door with its room number, placed outside the swing.", "door tags",
     "Tag every door with its room number.", "tagging doors"),
    ("Keep dimension strings on one side of the wall.", "dimensioning plans",
     "Place all dimension strings for a wall on the same side.", "dimension placement"),
    ("Use the sheet title as the bookmark name.", "PDF set compile",
     "Bookmarks in the PDF set take the sheet title as their name.", "compile a PDF set"),
    ("Name each section view after the room it cuts through.", "new section view",
     "Section views take the name of the room that they cut.", "naming section views"),
    ("Ask the user before deleting any element.", "delete step",
     "Always ask for approval before an element is deleted.", "deleting elements"),
]

UNRELATED = [
    ("Keep text notes in the title block font.", "text notes",
     "Set the toe kick height to match the base cabinets.", "cabinet change"),
    ("Tag every door with its room number.", "door tags",
     "Tag each wall type on the section view.", "wall tags"),
    ("Run the duplicate check before posting an issue.", "feedback post",
     "Run the dry run before changing the model.", "model change"),
    ("Show wall hatches in the finish plan at 50 percent gray.", "finish plan",
     "Send the weekly PDF set to the project lead on Friday.", "weekly issue"),
    ("Ask before deleting any element.", "delete step",
     "Ask before saving a new file.", "saving files"),
    ("Dimension to the face of the finish, not the structure.", "dimensioning",
     "Tag the door by room number.", "door tags"),
    ("Use the room name from the schedule for the tag.", "room tags",
     "Read the room schedule before changing finishes.", "finish change"),
    ("Check the sheet number before renumbering sheets.", "renumber sheets",
     "Check the family category before loading it.", "load family"),
    ("Place floor drains at the low point of each toilet room.", "floor drains",
     "Place corner guards at every outside wall corner.", "corner guards"),
    ("Keep the view template name short.", "naming view templates",
     "Keep the model file name short and without spaces.", "naming files"),
]


def score_of(new_rule, new_trigger, old_rule, old_trigger):
    old = rec(scope="general", rule=old_rule, trigger=old_trigger)
    hits = d.find_similar(new_rule, new_trigger, [old], minimum=0.0)
    return hits[0]["score"] if hits else 0.0


# ---------------------------------------------------------------- similarity

def test_threshold_separates_duplicate_and_unrelated_pairs():
    dup = [score_of(*p) for p in DUPLICATES]
    unrel = [score_of(*p) for p in UNRELATED]
    assert min(dup) >= d.SIMILAR_MIN, dup
    assert max(unrel) < d.SIMILAR_MIN, unrel
    # a margin on both sides, so that a small change of the word lists shows here
    assert min(dup) - d.SIMILAR_MIN >= 0.03
    assert d.SIMILAR_MIN - max(unrel) >= 0.04


@pytest.mark.parametrize("new_rule,new_trigger,old_rule,old_trigger", DUPLICATES)
def test_find_similar_finds_the_old_record(new_rule, new_trigger, old_rule, old_trigger):
    old = rec(scope="general", rule=old_rule, trigger=old_trigger)
    other = rec(scope="general", rule="Number the grid lines from left to right.",
                trigger="grids")
    hits = d.find_similar(new_rule, new_trigger, [other, old])
    assert [h["id"] for h in hits] == [old["id"]]
    assert hits[0]["score"] >= d.SIMILAR_MIN


@pytest.mark.parametrize("new_rule,new_trigger,old_rule,old_trigger", UNRELATED)
def test_find_similar_ignores_unrelated_records(new_rule, new_trigger, old_rule, old_trigger):
    old = rec(scope="general", rule=old_rule, trigger=old_trigger)
    assert d.find_similar(new_rule, new_trigger, [old]) == []


def test_find_similar_skips_inactive_records():
    a = rec(rule="Tag every door with its room number.")
    b = rec(rule="Tag every door with its room number.")
    c = rec(rule="Tag every door with its room number.")
    b["status"] = "retired"
    c["status"] = "superseded"
    hits = d.find_similar("Tag each door with the room number.", "tags", [a, b, c])
    assert [h["id"] for h in hits] == [a["id"]]


def test_find_similar_needs_two_shared_words():
    old = rec(rule="Dimension the grid.")
    assert d.find_similar("Dimension the stair.", "x", [old], minimum=0.0) == []


def test_find_similar_output_fields_and_order():
    older = rec(scope="general", rule="Tag every door with its room number.",
                created="2026-01-01T00:00:00Z")
    newer = rec(scope="project", project="Project A",
                rule="Tag every door with its room number.",
                created="2026-02-01T00:00:00Z")
    hits = d.find_similar("Tag every door with its room number.", "tags", [older, newer])
    assert [h["id"] for h in hits] == [newer["id"], older["id"]]  # equal score: newest first
    h = hits[0]
    assert set(h) == {"id", "score", "suggest", "scope", "project", "rule",
                      "trigger", "keys", "upstream", "created"}
    assert h["project"] == "Project A" and "evidence" not in h


def test_find_similar_suggests_keep_merge_or_review():
    old = rec(scope="general", rule="Tag every door with its room number.")
    # the old rule holds all words of the new rule
    same = d.find_similar("Tag every door.", "t", [old])  # only 2 words: tag, door
    assert same[0]["suggest"] == "keep-old"
    # the new rule adds words to the old rule
    more = d.find_similar(
        "Tag every door with its room number, placed outside the swing.", "t", [old])
    assert more[0]["suggest"] == "merge"
    # both have words that the other lacks
    mixed = d.find_similar("Tag each door with the room and fire rating.", "t", [old])
    assert mixed[0]["suggest"] == "review"


def test_find_similar_top_and_minimum():
    olds = [rec(scope="general", rule="Tag every door with its room number %d." % n,
                created="2026-01-0%dT00:00:00Z" % n) for n in range(1, 5)]
    assert len(d.find_similar("Tag every door with its room number.", "t", olds)) == 4
    assert len(d.find_similar("Tag every door with its room number.", "t", olds, top=2)) == 2
    assert d.find_similar("Tag every door with its room number.", "t", olds, minimum=1.01) == []


def test_find_similar_scope_and_project_filters():
    office = rec(scope="office", rule="Tag every door with its room number.")
    pa = rec(scope="project", project="Project A", rule="Tag every door with its room number.")
    pb = rec(scope="project", project="Project B", rule="Tag every door with its room number.")
    new = "Tag every door with its room number."
    assert len(d.find_similar(new, "t", [office, pa, pb])) == 3
    got = d.find_similar(new, "t", [office, pa, pb], project="Project A")
    assert sorted(h["id"] for h in got) == sorted([office["id"], pa["id"]])
    got = d.find_similar(new, "t", [office, pa, pb], scope="project")
    assert sorted(h["id"] for h in got) == sorted([pa["id"], pb["id"]])


def test_similar_words_stems_and_drops_filler():
    # plural, -ing, -ed and a last -e do not make a different word
    assert d.similar_words("lines") == d.similar_words("line")
    assert d.similar_words("Numbering") == d.similar_words("number")
    assert d.similar_words("named") == d.similar_words("naming") == d.similar_words("name")
    assert d.similar_words("tagging") == d.similar_words("tags") == d.similar_words("tag")
    assert d.similar_words("installed") == d.similar_words("install")
    assert d.similar_words("mockups") == d.similar_words("mockup")
    # a hyphen splits a word; filler and negations are dropped; numbers stay
    assert len(d.similar_words("single-word")) == 2
    assert d.similar_words("Do not avoid the AND for it") == []
    assert d.similar_words("34 in") == ["34"]
    assert d.similar_words("") == [] and d.similar_words(None) == []


def test_similar_words_cjk_bigrams():
    old = rec(scope="general", rule=u"每张图纸的标题必须与图纸编号一致", trigger=u"图纸命名")
    hits = d.find_similar(u"图纸标题必须与图纸编号保持一致", u"图纸命名", [old])
    assert [h["id"] for h in hits] == [old["id"]]
    assert d.find_similar(u"橱柜踢脚线高度统一", u"橱柜", [old]) == []


# ---------------------------------------------------------------- similar CLI

def test_similar_cli_reads_all_store_files(capsys):
    o = rec(scope="office", rule="Tag every door with its room number.")
    pa = rec(scope="project", project="Project A", rule="Tag each door with the room number.")
    pb = rec(scope="project", project="Project B", rule="Check the fire rating of every door.",
             trigger="fire doors")
    seed(o, pa, pb)
    code, out = run_main(capsys, "similar", "--rule", "Tag every door with its room number.")
    assert code == 0
    assert sorted(h["id"] for h in out) == sorted([o["id"], pa["id"]])
    assert all("evidence" not in h for h in out)
    code, out = run_main(capsys, "similar", "--rule", "Tag every door with its room number.",
                         "--project", "Project B")
    assert [h["id"] for h in out] == [o["id"]]
    code, out = run_main(capsys, "similar", "--rule", "Tag every door with its room number.",
                         "--scope", "project")
    assert [h["id"] for h in out] == [pa["id"]]
    code, out = run_main(capsys, "similar", "--rule", "Tag every door with its room number.",
                         "--min", "0.99", "--top", "1")
    assert code == 0 and [h["id"] for h in out] == [o["id"]]


def test_similar_cli_empty_store_and_bad_input(capsys, store):
    code, out = run_main(capsys, "similar", "--rule", "Anything at all here.")
    assert code == 0 and out == []
    assert not os.path.exists(str(store))
    assert d.main(["similar", "--rule", "  "]) == 2
    assert d.main(["similar", "--rule", "x y z", "--top", "0"]) == 2
    assert d.main(["similar", "--rule", "x y z", "--min", "2"]) == 2
    capsys.readouterr()


# ---------------------------------------------------------------- retire

def test_retire_keeps_the_record(store):
    a = rec(rule="Old rule about door tags.")
    b = rec(rule="Other rule about grids.", keys={"task": "grids"})
    seed(a, b)
    out = d.retire(a["id"])
    assert out["status"] == "retired" and "replaced_by" not in out
    recs = d.load(d.office_file())
    assert [r["id"] for r in recs] == [a["id"], b["id"]]  # nothing deleted, order kept
    assert [r["status"] for r in recs] == ["retired", "active"]
    assert recs[0]["rule"] == a["rule"] and recs[0]["evidence"] == a["evidence"]
    assert [n for n in os.listdir(str(store)) if n.endswith(".tmp")] == []


def test_retire_into_stores_the_replacement_across_files(store):
    old = rec(scope="project", project="Project A", rule="Old project rule.")
    new = rec(scope="office", rule="Best-of-both office rule.")
    seed(old, new)
    out = d.retire(old["id"][:6], into=new["id"][:8])  # id prefixes work
    assert out["replaced_by"] == new["id"]
    d.validate(out)  # the new field is valid
    assert d.load(d.project_file("Project A"))[0]["replaced_by"] == new["id"]
    assert d.load(d.office_file())[0]["status"] == "active"


def test_retire_rejects_bad_targets(store):
    a = rec(rule="Rule a about tags.")
    b = rec(rule="Rule b about grids.", keys={"task": "grids"})
    c = rec(rule="Rule c about hatches.", keys={"task": "hatches"})
    c["status"] = "superseded"
    seed(a, b, c)
    with pytest.raises(d.DecisionError):
        d.retire(a["id"], into=a["id"])  # itself
    with pytest.raises(d.DecisionError):
        d.retire(a["id"], into=c["id"])  # not active
    with pytest.raises(d.DecisionError):
        d.retire(a["id"], into="nothere")
    with pytest.raises(d.DecisionError):
        d.retire("nothere")
    d.retire(b["id"])
    with pytest.raises(d.DecisionError):
        d.retire(b["id"])  # already retired
    with pytest.raises(d.DecisionError):
        d.retire(a["id"], into=b["id"])  # target is retired
    assert [r["status"] for r in d.load(d.office_file())] == ["active", "retired", "superseded"]


def test_retire_cli(capsys):
    a = rec(rule="Old rule about door tags.")
    b = rec(rule="New rule about door tags.")
    seed(a, b)
    code, out = run_main(capsys, "retire", a["id"], "--into", b["id"])
    assert code == 0 and out["status"] == "retired" and out["replaced_by"] == b["id"]
    code, out = run_main(capsys, "list", "--status", "retired")
    assert [r["id"] for r in out] == [a["id"]]
    code, out = run_main(capsys, "retire", a["id"])
    assert code == 2 and "not active" in out["error"]
    assert d.main(["retire"]) == 2


def test_validate_replaced_by():
    r = rec()
    r["status"] = "retired"
    r["replaced_by"] = "abc123def456"
    d.validate(r)
    r["replaced_by"] = ""
    with pytest.raises(d.DecisionError):
        d.validate(r)
    r["replaced_by"] = 5
    with pytest.raises(d.DecisionError):
        d.validate(r)
    r["status"] = "active"
    r["replaced_by"] = "abc123def456"
    with pytest.raises(d.DecisionError) as e:
        d.validate(r)
    assert "retired" in str(e.value)
    del r["replaced_by"]
    d.validate(r)  # old records have no such field


def test_retired_record_is_invisible_to_match_stale_public_and_upstream_check(
        tmp_path, capsys):
    skills = tmp_path / "skills"
    (skills / "am-one").mkdir(parents=True)
    (skills / "am-one" / "SKILL.md").write_text("Tag every door with its room number.",
                                                encoding="utf-8")
    old = rec(scope="general", rule="Tag every door with its room number.",
              keys={"category": "Doors"}, created="2026-01-01T00:00:00Z")
    keep = rec(scope="general", rule="Number the grid lines from left to right.",
               keys={"category": "Grids"}, created="2026-01-01T00:00:00Z")
    seed(old, keep)
    code, out = run_main(capsys, "match", "--category", "Doors")
    assert [r["id"] for r in out] == [old["id"]]
    run_main(capsys, "retire", old["id"], "--into", keep["id"])
    code, out = run_main(capsys, "match", "--category", "Doors")
    assert out == []
    code, out = run_main(capsys, "stale", "--days", "0")
    assert [r["id"] for r in out] == [keep["id"]]
    code, out = run_main(capsys, "public")
    assert [r["id"] for r in out] == [keep["id"]]
    code, out = run_main(capsys, "public", "--new-only")
    assert [r["id"] for r in out] == [keep["id"]]
    code, out = run_main(capsys, "upstream-check", "--skills", str(skills))
    assert [r["id"] for r in out] == [keep["id"]]
    # list shows both; the status filter finds the retired one
    code, out = run_main(capsys, "list")
    assert sorted(r["id"] for r in out) == sorted([old["id"], keep["id"]])
    # a retired record is not a similar hit
    code, out = run_main(capsys, "similar", "--rule", "Tag every door with its room number.")
    assert out == []


def test_old_records_without_new_fields_still_work(capsys):
    r = rec(scope="general", rule="Tag every door with its room number.")
    old = dict(r)
    del old["upstream"]  # records of the first store version
    d.append(d.office_file(), old)
    code, out = run_main(capsys, "list")
    assert code == 0 and len(out) == 1
    code, out = run_main(capsys, "similar", "--rule", "Tag each door with the room number.")
    assert code == 0 and [h["id"] for h in out] == [old["id"]] and out[0]["upstream"] is None
    code, out = run_main(capsys, "retire", old["id"])
    assert code == 0


# ---------------------------------------------------------------- supersede

def test_supersede_keep_upstream_copies_the_covered_mark(capsys):
    old = rec(scope="general", rule="Tag every door with its room number.",
              upstream="am-markup-intake")
    seed(old)
    new = d.supersede(old["id"], "Tag every door with its room number, outside the swing.",
                      keep_upstream=True)
    assert new["upstream"] == "am-markup-intake" and new["supersedes"] == old["id"]
    old2 = rec(scope="general", rule="Number the grid lines.", keys={"task": "grids"},
               upstream="#12")
    seed(old2)
    new2 = d.supersede(old2["id"], "Number the grid lines from left to right.")
    assert new2["upstream"] is None  # default: the covered mark is not copied
    code, out = run_main(capsys, "public", "--new-only")
    assert [r["id"] for r in out] == [new2["id"]]


def test_supersede_cli_keep_upstream(capsys):
    old = rec(scope="general", upstream="am-one")
    seed(old)
    code, out = run_main(capsys, "supersede", old["id"], "--rule",
                         "Use one toe kick height in every run.", "--keep-upstream")
    assert code == 0 and out["upstream"] == "am-one"


# ---------------------------------------------------------------- add

def test_add_refuses_a_near_duplicate_and_names_the_old_record(capsys, store):
    old = rec(scope="general", rule="Tag every door with its room number.",
              trigger="tagging doors")
    seed(old)
    before = io.open(d.office_file(), encoding="utf-8").read()
    code, out = run_main(capsys, *add_args(
        "Tag each door with the room number, outside the swing.", "door tags",
        scope="general"))
    assert code == 3
    assert "near-duplicate" in out["error"] and old["id"] in out["error"]
    assert "--allow-duplicate" in out["error"] and "supersede" in out["error"]
    assert [h["id"] for h in out["similar"]] == [old["id"]]
    assert out["similar"][0]["score"] >= d.SIMILAR_MIN
    assert io.open(d.office_file(), encoding="utf-8").read() == before  # nothing saved


def test_add_allow_duplicate_saves(capsys):
    old = rec(scope="general", rule="Tag every door with its room number.")
    seed(old)
    code, out = run_main(capsys, *(add_args(
        "Tag each door with the room number, outside the swing.", "door tags",
        scope="general") + ["--allow-duplicate"]))
    assert code == 0 and out["status"] == "active"
    assert len(d.load(d.office_file())) == 2


def test_add_saves_an_unrelated_rule_without_a_flag(capsys):
    seed(rec(scope="general", rule="Tag every door with its room number."))
    code, out = run_main(capsys, *add_args("Number the grid lines from left to right.",
                                           "grids", scope="general"))
    assert code == 0 and len(d.load(d.office_file())) == 2


def test_add_checks_every_project_file_and_the_office_file(capsys, store):
    pa = rec(scope="project", project="Project A", rule="Tag every door with its room number.")
    seed(pa)
    # an office candidate against a rule in a project file
    code, out = run_main(capsys, *add_args("Tag each door with the room number.", "tags"))
    assert code == 3 and [h["id"] for h in out["similar"]] == [pa["id"]]
    # a rule for another project against a rule in the project A file
    code, out = run_main(capsys, *add_args("Tag each door with the room number.", "tags",
                                           scope="project", project="Project B"))
    assert code == 3 and out["similar"][0]["project"] == "Project A"
    assert not os.path.exists(d.project_file("Project B"))


def test_add_ignores_retired_and_superseded_records(capsys):
    a = rec(rule="Tag every door with its room number.")
    b = rec(rule="Tag every door with its room number.", keys={"task": "x"})
    seed(a, b)
    d.retire(a["id"])
    d.supersede(b["id"], "Grid lines run left to right.")
    code, out = run_main(capsys, *add_args("Tag each door with the room number.", "tags"))
    assert code == 0 and out["status"] == "active"


def test_add_first_record_in_a_new_store(capsys, store):
    code, out = run_main(capsys, *add_args("Number the grid lines from left to right.", "grids"))
    assert code == 0 and os.path.isfile(d.office_file())


def test_add_stops_on_a_broken_store_file(capsys, store):
    os.makedirs(str(store))
    with io.open(os.path.join(str(store), "project-x-12345678.jsonl"), "w",
                 encoding="utf-8") as fh:
        fh.write(u"{not json\n")
    code, out = run_main(capsys, *add_args("Number the grid lines.", "grids"))
    assert code == 2 and "not valid JSON" in out["error"]
    assert not os.path.exists(d.office_file())


def test_add_subprocess_exit_code(store):
    env = dict(os.environ)
    env[d.ENV_DIR] = str(store)
    env["PYTHONIOENCODING"] = "utf-8"
    old = rec(scope="general", rule="Tag every door with its room number.")
    seed(old)
    argv = [sys.executable, "-I", SCRIPT] + add_args(
        "Tag each door with the room number.", "tags", scope="general")
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert p.returncode == 3, p.stderr
    assert old["id"] in json.loads(p.stdout.decode("utf-8"))["error"]
    p = subprocess.run(argv + ["--allow-duplicate"], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, env=env)
    assert p.returncode == 0, p.stderr


# ---------------------------------------------------------------- distill merge

def snapshot(folder):
    out = {}
    for name in os.listdir(folder):
        with io.open(os.path.join(folder, name), "rb") as fh:
            out[name] = fh.read()
    return out


def cand(**over):
    c = {"scope": "general", "rule": "Show an HTML mockup first.", "trigger": "new layout draft",
         "evidence": "user said so", "keys": {"task": "mockup"}, "confidence": "medium",
         "source": "folder-a_11111111", "note": ""}
    c.update(over)
    return c


def write_outputs(tmp_path, *batches):
    out = tmp_path / "work"
    out.mkdir()
    plan = {"batches": []}
    for n, items in enumerate(batches, 1):
        label = "%02d" % n
        path = out / ("out-%s.json" % label)
        path.write_text(json.dumps(items), encoding="utf-8")
        plan["batches"].append({"batch": label, "output": str(path)})
    (out / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return out


def test_merge_lists_similar_old_records_from_every_store_file(tmp_path, capsys):
    store = str(tmp_path / "store")
    o = d.make_record("general", "Build and get approval on a local mockup first.",
                      "layout work before final", "e", "high", keys={"task": "mockup"})
    p = d.make_record("project", "Tag every door with its room number.", "tagging doors", "e",
                      "high", keys={"category": "Doors"}, project="Project A")
    retired = d.make_record("general", "Name each section view after its room.", "views", "e",
                            "high", keys={"category": "Views"})
    retired["status"] = "retired"
    unrelated = d.make_record("general", "Number the grid lines from left to right.", "grids",
                              "e", "high", keys={"task": "grids"})
    d.append(d.office_file(store), o)
    d.append(d.office_file(store), retired)
    d.append(d.office_file(store), unrelated)
    d.append(d.project_file("Project A", store), p)
    files_before = snapshot(store)
    work = write_outputs(tmp_path, [
        cand(),
        cand(rule="Tag each door with the room number.", trigger="tags",
             keys={"category": "Doors"}),
        cand(rule="Name each section view after the room it cuts through.", trigger="views",
             keys={"category": "Views"}),
        cand(rule="Dimension to the face of the finish.", trigger="dimensioning",
             keys={"task": "dims"}),
    ])
    assert ds.main(["merge", "--out", str(work), "--store", store]) == 0
    res = json.load(io.open(str(work / "candidates.json"), encoding="utf-8"))
    assert len(res["candidates"]) == 4
    assert res["dropped_duplicates"] == 0 and res["dropped_existing"] == 0
    got = dict((s["candidate"], s) for s in res["similar_existing"])
    assert sorted(got) == [0, 1]  # candidate 2 only matches a retired record; 3 matches none
    assert [h["id"] for h in got[0]["old"]] == [o["id"]]
    assert got[0]["old"][0]["score"] >= d.SIMILAR_MIN
    assert got[0]["rule"] == res["candidates"][0]["rule"]
    assert [h["id"] for h in got[1]["old"]] == [p["id"]]
    assert got[1]["old"][0]["project"] == "Project A"
    assert all("evidence" not in h for s in got.values() for h in s["old"])
    # the store is only read
    assert snapshot(store) == files_before
    text = capsys.readouterr().out
    assert "Similar to old records: 2" in text


def test_merge_lists_similar_candidates_of_the_same_run(tmp_path, capsys):
    work = write_outputs(
        tmp_path,
        [cand(), cand(rule="Number the grid lines from left to right.", trigger="grids",
                      keys={"task": "grids"})],
        [cand(rule="Build and get approval on a local mockup first.",
              trigger="layout work before final")])
    assert ds.main(["merge", "--out", str(work), "--store", str(tmp_path / "none")]) == 0
    res = json.load(io.open(str(work / "candidates.json"), encoding="utf-8"))
    assert len(res["candidates"]) == 3
    assert res["similar_existing"] == []
    assert len(res["similar_candidates"]) == 1
    pair = res["similar_candidates"][0]
    assert pair["candidates"] == [0, 2] and pair["score"] >= d.SIMILAR_MIN
    assert "Similar candidates: 1" in capsys.readouterr().out


def test_merge_without_similar_records_writes_empty_lists(tmp_path):
    work = write_outputs(tmp_path, [cand()])
    assert ds.main(["merge", "--out", str(work), "--store", str(tmp_path / "none")]) == 0
    res = json.load(io.open(str(work / "candidates.json"), encoding="utf-8"))
    assert res["similar_existing"] == [] and res["similar_candidates"] == []
    assert len(res["candidates"]) == 1
