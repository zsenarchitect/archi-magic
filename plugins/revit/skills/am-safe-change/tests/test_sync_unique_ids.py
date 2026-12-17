# -*- coding: utf-8 -*-
"""Tests for re-finding elements by UniqueId after Sync with Central (issue #449).

Sync gives elements created since the last sync new ElementIds and keeps the
UniqueId. These tests check the decision function, the read_ownership.py script
with a fake document, `ownership.py inputs --unique-ids`, the `borrowed` text,
and read_values_by_id.py with `with_unique_ids`.
"""
import importlib.util
import io
import json
import os
import runpy
import sys
from types import SimpleNamespace as NS

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))
sys.path.insert(0, HERE)

import ownership as ow  # noqa: E402
import test_ownership_files as tof  # noqa: E402  (the fake Revit document)


# --- the pure decision --------------------------------------------------------

def decide(requested, uid, by_id_map, by_uid_map):
    """by_id_map: id -> uid of the element; by_uid_map: uid -> id."""
    def by_id(i):
        return ("el", i) if i in by_id_map else None

    def by_uid(u):
        return ("el", by_uid_map[u]) if u in by_uid_map else None

    return ow.resolve_by_unique_id(requested, uid, by_id, by_uid,
                                   lambda el: by_id_map[el[1]])


def test_resolve_found_by_unique_id_same_id():
    assert decide(101, "u1", {101: "u1"}, {"u1": 101}) == ("found", ("el", 101))


def test_resolve_found_by_unique_id_new_id_wins_over_reused_old_id():
    # The old id 101 now holds another element (u9). The element u1 has id 205.
    out = decide(101, "u1", {101: "u9", 205: "u1"}, {"u1": 205})
    assert out == ("found", ("el", 205))


def test_resolve_unique_id_gone_and_id_reused():
    outcome, other = decide(101, "u1", {101: "u9"}, {})
    assert outcome == "reused" and other == ("el", 101)


def test_resolve_unique_id_gone_and_id_gone():
    assert decide(101, "u1", {}, {}) == ("missing", None)


def test_resolve_no_unique_id_keeps_old_behavior():
    assert decide(101, None, {101: "u9"}, {}) == ("none", None)
    assert decide(101, "", {101: "u9"}, {}) == ("none", None)


def test_resolve_lookup_by_uid_failing_but_id_holds_same_uid():
    assert decide(101, "u1", {101: "u1"}, {}) == ("found", ("el", 101))


# --- read_ownership.py with a fake document ---------------------------------------

def sync_model():
    return tof._Doc({
        205: {"uid": "u1", "cat": "Detail Items", "name": "N1"},            # was 101, renumbered
        101: {"uid": "u9", "cat": None, "name": "Sketch", "status": "OwnedByOtherUser",
              "owner": "user-b"},                                           # old id, now another element
        102: {"uid": "u2", "cat": "Detail Items", "name": "N2"},            # unchanged id
        300: {"uid": "u7", "cat": "Views", "name": "Plan"},                 # no uid recorded
    })


def run(monkeypatch, inputs):
    return tof.run_read(monkeypatch, sync_model(), inputs)


def test_read_finds_renumbered_element_by_unique_id(monkeypatch):
    res = run(monkeypatch, {"ids": [102, 300], "unique_ids": {"102": "u2"}})
    assert res["elements"][0]["id"] == 102 and "id_changed" not in res["elements"][0]
    assert res["elements"][1]["id"] == 300


def test_read_reports_new_id_and_skips_the_element_that_took_the_old_id(monkeypatch):
    res = run(monkeypatch, {"ids": [101], "unique_ids": {"101": "u1"}})
    row = res["elements"][0]
    assert row["id"] == 205 and row["requested_id"] == 101 and row["id_changed"] is True
    assert row["category"] == "Detail Items" and row["status"] == "NotOwned"
    assert "owner" not in row or row["owner"] == ""


