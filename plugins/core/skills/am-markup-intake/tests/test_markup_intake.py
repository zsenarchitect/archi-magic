# -*- coding: utf-8 -*-
"""Tests for pdf_annots.py and consolidate.py on the synthetic fixture set.

Run either way:
    python plugins/core/skills/am-markup-intake/tests/test_markup_intake.py
    python -m pytest plugins/core/skills/am-markup-intake/tests -q
Mutation check (each mutation must turn the suite RED):
    python plugins/core/skills/am-markup-intake/tests/mutate.py
"""
import copy
import itertools
import json
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
FIX = os.path.join(HERE, "fixtures")
sys.path.insert(0, SCRIPTS)

import consolidate as C  # noqa: E402
import pdf_annots as P  # noqa: E402

PDF = os.path.join(FIX, "review-set.pdf")
VISUAL = os.path.join(FIX, "visual-records.json")
MODEL = os.path.join(FIX, "snowdon-model-index.json")

CHECKS = [0]


def check(cond, msg):
    CHECKS[0] += 1
    assert cond, msg


def eq(got, want, msg):
    CHECKS[0] += 1
    assert got == want, "%s\n  got:  %r\n  want: %r" % (msg, got, want)


# ------------------------------------------------------------------ pdf_annots
EXPECTED_ANNOTS = [
    # (id, page, markupType, author, text, textSource, inReplyTo, color)
    ("fx-a1", 1, "cloud", "J. Rivera", "Revise door 105A swing to open out.", "contents", "", "#ff0000"),
    ("fx-a2", 1, "callout", "J. Rivera", "Widen corridor to 6'-0\" clear.", "contents", "", "#0000ff"),
    ("fx-a3", 1, "text box", "M. Chen", "Keep corridor at 5'-0\" clear per lease plan.", "rich text", "", "#0000ff"),
    ("fx-a4", 1, "strike-out", "M. Chen", "Delete note 4. Covered by spec.", "contents", "", "#ff0000"),
    ("fx-a5", 1, "note", "M. Chen", "Agreed. Check the hardware set too.", "contents", "fx-a1", "#ffff00"),
    ("fx-a6", 1, "text box", "J. Rivera", "Add dimension string to grid 3.", "contents", "", "#0000ff"),
    ("fx-b1", 2, "text box", "J. Rivera", "Confirm room name for 202: Live/Work Unit or Studio Unit?", "contents", "", "#0000ff"),
    ("fx-b2", 2, "cloud", "J. Rivera", "Verify door swing at Room 205.", "contents", "", "#ff0000"),
    ("fx-b3", 2, "text box", "J. Rivera", "Add dimension string to grid 3.", "contents", "", "#0000ff"),
]


def annot_tuples(res):
    return [(a["id"], a["page"], a["markupType"], a["author"], a["text"], a["textSource"],
             a["inReplyTo"], a["color"]) for a in res["annotations"]]


def test_pdf_annots_pypdf():
    res = P.extract(PDF, "pypdf")
    check(res is not None, "pypdf backend must be importable for this test")
    eq(annot_tuples(res), EXPECTED_ANNOTS, "pypdf annotations (popup skipped, reply linked)")
    eq(res["pageCount"], 2, "page count")
    eq([p["sheetCandidates"] for p in res["pages"]], [["A101", "A601"], ["A102"]], "sheet hints")
    eq(res["annotations"][0]["rect"], [0.2451, 0.4545, 0.2941, 0.5051], "cloud rect, top-left frame")
    eq(res["annotations"][0]["date"], "2026-10-15T09:30:00-04:00", "ISO date")


def test_pdf_annots_backend_parity():
    if P.pick_backend("pymupdf") is None:
        print("  SKIP parity: PyMuPDF not installed")
        return
    a, b = P.extract(PDF, "pypdf"), P.extract(PDF, "pymupdf")
    a.pop("backend")
    b.pop("backend")
    eq(b, a, "PyMuPDF and pypdf give the same records")


def test_pdf_annots_no_library_exit_3():
    code = ("import sys,runpy;sys.modules['pymupdf']=None;sys.modules['fitz']=None;"
            "sys.modules['pypdf']=None;sys.argv=['pdf_annots.py',%r];"
            "runpy.run_path(%r,run_name='__main__')" % (PDF, os.path.join(SCRIPTS, "pdf_annots.py")))
    p = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    eq(p.returncode, 3, "exit 3 when no PDF library")
    check(b"NO-PDF-LIBRARY" in p.stdout, "clear message when no PDF library")