def test_read_reports_reused_id_and_hides_the_other_element(monkeypatch):
    res = run(monkeypatch, {"ids": [101], "unique_ids": {"101": "u-gone"}})
    row = res["elements"][0]
    assert row["id"] == 101 and row["exists"] is False and row["id_reused"] is True
    assert set(row["reused_by"]) == {"category", "class"}
    assert row["reused_by"]["category"] == ""
    assert "status" not in row and "owner" not in row


def test_read_missing_when_uid_and_id_are_gone(monkeypatch):
    res = run(monkeypatch, {"ids": [999], "unique_ids": {"999": "u-gone"}})
    assert res["elements"][0] == {"id": 999, "exists": False}


def test_read_without_unique_ids_is_unchanged(monkeypatch):
    res = run(monkeypatch, {"ids": [101]})
    row = res["elements"][0]
    assert row["id"] == 101 and row["exists"] is True and row["status"] == "OwnedByOtherUser"


def test_summary_counts_id_changed_and_id_reused(monkeypatch, tmp_path):
    out = tmp_path / "own.json"
    res = run(monkeypatch, {"ids": [101, 102, 999], "out_path": tof.fwd(out),
                            "unique_ids": {"101": "u1", "102": "u2", "999": "u-gone"}})
    assert res["counts"]["id_changed"] == 1 and res["counts"]["id_reused"] == 0
    assert res["counts"]["missing"] == 1 and res["scriptVersion"]
    res = run(monkeypatch, {"ids": [101], "out_path": tof.fwd(out),
                            "unique_ids": {"101": "u-gone"}})
    assert res["counts"]["id_reused"] == 1 and res["counts"]["missing"] == 0


# --- check and borrowed text ----------------------------------------------------

def row(i, **kw):
    d = {"id": i, "exists": True, "status": "NotOwned", "owner": "",
         "updates": "CurrentWithCentral", "category": "Detail Items", "name": "N"}
    d.update(kw)
    return d


def read_of(elements):
    return {"workshared": True, "elements": elements, "scan": {}, "scan_borrowed": []}


def test_check_separates_id_reused_from_missing():
    s = ow.check(read_of([row(1), {"id": 2, "exists": False},
                          {"id": 3, "exists": False, "id_reused": True,
                           "reused_by": {"category": "", "class": "SketchPlane"}}]))
    assert s["missing"] == [2] and s["id_reused"] == [3] and s["total"] == 1
    text = ow.text_table(s)
    assert "Not in the model: 2." in text
    assert "1 old id(s) now belong to another element, not ours: 3." in text


def test_borrowed_notes_name_new_ids_first_ten_only():
    rows = [row(1000 + n, requested_id=n, id_changed=True) for n in range(16)]
    rep = ow.borrowed(read_of(rows + [{"id": 7, "exists": False, "id_reused": True}]))
    assert rep["notes"][0].startswith("Sync gave 16 element(s) new ids: 0 -> 1000, 1 -> 1001")
    assert "9 -> 1009 and 6 more." in rep["notes"][0] and "10 -> 1010" not in rep["notes"][0]
    assert rep["notes"][1] == "1 old id(s) now belong to another element, not ours: 7."
    assert rep["line"] == "You borrow none of the checked elements."


def test_borrowed_has_no_notes_without_changes():
    assert ow.borrowed(read_of([row(1)]))["notes"] == []


# --- ownership.py inputs --unique-ids -------------------------------------------

def cli():
    spec = importlib.util.spec_from_file_location("ownership_cli_449", os.path.join(SCRIPTS, "ownership.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    with io.open(str(path), "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


MAP = {"101": "u1", "102": "u2"}
RESULT = {"document": "Project A", "columns": ["ElementId"], "rows": [[101], [102]],
          "missing": [], "escaped": False, "unique_ids": MAP}
SHAPES = {
    "plain": MAP,
    "read_values_result": RESULT,
    "envelope": {"status": "ok", "run_id": "r1", "result": RESULT},
    "envelope_string": {"status": "ok", "result": json.dumps(RESULT)},
    "top_level_key": {"note": "x", "unique_ids": MAP},
    "text_blocks": [{"type": "text", "text": json.dumps({"result": RESULT})}],
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_inputs_writes_unique_ids_from_every_shape(tmp_path, capsys, shape):
    prev = tmp_path / "p.json"
    write(prev, {"steps": [[500, "a", "b"]]})
    uids = tmp_path / "u.json"
    write(uids, SHAPES[shape])
    out = tmp_path / "in.json"
    assert cli().main(["inputs", "--preview", str(prev), "--unique-ids", str(uids),
                       "--out", str(out)]) == 0
    data = json.load(io.open(str(out), encoding="utf-8"))
    assert data["unique_ids"] == MAP
    assert data["ids"] == [500, 101, 102]
    assert "2 UniqueId(s) recorded" in capsys.readouterr().out


def test_inputs_without_unique_ids_has_no_key(tmp_path):
    prev = tmp_path / "p.json"
    write(prev, {"steps": [[500, "a", "b"]]})
    out = tmp_path / "in.json"
    assert cli().main(["inputs", "--preview", str(prev), "--out", str(out)]) == 0
    assert "unique_ids" not in json.load(io.open(str(out), encoding="utf-8"))


@pytest.mark.parametrize("bad", [{"rows": []}, {"101": 5}, {"101": ""}, [1, 2], {}])
def test_inputs_refuses_a_file_without_a_unique_id_map(tmp_path, bad):
    prev = tmp_path / "p.json"
    write(prev, {"steps": [[500, "a", "b"]]})
    uids = tmp_path / "u.json"
    write(uids, bad)
    assert cli().main(["inputs", "--preview", str(prev), "--unique-ids", str(uids),
                       "--out", str(tmp_path / "in.json")]) == 2


def test_cli_borrowed_prints_the_sync_lines(tmp_path, capsys):
    own = tmp_path / "own.json"
    write(own, {"result": read_of([row(205, requested_id=101, id_changed=True),
                                   {"id": 102, "exists": False, "id_reused": True}])})
    assert cli().main(["borrowed", "--read", str(own)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1] == "Sync gave 1 element(s) new ids: 101 -> 205."
    assert out[2].startswith("1 old id(s) now belong to another element, not ours: 102")


# --- read_values_by_id.py --------------------------------------------------------

def run_values(monkeypatch, inputs):
    db = NS(ElementId=lambda n: NS(Value=int(n)), TextNote=type("TextNote", (), {}),
            StorageType=NS(Double="d", Integer="i", ElementId="e"))
    monkeypatch.setitem(sys.modules, "System", NS(Int64=int))
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    els = {11: NS(UniqueId="aaa-0000000b", Category=NS(Name="Walls")),
           12: NS(UniqueId="bbb-0000000c", Category=None)}
    doc = NS(Title="Project A", GetElement=lambda i: els.get(i.Value))
    return runpy.run_path(os.path.join(SCRIPTS, "read_values_by_id.py"),
                          init_globals={"doc": doc, "inputs": inputs})["result"]


def test_read_values_adds_unique_ids_only_when_asked(monkeypatch):
    plain = run_values(monkeypatch, {"ids": [11, 12, 13], "parameters": ["Category"]})
    assert "unique_ids" not in plain
    asked = run_values(monkeypatch, {"ids": [11, 12, 13], "parameters": ["Category"],
                                     "with_unique_ids": True})
    assert asked["unique_ids"] == {"11": "aaa-0000000b", "12": "bbb-0000000c"}
    assert asked["missing"] == [13]
    assert {k: v for k, v in asked.items() if k != "unique_ids"} == plain


def test_read_values_result_feeds_inputs(monkeypatch, tmp_path):
    res = run_values(monkeypatch, {"ids": [11, 12], "parameters": [], "with_unique_ids": True})
    assert ow_map(res) == {"11": "aaa-0000000b", "12": "bbb-0000000c"}


def ow_map(res):
    return cli().unique_id_map(res)