def test_pdf_annots_check_flag():
    script = os.path.join(SCRIPTS, "pdf_annots.py")
    p = subprocess.run([sys.executable, script, "--check"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    eq(p.returncode, 0, "--check exits 0 when a library is usable")
    code = ("import sys,runpy;sys.modules['pymupdf']=None;sys.modules['fitz']=None;"
            "sys.modules['pypdf']=None;sys.argv=['pdf_annots.py','--check'];"
            "runpy.run_path(%r,run_name='__main__')" % script)
    p = subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    eq(p.returncode, 3, "--check exits 3 when no library")
    check(b"ISOLATED-MODE" not in p.stdout, "no isolated-mode hint in a normal run")


def test_isolated_hint_unit(tmp_path):
    """Issue #254: -I hides --user packages. The hint names the cause only when it applies."""
    eq(P.isolated_hint(no_user_site=False, user_site=str(tmp_path)), "", "no hint without -I or -s")
    eq(P.isolated_hint(no_user_site=True, user_site=str(tmp_path)), "", "no hint when no PDF library is there")
    eq(P.isolated_hint(no_user_site=True, user_site=str(tmp_path / "missing")), "", "no hint for a missing folder")
    (tmp_path / "pypdf").mkdir()
    hint = P.isolated_hint(no_user_site=True, user_site=str(tmp_path))
    check(hint.startswith("ISOLATED-MODE: pypdf is installed"), "hint names the package: %r" % hint)
    check(str(tmp_path) in hint and "without -I" in hint, "hint names the folder and the fix")


def test_check_names_isolated_mode_end_to_end(tmp_path):
    """Run --check with a real -s flag and a per-user folder (PYTHONUSERBASE) that holds pypdf.
    The libraries are blocked in sys.modules, so the run is the same on every test host."""
    env = dict(os.environ, PYTHONUSERBASE=str(tmp_path))
    q = subprocess.run([sys.executable, "-s", "-c", "import site;print(site.getusersitepackages())"],
                       stdout=subprocess.PIPE, env=env, universal_newlines=True)
    user_site = q.stdout.strip()
    os.makedirs(os.path.join(user_site, "pypdf"))
    code = ("import sys,runpy;sys.modules['pymupdf']=None;sys.modules['fitz']=None;"
            "sys.modules['pypdf']=None;sys.argv=['pdf_annots.py','--check'];"
            "runpy.run_path(%r,run_name='__main__')" % os.path.join(SCRIPTS, "pdf_annots.py"))
    p = subprocess.run([sys.executable, "-s", "-c", code], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env=env, universal_newlines=True)
    eq(p.returncode, 3, "--check exits 3 when no library is visible")
    check("NO-PDF-LIBRARY" in p.stdout and "ISOLATED-MODE: pypdf" in p.stdout,
          "--check names isolated mode as the cause: %r" % p.stdout)


def test_consolidate_cli_wildcard_and_unicode_pipe():
    tmp = os.path.join(HERE, "_cli_tmp")
    os.makedirs(tmp)
    try:
        rec = {"kind": "markup-records", "records": [
            {"id": "u1", "sourceFile": "x.png", "page": 1, "sheet": "A101",
             "text": "Ramp slope %s 1:12 %s check, %s comment" % (chr(0x2265), chr(0x2192), chr(0x5F20)),
             "confidence": "low"}]}
        with open(os.path.join(tmp, "records-1.json"), "w", encoding="utf-8") as fh:
            json.dump(rec, fh, ensure_ascii=False)
        out = os.path.join(tmp, "tracker.json")
        env = dict(os.environ)
        env.pop("PYTHONIOENCODING", None)
        env.pop("PYTHONUTF8", None)
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "consolidate.py"),
                            os.path.join(tmp, "records-*.json"), os.path.join(tmp, "annots-*.json"),
                            "--out", out], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        eq(p.returncode, 0, "CLI exit 0 (stderr: %r)" % p.stderr[-300:])
        check(b"WARN: no file matches" in p.stderr, "unmatched wildcard warns")
        with open(out, encoding="utf-8") as fh:
            t = json.load(fh)
        eq(t["items"][0]["text"], rec["records"][0]["text"], "non-ASCII text kept verbatim in the file")
    finally:
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)


def test_norm_rect_rotation():
    box = [0, 0, 200, 100]
    r = [10, 70, 30, 90]  # near the top left of the unrotated page
    eq(P.norm_rect(r, box, 0), [0.05, 0.1, 0.15, 0.3], "rotate 0")
    eq(P.norm_rect(r, box, 180), [0.85, 0.7, 0.95, 0.9], "rotate 180")
    eq(P.norm_rect(r, box, 90), [0.7, 0.05, 0.9, 0.15], "rotate 90 (top left goes to top right)")
    eq(P.norm_rect(r, box, 270), [0.1, 0.85, 0.3, 0.95], "rotate 270")


def test_rich_text_and_classify():
    eq(P.strip_rich_text("<body><p>A &amp; B</p><p>C</p></body>"), "A & B\nC", "rich text strip")
    eq(P.classify("Square", "", "C", False), "cloud", "Bluebeam rectangle cloud")
    eq(P.classify("Polygon", "", "", False), "polygon", "plain polygon is not a cloud")
    eq(P.classify("FreeText", "", "", True), "callout", "callout line makes a callout")


# ------------------------------------------------------------------ consolidate
def tracker(model=True):
    annots = P.extract(PDF, "pypdf")
    recs = C.annots_to_records(annots)
    with open(VISUAL, encoding="utf-8") as fh:
        vis = json.load(fh)
    tmp = os.path.join(HERE, "_annots.tmp.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(annots, fh)
    try:
        records = C.load_records([tmp, VISUAL])
    finally:
        os.remove(tmp)
    check(len(records) == len(recs) + len(vis["records"]), "all records loaded")
    return C.consolidate(records, C.load_model(MODEL) if model else None), records


def test_consolidate_items():
    t, _ = tracker()
    got = [(it["n"], it["sheet"], it["text"], it["kind"], it["priority"], it["sources"])
           for it in t["items"]]
    want = [
        (1, "A101", "Widen corridor to 6'-0\" clear.", "change", "high", ["review-set.pdf p.1"]),
        (2, "A101", "Keep corridor at 5'-0\" clear per lease plan.", "change", "high", ["review-set.pdf p.1"]),
        (3, "A101", "ADD FE CABINET\nSEE 7/A503", "change", "high", ["review-set.pdf p.1"]),
        (4, "A101", "Revise door 105A swing to open out.", "change", "medium", ["review-set.pdf p.1"]),
        (5, "A101", "Delete note 4. Covered by spec.", "change", "medium", ["review-set.pdf p.1"]),
        (6, "A101", "Add dimension string to grid 3.", "change", "medium", ["review-set.pdf p.1"]),
        (7, "A102", "Confirm room name for 202: Live/Work Unit or Studio Unit?", "question", "medium",
         ["review-set.pdf p.2"]),
        (8, "A102", "Verify door swing at Room 205.", "question", "medium",
         ["review-set.pdf p.2", "photo-a102.png p.1"]),
        (9, "A102", "Add dimension string to grid 3.", "change", "medium", ["review-set.pdf p.2"]),
        (10, "A102", "FYI - owner OK w/ carpet", "fyi", "low", ["photo-a102.png p.1"]),
    ]
    eq(got, want, "tracker items")


def test_dedupe_merges_repeat_and_keeps_verbatim():
    t, records = tracker()
    by_n = dict((it["n"], it) for it in t["items"])
    eq(by_n[8]["memberIds"], ["fx-b2", "v-png-1"], "PDF p.2 comment and PNG note merge")
    eq(by_n[8]["textVariants"], ["Verify door swing at Rm 205"], "PNG wording kept verbatim")
    eq(by_n[4]["memberIds"], ["fx-a1", "v-p1-2"], "visual cloud merges with its annotation by region")
    eq(by_n[5]["memberIds"], ["fx-a4", "v-p1-3"], "visual strike-out merges by matchesAnnotation")
    eq([by_n[6]["memberIds"], by_n[9]["memberIds"]], [["fx-a6"], ["fx-b3"]],
       "same words on two different sheets stay two items")
    eq(t["counts"]["duplicatesMerged"], 3, "three duplicates merged")
    texts = set()
    for it in t["items"]:
        texts.add(it["text"])
        texts.update(it["textVariants"])
    for r in records:
        if r.get("text") and not r.get("inReplyTo"):
            check(r["text"] in texts, "verbatim text kept byte-identical: %r" % r["text"])
    eq(by_n[4]["replies"], [{"author": "M. Chen", "text": "Agreed. Check the hardware set too.", "id": "fx-a5"}],
       "reply attached to its parent, not a new item")


def test_conflict_flagged():
    t, _ = tracker()
    eq(t["conflicts"], [{"a": 1, "b": 2, "reason": "different values for corridor (6'-0\" vs 5'-0\")"}],
       "the two corridor comments conflict")
    eq(t["counts"]["conflicts"], 1, "one conflict")
    by_n = dict((it["n"], it) for it in t["items"])
    eq([by_n[1]["next"], by_n[2]["next"]], ["Decide between reviewers first"] * 2, "conflict next step")


def test_conflict_target_value_and_same_author():
    base = {"sourceFile": "x.pdf", "page": 1, "sheet": "A101", "kind": "change"}
    recs = [dict(base, id="1", text="Door 105A width", target="door 105A width", value="36in", author="A"),
            dict(base, id="2", text="Door 105A width please", target="Door 105A width", value="42in", author="B"),
            dict(base, id="3", text="Widen corridor to 6'-0\"", author="A", page=2),
            dict(base, id="4", text="Keep corridor at 5'-0\"", author="A", page=2)]
    t = C.consolidate(recs)
    eq(len(t["conflicts"]), 1, "target/value conflict found; same author is not a conflict")
    eq(t["conflicts"][0]["reason"], "same target 'door 105A width', different values", "reason text")


def test_next_steps_and_model_check():
    t, _ = tracker()
    by_n = dict((it["n"], it) for it in t["items"])
    eq([by_n[n]["next"] for n in (3, 4, 5, 6, 7, 10)],
       ["Model change -> am-safe-change", "Model change -> am-safe-change",
        "Drawing edit (notes, dimensions, details)", "Drawing edit (notes, dimensions, details)",
        "Answer the reviewer", "No action. Keep as a note"], "next steps")
    eq(by_n[8]["next"], C.CHECK_IN_MODEL, "a question naming Room 205 is checked in the model first")
    eq(t["unmatched"], [{"n": 3, "sheet": "A101", "missing": ["detail 7/A503: sheet A503 not in model"]}],
       "unmatched model references")
    eq(by_n[8]["modelCheck"], "Sheet A102 found (Second Floor Plan); Room 205 Live/Work Unit; Door 205A",
       "sheet, room and door matched in the Snowdon model")


def test_question_check_in_model_vs_pure_question():
    base = {"sourceFile": "q.pdf", "sheet": "A201", "kind": "question", "author": "R"}
    recs = [dict(base, id="q1", page=1, text="Why was this option chosen?"),
            dict(base, id="q2", page=2, text="Verify spacing at grid 3."),
            dict(base, id="q3", page=3, text="Is door 105A rated?"),
            dict(base, id="q4", page=4, text="Is sheet A503 in the issue set?"),
            dict(base, id="q5", page=5, text="Confirm detail 7/A503 matches spec."),
            dict(base, id="q6", page=6, text="Verify beam size at grid 3.", discipline="Structural")]
    t = C.consolidate(recs)
    by_id = dict((it["memberIds"][0], it["next"]) for it in t["items"])
    eq([by_id.get(r["id"]) for r in recs],
       ["Answer the reviewer", C.CHECK_IN_MODEL, C.CHECK_IN_MODEL, C.CHECK_IN_MODEL, C.CHECK_IN_MODEL,
        "RFI to Structural consultant"], "check-in-model only for questions that name a model thing")
    eq(C.model_refs({"text": "Why?", "sheet": "A201"}), [], "the item's own sheet field is not a model reference")


def test_model_index_unescape():
    m = C.load_model(MODEL)
    names = dict((s["number"], s["name"]) for s in m["sheets"])
    eq(names.get("K101"), "Caf" + chr(0xE9) + " Kitchen", "IronPython ASCII escape reversed")


def test_schedules_and_csv():
    t, _ = tracker()
    s = C.schedules_json(t)
    eq(s["kind"], "schedules", "renderer kind")
    eq([x["name"] for x in s["schedules"]], ["Action tracker", "Conflicts", "Low confidence", "Not found in model"],
       "schedule names")
    eq([len(x["rows"]) for x in s["schedules"]], [10, 1, 1, 1], "row counts")
    for x in s["schedules"]:
        check(all(len(r) == len(x["columns"]) and all(isinstance(c, str) for c in r) for r in x["rows"]),
              "every cell is a string and rows match columns: %s" % x["name"])
    row3 = s["schedules"][0]["rows"][2]
    eq(row3[4], "[interpretation] Add a fire extinguisher (FE) cabinet in Room 106. See detail 7 on sheet A503.",
       "interpretation is labelled as such")


def test_no_model_no_unmatched_key():
    t, _ = tracker(model=False)
    check("unmatched" not in t, "without --model there is no unmatched list")


def test_flattened_pdf_live_model_recipe_in_skill():
    with open(os.path.join(HERE, "..", "SKILL.md"), encoding="utf-8") as fh:
        text = fh.read()
    section = text.index("## Flattened PDF: map leader tips to the live model")
    assert text.index("## Flattened PDF: find marks by color") < section
    assert section < text.index("## Section marks on plans")
    for phrase in ("leader tip", "check element and the error in inches",
                   "page, sheet, text, pen mark, done flag, "
                   "live-check result, evidence",
                   "BoundingBoxIntersectsFilter",
                   "does not return tags, text notes or dimensions",
                   "sheet-to-view table"):
        assert phrase in text, phrase


# ------------------------------------------------------------------ scope words
def test_scope_words():
    eq(C.scope_of("Make fin deeper, TYP.")[0], "every", "TYP.")
    eq(C.scope_of("Align all heads U.N.O.")[0], "every", "U.N.O.")
    eq(C.scope_of("Typ. at level 3")[0], "group", "typ. at level")
    eq(C.scope_of("All bays on the north side")[0], "group", "all on side")
    eq(C.scope_of("Widen at this location only")[0], "one", "this location only")
    eq(C.scope_of("Verify this dimension"), ("", ""), "no scope")


def test_scope_words_real_markup_text():
    for text, want in [
            ("TYP", ("every", "TYP")), ("Deepen fin (typ)", ("every", "typ")),
            ("Typical.", ("every", "Typical")), ("typ @ all levels", ("group", "typ @ all levels")),
            ("Align heads UNO", ("every", "UNO")), ("Align heads U.N.O", ("every", "U.N.O")),
            ("Align heads U.O.N.", ("every", "U.O.N.")),
            ("Unless otherwise noted", ("every", "Unless otherwise noted")),
            ("Unless noted otherwise", ("every", "Unless noted otherwise")),
            ("Paint all doors", ("every", "all doors")),
            ("Paint all exterior doors", ("every", "all exterior doors")),
            ("Seal every window", ("every", "every window")),
            ("Use this finish throughout", ("every", "throughout")),
            ("Widen this window only", ("one", "this window only")),
            ("Widen only this bay", ("one", "only this bay")),
            ("Widen at this location only", ("one", "at this location only")),
            ("Widen here only", ("one", "here only")), ("Only here", ("one", "Only here")),
            ("Widen only at grid 3", ("one", "only at grid 3")),
            ("Not typ.", ("one", "Not typ.")), ("Non-typical bay", ("one", "Non-typical")),
            ("Typ. level 3", ("group", "Typ. level 3")),
            ("Typical on the east facade", ("group", "Typical on the east facade")),
            ("Add sill at every door at grid B", ("group", "every door at grid B"))]:
        eq(C.scope_of(text), want, text)


def test_scope_near_misses():
    for text in ("Change wall type", "As typed in the schedule", "A stereotypical lobby",
                 "Atypical bay", "Unofficial copy", "Ask Bruno", "Overall dimensions",
                 "Use all-glass doors", "Match all glass", "Small doors", "Only one hinge shown",
                 "Verify this location", "Move the door here", "Prototype unit"):
        eq(C.scope_of(text), ("", ""), text)


def scoped(*texts, **kw):
    """Records on one sheet and place, one for each text. kw: authors, one for each text."""
    authors = kw.get("authors") or ["A"] * len(texts)
    recs = [{"id": "s%d" % i, "sourceFile": "s%d.pdf" % i, "page": 1, "sheet": "A101",
             "location": "Room 106", "text": t, "kind": "change", "author": a}
            for i, (t, a) in enumerate(zip(texts, authors))]
    t = C.consolidate(recs)
    for reason in (r for it in t["items"] for r in it["conflictReason"] if r.startswith("different scope (")):
        left, right = reason[len("different scope ("):-1].split(" / ")
        check(left != right, "two equal quotes: %r" % reason)
    return t


EVERY = "Make bay wider, typ."
ONE = "Make bay wider, this bay only"
PLAIN = "Make bay wider"
SCOPE_REASONS = ("different scope (typ. / this bay only)",
                 "different scope (this bay only / typ.)")


def two_items_in_conflict(t, msg):
    eq(len(t["items"]), 2, msg + ": items")
    eq(len(t["conflicts"]), 1, msg + ": one conflict")
    check(t["conflicts"][0]["reason"] in SCOPE_REASONS, msg + ": %r" % t["conflicts"])
    check(all(it["conflictWith"] for it in t["items"]), msg + ": on both")


def test_the_reason_quotes_the_words():
    eq(scoped(EVERY, ONE)["conflicts"][0]["reason"], SCOPE_REASONS[0], "reason")


def test_every_and_one_do_not_merge():
    two_items_in_conflict(scoped(EVERY, ONE, authors=["A", "B"]), "two reviewers")


def test_the_conflict_also_shows_for_one_reviewer():
    two_items_in_conflict(scoped(EVERY, ONE), "one reviewer")


def test_no_scope_word_merges_and_keeps_the_word():
    for texts in ((PLAIN, EVERY), (EVERY, PLAIN)):
        t = scoped(*texts)
        eq(len(t["items"]), 1, "one item")
        eq((t["items"][0]["scope"], t["items"][0]["scopeWords"]), ("every", "typ."), "scope kept")
        check('scope: every ("typ.")' in C.flags(dict(t["items"][0])), "flag")


def test_a_one_place_note_does_not_join_a_typ_item_through_an_unscoped_note():
    for texts in itertools.permutations((PLAIN, EVERY, ONE)):
        t = scoped(*texts)
        two_items_in_conflict(t, "order %r" % (texts,))
        eq(sorted(it["scope"] for it in t["items"]), ["every", "one"], "scopes %r" % (texts,))


def test_the_scope_is_in_the_flags():
    t = scoped(EVERY)
    check('scope: every ("typ.")' in C.flags(t["items"][0]), "flags")
    check('scope: every ("typ.")' in C.row(t["items"][0])[-1], "table and CSV row")
    u = scoped(PLAIN)["items"][0]
    eq((u["scope"], u["scopeWords"]), ("", ""), "no scope fields")
    check("scope:" not in C.flags(u), "no flag without a scope")


def test_different_named_places_do_not_merge():
    for a, b in (("Make bay wider, typ. at level 3", "Make bay wider, typ. at level 4"),
                 ("Make bay wider, typ. level 3", "Make bay wider, typ. level 4"),
                 ("Make bay wider only at level 3", "Make bay wider only at level 4"),
                 ("Paint this door only", "Paint this window only"),
                 ("Make bay wider, typ.", "Make bay wider, typ. at level 3"),
                 ("Make bay wider, typ.", "Make bay wider, not typ.")):
        eq(len(scoped(a, b)["items"]), 2, "%s / %s" % (a, b))
    eq(len(scoped("Paint all doors", "Paint all windows")["items"]), 2, "different nouns")


def test_same_scope_merges():
    for a, b in (("Make bay wider, typ.", "Make bay wider TYPICAL"),
                 ("Make bay wider, typ.", "Make bay wider, U.N.O."),
                 ("Make bay wider typ. at level 3", "Make bay wider, typical on level 3"),
                 ("TYP.", "typ"),
                 (ONE, "Make bay wider at this location only")):
        eq(len(scoped(a, b)["items"]), 1, "%s / %s" % (a, b))


def test_matches_annotation_still_merges_and_shows_both_scopes():
    recs = [{"id": "a1", "sheet": "A101", "text": EVERY},
            {"id": "v1", "sheet": "A101", "text": ONE, "matchesAnnotation": "a1"}]
    t = C.consolidate(recs)
    eq(len(t["items"]), 1, "the same mark")
    f = C.flags(t["items"][0])
    check('scope: every ("typ.")' in f and 'scope: one ("this bay only")' in f, "both shown: %r" % f)


def test_overlapping_regions_do_not_override_the_scope():
    base = {"sourceFile": "x.pdf", "page": 1, "sheet": "A101", "region": {"rect": [0.1, 0.1, 0.2, 0.2]}}
    t = C.consolidate([dict(base, id="1", text=EVERY), dict(base, id="2", text=ONE)])
    eq(len(t["items"]), 2, "same spot, different scope")


# ------------------------------------------------------------ scope, fix round 1
B = "Increase the depth of the vertical metal fin at the curtain wall"
TYPB = B + ", typ."


def pair(a, b):
    """[(item count, conflict count)] for the two orders of a pair."""
    out = []
    for texts in ((a, b), (b, a)):
        t = scoped(*texts)
        out.append((len(t["items"]), len(t["conflicts"])))
    return out


def gives(cases, items, conflicts):
    for a, b in cases:
        eq(pair(a, b), [(items, conflicts)] * 2, "%r / %r" % (a, b))


@pytest.mark.parametrize("tail", [
    ", this level only", ", this side only", ", only this side", ", all but this bay",
    ", every other bay", ", typ. except 105", ", typ. excluding 105", ", other than 105",
    ", these bays only", ", this opening only", ", only these locations", ", typ. with the exception of 105"])
def test_finding_1_a_limit_never_joins_typ(tail):
    gives([(B + tail, TYPB)], 2, 1)


def test_finding_1_other_pairs():
    gives([(B + " at all bays", B + " at all bays except B")], 2, 1)
    eq(pair(B, B + ", this level only"), [(1, 0)] * 2, "a plain note joins")
    eq(scoped(B, B + ", this level only")["items"][0]["scope"], "one", "and keeps the scope")
    eq(C.scope_of(B + ", not a typical bay")[0], "one", "not a typical")
    eq(C.scope_of(B + ", typ. except 105"), ("group", "except 105"), "the exception words")
    eq(pair(B + ", not a typical condition", TYPB)[0][0], 2, "not a typical")


@pytest.mark.parametrize("a, b, conflicts", [
    (B + ", typ. at L3", B + ", typ. at L4", 0),
    ("At level 3, " + B + ", typ.", "At level 4, " + B + ", typ.", 0),
    ("Level 3: " + TYPB, TYPB, 1),
    (B + ", typ. this floor", TYPB, 1),
    (B + ", typ. at LVL 3", B + ", typ. at Lvl. 4", 0)])
def test_finding_2_a_named_place_counts(a, b, conflicts):
    eq([C.scope_of(t)[0] for t in (a, b) if t != TYPB][0], "group", a)
    gives([(a, b)], 2, conflicts)


def test_finding_2_level_short_forms_agree():
    gives([(B + ", typ. at L3", B + ", typ. at level 3"),
           (B + ", typ. at LVL 3", B + ", typ. at Lvl. 3")], 1, 0)


@pytest.mark.parametrize("text, scope", [
    ("Match the typical detail", ""), ("Match typ. detail", ""), ("See typical details", ""),
    ("Match the typical section", ""), ("Match typical sections", ""), ("Match the typical elevation", ""),
    ("Match typical elevations", ""), ("Refer to typical drawing", ""), ("Refer to typical drawings", ""),
    ("MATCH TYP. DTL.", ""), ("Match typ. sect.", ""), ("Match typ. dwg", ""), ("Matching typ. det.", ""),
    ("Match the typical head/jamb detail", ""), ("Per typ. wall section", ""), ("Follows typ. sec", ""),
    ("Similar to typ. elev", ""), ("Ref. typ. dwgs", ""), ("Use a typical detail", ""),
    ("Match typ. detail 5/A-501", ""), ("Revise note on typical floor plan", ""),
    ("Typ. raise sill elevation", "every"), ("TYP. REVISE SILL ELEVATION", "every"),
    ("Typ. verify elevation in field", "every"), ("TYP. PROVIDE SECTION", "every"),
    ("Typ. update drawings", "every"), ("Widen jambs typ. Coordinate drawings", "every"),
    ("Widen the jamb typ. Detail 5 similar", "every"), ("Widen - typ. detail 5 sim.", "every"),
    ("Match head at typ. bay", "every"),
    # a hyphenated word is no reference word; "see" is no word of a drawing name; "&" is like "and"
    ("Install built-in typ. detail", "every"), ("Show in typ. detail", ""),
    ("Widen jambs in typ. see detail 5", "every"), ("See typ. wall detail", ""),
    ("Match typ. head & detail", ""), ("Match typ. head & jamb detail", ""),
    ("Match typ. head and jamb detail", ""), ("Widen on typ. floors and move the tag to detail 5", "every"),
    ("See the typical sheet", ""), ("See typical sheets", ""), ("See typical plan", ""),
    ("See typical plans", ""), ("Match the typical wall section", ""), ("See the typical floor plan", ""),
    ("MATCH TYPICAL ENLARGED WALL SECTION", ""),
    ("Match the typical detail, this jamb only", "one"), ("Match the typical detail, typ.", "every"),
    ("typ. at detail 5", "every"), ("Widen the typical bay", "every"), ("Repaint the typical floor", "every"),
    ("Provide typical sheet metal flashing", "every")])
def test_typical_before_a_drawing_name_is_not_a_scope(text, scope):
    eq(C.scope_of(text)[0], scope, text)


def test_a_drawing_reference_joins_the_note_for_one_jamb():
    a, b = "Match the typical detail", "Match the typical detail, this jamb only"
    gives([(a, b)], 1, 0)
    recs = [{"id": str(i), "sourceFile": "x.pdf", "page": 1, "sheet": "A101", "text": t}
            for i, t in enumerate((a, b))]
    for order in (recs, recs[::-1]):
        eq(C.consolidate(order)["items"][0]["scope"], "one", "the item keeps the narrow scope")


@pytest.mark.parametrize("text, scope", [
    ("Widen, typ. Detail 5 similar", "every"), ("WIDEN, TYP. DETAIL 5 SIM.", "every"),
    ("Widen (typ.) Detail 5 similar", "every"), ("Widen (typ. Detail 5 similar)", "every"),
    ("Fix sill; typ. Section 3 similar", "every"), ("Widen,typ. Detail 5 similar", "every"),
    ("See typical detail", ""), ("Widen, typical detail", "every"),
    ("Widen, typ detail 5", "every"), ("Widen, not typ. Detail 5 similar", "one"),
    ("this sill only", "one"), ("this head only", "one"), ("this corner only", "one"),
    ("this column only", "one"), ("this mullion only", "one"), ("this panel only", "one"),
    ("this stair only", "one"), ("this fixture only", "one")])
def test_typ_after_a_comma_and_more_nouns_for_one_place(text, scope):
    eq(C.scope_of(text)[0], scope, text)


def test_typ_before_a_new_sentence_still_conflicts_with_one_bay():
    gives([("Widen, typ. Detail 5 similar", "Widen, this bay only. Detail 5 similar")], 2, 1)


def test_raise_every_sill_still_conflicts_with_one_bay():
    gives([("Typ. raise sill elevation", "Raise sill elevation, this bay only")], 2, 1)


def test_a_drawing_reference_stays_in_the_compare_text():
    eq(C.strip_scope("Match typical detail, typ.").split(), ["Match", "typical", "detail,"], "only the last typ.")


def test_one_corner_never_joins_typ():
    gives([(B + ", this corner only", TYPB)], 2, 1)


@pytest.mark.parametrize("a, b", [
    ("Widen here only", "Widen level 3 only"), ("Widen, not typ.", "Widen, north side only"),
    ("Lower the sill, here only", "Lower the sill, only at stair 2"),
    ("Remove door", "Remove all doors"), ("Widen doors", "Widen doors, except 105")])
def test_notes_for_different_places_stay_two_items(a, b):
    eq([n for n, _ in pair(a, b)], [2, 2], "%r / %r" % (a, b))


def test_a_word_that_names_nothing_still_agrees_with_a_noun():
    gives([(B + ", here only", B + ", this bay only")], 1, 0)
    gives([(B, B + ", typ.")], 1, 0)


def test_the_item_text_is_the_wording_with_the_scope():
    for order in ((B, TYPB), (TYPB, B)):
        item = scoped(*order)["items"][0]
        eq((item["text"], item["textVariants"]), (TYPB, [B]), "the summary prints only text")


@pytest.mark.parametrize("text", [
    "Keep all doors as is, widen this one", "Do not widen all doors, widen this one",
    "Not all doors need closers", "This should not be typical",
    "Remove this door (existing to remain, typ.)", "Replace all outlets in Room 105",
    "Paint all walls in this room", "Typ. at toilet rooms only", "Typ. in this room", "Match typ. bay",
    "Match w/ typ. detail", "Per typ. note", "Change this door to match all others"])
def test_a_doubtful_every_is_no_scope(text):
    eq(C.scope_of(text), ("", ""), text)


@pytest.mark.parametrize("text, scope", [
    ("TYP (4)", "group"), ("(TYP 3 PLACES)", "group"), ("TYP. 3 LOCATIONS", "group"),
    ("Widen, typ.", "every"), ("Paint all walls", "every"), ("typ. at level 3", "group"),
    ("Align with grid, typ.", "every"), ("Match existing, typ.", "every"),
    ("Match head at typ. bay", "every"), ("TYP. RAISE SILL ELEVATION", "every"),
    ("Widen all doors in accordance with code", "every")])
def test_a_clear_scope_stays(text, scope):
    eq(C.scope_of(text)[0], scope, text)


@pytest.mark.parametrize("a, b", [
    ("Align sill, typ. at level 3", "Align sill, typ. at level 4"),
    ("Align sill, typ. on the north side", "Align sill, typ. on the south side")])
def test_two_named_places_are_no_conflict(a, b):
    gives([(a, b)], 2, 0)


def test_a_drawing_reference_at_two_places_stays_two_items():
    gives([("Match typ. detail at level 3", "Match typ. detail at level 4")], 2, 0)


@pytest.mark.parametrize("text", [
    "Relocate all outlets on this wall", "Replace all hinges on this door", "Caulk all joints at this window",
    "Tag all doors on this sheet", "Change all fixtures in men's toilet", "Widen all doors in core",
    "Match existing typ. detail", "Widen door 105 to 3'-0\", all others OK"])
def test_a_limit_or_comparison_leaves_no_scope(text):
    eq(C.scope_of(text), ("", ""), text)


@pytest.mark.parametrize("text", ["(4) TYP.", "TYP. AT (4) LOCATIONS", "TYP. X4"])
def test_a_counted_typ_is_not_every(text):
    check(C.scope_of(text)[0] in ("", "group"), "%r: %r" % (text, C.scope_of(text)))


@pytest.mark.parametrize("noun", ["floor", "level", "side", "room", "unit", "area"])
def test_here_only_does_not_join_a_whole_area(noun):
    eq([n for n, _ in pair("Widen doors here only", "Widen doors this %s only" % noun)], [2, 2], noun)


def test_here_only_joins_one_bay():
    gives([("Widen here only", "Widen this bay only")], 1, 0)


def test_each_noun_in_one_note_only_stays_apart():
    eq([n for n, _ in pair("Widen each door", "Widen door")], [2, 2], "one door is not each door")


@pytest.mark.parametrize("text, scope", [
    ("Replace all door hardware", "every"), ("Lower the sill at all windows", "every"),
    ("Typ. at each unit", "every")])
def test_a_clear_scope_still_stays(text, scope):
    eq(C.scope_of(text)[0], scope, text)


def test_finding_3_patterns_stay_fast():
    # Linear patterns take under 0.1 s on 20,000 characters. A quadratic one takes seconds.
    starts = ("typ.", "typ. at", "at", "@", "all", "every", "level", "grid", "L1", "level 1,", "only", "only at",
              "only this", "this", "not", "not at", "non", "each", "at each", "typ. of", "typ of 4", "third", "3rd",
              "level 3", "only on", "except", "every other", "unless", "north", "typ. level 1 and",
              "typical", "typ. wall", "typical wall a", "typ. sheet",
              "see", "see typ.", "as typ.", "ref.", "match the typical", "per typ. wall")
    fills = ("a ", "1,", "all ", "the ", "except ", "typ. level 1 ", "L1,", "level 3 ", "typ of ", "-")
    cases = [(start, fill) for start in starts for fill in (" ", ",")]
    cases += [(start, fill) for start in ("typ.", "level", "L1", "only") for fill in fills]
    texts = [((start + " " + fill * 20000)[:20000] + "x", 0.5, (start, fill)) for start, fill in cases]
    mixed = "".join(start + " " + fill * 3 for start in starts for fill in (" ", ",") + fills)
    texts.append(((mixed * (50000 // len(mixed) + 1))[:50000], 1.0, "all of them, 50,000 characters"))
    for text, limit, name in texts:
        began = time.time()
        C.scope_of(text)
        C.strip_scope(text)
        took = time.time() - began
        check(took < limit, "slow: %r took %.1f s" % (name, took))


@pytest.mark.parametrize("a, b", [("level 3", "level 4"), ("grid 3", "grid 4"),
                                  ("the north side", "the south side")])
def test_only_before_a_place_is_one_place(a, b):
    eq(C.scope_of(B + ", only " + a), ("one", "only " + a), a)
    eq(C.scope_key(B + ", only " + a), C.scope_key(B + ", " + a + " only"), "the same key as '<place> only'")
    # two different grid lines are two places for the older location rule: no conflict
    gives([(B + ", only " + a, B + ", only " + b)], 2, 0 if a.startswith("grid") else 1)
    gives([(B + ", only " + a, B + ", " + a + " only")], 1, 0)


def test_not_only_a_place_is_not_a_limit():
    eq(C.scope_of(B + ", not only level 3"), ("", ""), "not only")
    gives([(B + ", not only level 3", B + ", only level 3")], 2, 0)


@pytest.mark.parametrize("a, b", [
    ("typ. at level 3", "typ. at levels 3"),
    ("typ. at level 3", "typ. at floor 3"),
    ("typ. on the north side", "typ. on the north facade"),
    ("typ. except 105", "typ. excluding 105")])
def test_finding_4_the_same_place_in_other_words(a, b):
    gives([(B + ", " + a, B + ", " + b)], 1, 0)
    eq(C.scope_of(B + ", " + b)[1] in B + ", " + b, True, "words stay verbatim")


def test_finding_5_only_at_takes_the_place_only():
    gives([(B + " only at grid 3", B + " only at grid 3 as shown")], 2, 0)
    gives([(B + " only at grid 3", B + " only at grid 4")], 2, 0)
    eq(C.scope_key(B + " only at grid 3 as shown"), {"one": {"grid 3"}}, "the place only")


def test_finding_6_a_number_with_a_unit_is_not_a_place():
    for tail in ("3 in. min.", "3 ft clear", '3" min', "3 1/2 in.", "2.5 mm"):
        eq(C.scope_key(B + ", typ. at floor 2, " + tail), {"group": {"level 2"}}, tail)
    eq(C.scope_key(B + ", typ. at floor 2, 3"), {"group": {"level 2 3"}}, "a list of floors")
    gives([(B + ", typ. at floor 2, 3 in. min.", B + ", typ. at level 2, 3 in. min.")], 1, 0)


def test_finding_7_the_noun_of_all_counts():
    a, b = "Add sealant at all windows", "Add sealant at all doors"
    check(C.scopes_differ(a, b), "windows and doors differ")
    eq([n for n, _ in pair(a, b)], [2, 2], "two items")
    check(not C.scopes_differ("Add sealant, typ.", a), "typ. names no noun")
    gives([(TYPB, B + " all windows")], 2, 0)


def test_finding_8_at_all_times_is_not_a_scope():
    eq(C.scope_of("provide access at all times"), ("", ""), "all times")
    gives([("Provide access at all times", "Provide access at all times.")], 1, 0)


def test_a_scoped_pair_needs_the_same_other_words():
    gives([(TYPB, B + " panel, typ."), (TYPB, B + " panel")], 2, 0)
    gives([(B + " bays, typ.", B + " bay")], 2, 0)
    base = {"sourceFile": "x.pdf", "page": 1, "sheet": "A101", "region": {"rect": [0.1, 0.1, 0.2, 0.2]}}
    recs = [dict(base, id="1", text=TYPB), dict(base, id="2", text=B + " panel")]
    for order in (recs, recs[::-1]):
        eq(len(C.consolidate(order)["items"]), 2, "the region does not join them")


@pytest.mark.parametrize("texts, items, conflicts", [
    ((B, TYPB, B + ", this bay only"), 2, 1),
    ((B, TYPB, B + ", this bay only", B + ", typ. except 105"), 3, 3)])
def test_scope_result_does_not_depend_on_the_order(texts, items, conflicts):
    for order in itertools.permutations(texts):
        t = scoped(*order)
        eq((len(t["items"]), len(t["conflicts"])), (items, conflicts), "order %r" % (order,))


def test_places_keep_their_meaning():
    gives([(B + ", typ. at levels 3-5", B + ", typ. at levels 3 and 5")], 2, 1)
    gives([(B + ", typ. at levels 3-5", B + ", typ. at levels 3 thru 5")], 1, 0)
    eq(C.scope_key("At level 3, A new sill, typ."), {"group": {"level 3"}}, "a word after a comma is not a grid")
    eq(C.scope_key("typ. at grids A, B and C"), {"group": {"grid a b c"}}, "a list of grids")
    eq(C.scope_key("typ. this floor"), {"group": {"this level"}}, "this floor")
    gives([(B + ", typ. except Rm. 105", B + ", typ. except Rm. 107")], 2, 1)


def test_the_order_of_two_places_counts():
    gives([("Match level 2 to level 3, typ.", "Match level 3 to level 2, typ.")], 2, 0)


def test_words_outside_ascii_count():
    gives([(u"\u52a0\u6df1, typ.", u"\u52a0\u5bbd, typ.")], 2, 0)


# ------------------------------------------------------------ scope, fix round 2
def reasons(a, b):
    """The conflict reason of a pair, in both orders."""
    return [[c["reason"] for c in scoped(*texts)["conflicts"]] for texts in ((a, b), (b, a))]


@pytest.mark.parametrize("a, b", [
    ("typ. at level 3", "typ. at level 3 except 105"),
    ("typ. at level 3 except 105", "typ. at level 3 except 107"),
    ("typ. at level 3 and at level 4", "typ. at level 3 and at level 5")])
def test_the_reason_quotes_every_scope_span(a, b):
    gives([(B + ", " + a, B + ", " + b)], 2, 1)
    for found in reasons(B + ", " + a, B + ", " + b):
        left, right = found[0][len("different scope ("):-1].split(" / ")
        check(left != right, "two equal quotes: %r" % found)


def test_the_reason_and_the_flags_keep_the_exception():
    a, b = B + ", typ. at level 3", B + ", typ. at level 3 except 105"
    eq(reasons(a, b)[0], ["different scope (typ. at level 3 / typ. at level 3; except 105)"], "reason")
    item = scoped(b)["items"][0]
    check('scope: group ("typ. at level 3; except 105")' in C.flags(item), "flags: %r" % C.flags(item))


@pytest.mark.parametrize("tail, words", [
    (", TYP OF 4", "TYP OF 4"), (" (typ. of 6)", "typ. of 6"), (", typical of 6", "typical of 6")])
def test_a_count_is_a_group(tail, words):
    eq(C.scope_of(B + tail), ("group", words), tail)
    gives([(B + tail, B + ", typ.")], 2, 1)


def test_counts_differ():
    gives([(B + ", typ. of 4", B + ", typ. of 6"), (B + ", typ. of 4 at level 3", B + ", typ. of 4 at level 5")], 2, 1)
    gives([(B + ", typ. of 4", B + ", TYP OF 4")], 1, 0)
    eq(C.scope_of(B + ", typical of this detail")[0], "", "not a count, and 'this' limits it")
    eq(C.scope_of(B + ", typ. of 4 in. steel")[0], "every", "a dimension is not a count")


@pytest.mark.parametrize("a, b", [
    ("level 3 only", "level 4 only"), ("north side only", "south side only"), ("grid 3 only", "grid 4 only"),
    ("at L3 only", "at L4 only"), ("only on level 3", "only on level 4")])
def test_a_place_with_only_is_one_place(a, b):
    eq(C.scope_of(B + ", " + a)[0], "one", a)
    # two different grid lines are two places for the older location rule: no conflict
    gives([(B + ", " + a, B + ", " + b)], 2, 0 if a.startswith("grid") else 1)
    gives([(B + ", " + a, B + ", typ.")], 2, 1)
    gives([(B, B + ", " + a)], 1, 0)


def test_a_negated_place_is_an_exception():
    a = B + ", typ., not at level 3"
    eq(C.scope_key(a), {"group": {"except level 3"}}, "key")
    gives([(a, B + ", typ. at level 3"), (a, B + ", typ.")], 2, 1)
    gives([(a, B + ", typ., except level 3")], 1, 0)


def test_ordinal_floors_are_levels():
    for a in ("3rd floor", "third floor", "Third Level"):
        eq(C.scope_key("typ. at " + a), {"group": {"level 3"}}, a)
        gives([(B + ", typ. at " + a, B + ", typ. at level 3")], 1, 0)
    eq(C.scope_of(B + ", typ. at twentieth floor"), ("group", "typ. at twentieth floor"), "verbatim")
    eq(C.scope_key("typ. at twelfth floor"), {"group": {"level 12"}}, "twelfth")


@pytest.mark.parametrize("tail, noun", [("each bay", "bay"), ("each door", "door"), ("at each window", "window")])
def test_each_is_every(tail, noun):
    eq(C.scope_key(B + ", " + tail), {"every": {noun}}, tail)
    gives([(B + ", " + tail, B + ", this bay only")], 2, 1)


def test_each_other_is_not_a_scope():
    eq(C.scope_of("Align the fins with each other"), ("", ""), "each other")


# The expected item counts come from the base commit 67d7d65c.
UNSCOPED_PAIRS = [
    ('Increase the depth of the vertical metal fin at the curtain wall', 'Increase the depth of the vertical metal fin at the curtain wall', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall', 'Increase the depth of the vertical metal fin at the curtain wall panel', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall', 'Increase the depth of the vertical metal fin at the curtain walls', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall', 'Increase the depth of the vertical metal fin at the curtain wall at level 3', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall at level 3', 'Increase the depth of the vertical metal fin at the curtain wall at level 4', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall', 'Paint the door', [2, 2]),
    ('Widen door', 'Widen doors', [1, 1]),
    ("Set at 6'", 'Set at 6"', [1, 1]),
    ('Add light at grid 3', 'Add light at grid 4', [2, 2]),
    ('Move the door', 'Move this door', [1, 1]),
    ('Increase the depth of the vertical metal fin at the curtain wall', '', [2, 2]),
    ('Provide access at all times', 'Provide access at all time', [1, 1]),
]


def test_notes_without_scope_merge_as_before():
    for a, b, want in UNSCOPED_PAIRS:
        check(not C.scope_of(a)[0] and not C.scope_of(b)[0], "no scope: %r / %r" % (a, b))
        eq([n for n, _ in pair(a, b)], want, "%r / %r" % (a, b))


def run_all(verbose=True):
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    CHECKS[0] = 0
    failed = []
    for name, fn in tests:
        try:
            fn()
            if verbose:
                print("PASS %s" % name)
        except AssertionError as e:
            failed.append(name)
            if verbose:
                print("FAIL %s: %s" % (name, e))
    return len(tests), failed, CHECKS[0]


if __name__ == "__main__":
    n, failed, checks = run_all()
    print("%d test(s), %d failed, %d assertion(s) run" % (n, len(failed), checks))
    sys.exit(1 if failed or checks == 0 else 0)
