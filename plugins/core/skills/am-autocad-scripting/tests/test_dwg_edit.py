"""Offline tests for the DWG edit request and its qualification (issue #188). No AutoCAD."""
import copy
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_edit_request as builder  # noqa: E402
import dwg_edit_qualification as qual  # noqa: E402


def layer(handle, name, **more):
    return dict({"handle": handle, "native_class": "LAYER", "name": name, "editable": True, "current": False}, **more)


TARGETS = {
    "format": builder.FORMAT,
    "drawing_fingerprint": "aabbccdd-0000-0000-0000-000000000001",
    "drawing_version": "aabbccdd-0000-0000-0000-000000000002",
    "file_sha256": "A" * 64,
    "layers": [layer("10", "0", editable=False), layer("20", "A-WALL", current=True), layer("21", "NonStandard"),
               layer("22", "AMQ_RENAME"), layer("23", "AMQ_EMPTY")],
    "xrefs": [{"handle": "30", "native_class": "BLOCK_RECORD", "name": "amq_ref", "path": "amq_ref.dwg"}],
    "entities": [{"handle": "40", "native_class": "LINE", "layer": "21"}, {"handle": "41", "native_class": "TEXT", "layer": "20"},
                 {"handle": "42", "native_class": "INSERT", "layer": "20"}],
    "attributes": [{"handle": "43", "native_class": "ATTRIB", "owner_handle": "42", "block": "AMQ_TITLE",
                    "tag": "DRAWN_BY", "text": "", "editable": True}],
    "empty_texts": ["41"],
    "purge": {"layers": [{"handle": "23", "native_class": "LAYER", "name": "AMQ_EMPTY", "owned_handles": None}],
              "blocks": [{"handle": "50", "native_class": "BLOCK_RECORD", "name": "AMQ_VOID", "owned_handles": ["51", "52"]}],
              "dim_styles": [{"handle": "60", "native_class": "DIMSTYLE", "name": "AMQ_DIM", "owned_handles": None}]},
}


def test_all_edit_kinds_make_one_request():
    rows = builder.build_rows(TARGETS, qual.plan("C:\\Run"))
    assert {row["kind"] for row in rows} == qual.KINDS
    moved = next(row for row in rows if row["kind"] == "map_entity")
    assert (moved["handle"], moved["before"], moved["after"]) == ("40", "21", "20")
    assert "| map_entity | 40 | NonStandard | A-WALL |" in builder.preview(TARGETS, rows)
    assert json.loads(builder.build_request(TARGETS, rows))["file_sha256"] == "A" * 64


@pytest.mark.parametrize("plan, message", [
    ({}, "no edits"),
    ({"rename": {}}, "Unknown plan keys"),
    ({"rename_layers": {"Missing": "X"}}, "not in the drawing"),
    ({"rename_layers": {"0": "X"}}, "locked, reserved"),
    ({"rename_layers": {"A-WALL": "X"}}, "current layer"),
    ({"rename_layers": {"NonStandard": "a-wall"}}, "Use map_layers"),
    ({"map_layers": {"AMQ_EMPTY": "A-WALL"}}, "No object"),
    ({"repath_xrefs": {"amq_ref": "ref/amq_ref.dwg"}}, "approved_root"),
    ({"purge": {"layers": ["NonStandard"]}}, "purge candidate is not"),
    ({"fill_attributes": [{"block": "AMQ_TITLE", "tag": "DRAWN_BY", "before": "X", "after": "Y"}]}, "No attribute"),
    ({"rename_layers": {"AMQ_EMPTY": "X"}, "purge": {"layers": ["AMQ_EMPTY"]}}, "two times"),
])
def test_a_plan_that_does_not_fit_is_refused(plan, message):
    with pytest.raises(builder.PlanError, match=message):
        builder.build_rows(TARGETS, plan)


def test_more_than_100_rows_are_refused():
    rows = builder.build_rows(TARGETS, {"map_layers": {"NonStandard": "A-WALL"}}) * 101
    with pytest.raises(builder.PlanError, match="limit is 100"):
        builder.build_request(TARGETS, rows)


def test_command_line_never_overwrites(tmp_path, capsys):
    (tmp_path / "targets.json").write_text(json.dumps(TARGETS))
    (tmp_path / "plan.json").write_text(json.dumps({"rename_layers": {"NonStandard": "A-MISC"}}))
    args = [str(tmp_path / "targets.json"), str(tmp_path / "plan.json"), "--output", str(tmp_path / "request.json")]
    assert builder.main(args) == 0
    assert "| rename_layer | 21 | NonStandard | A-MISC |" in capsys.readouterr().out
    assert builder.main(args) == 2


@pytest.fixture
def run(tmp_path):
    """A run folder with the results that a correct command leaves."""
    ezdxf = pytest.importorskip("ezdxf")
    (tmp_path / "edit.dwg").write_bytes(b"source")
    (tmp_path / "targets.json").write_text(json.dumps(TARGETS))
    qual.prepare(tmp_path)
    previews = [{"status": "preview"}] * len(qual.KINDS)
    measured = [{"status": "measured", "baseline_restored": True}]
    for case, last in qual.LAST.items():
        folder = tmp_path / "cases" / case
        folder.mkdir(parents=True)
        (folder / "edit.dwg").write_bytes(b"source")
        steps = [] if case.startswith("refuse") else previews if case == "cancel" else previews + measured
        (folder / "request.json.1.receipt.jsonl").write_text("\n".join(json.dumps(s) for s in steps + [{"status": last}]))
        state = dict(qual.NEW_STATE, dbmod="5") if case == "keep" else qual.OLD_STATE
        (folder / "state.txt").write_text("\n".join("%s=%s" % pair for pair in state.items()))
    doc = ezdxf.new("R2018")
    space = doc.modelspace()
    for name in ("A-WALL", "NonStandard", "AMQ_RENAMED"):
        doc.layers.add(name)
    for name in ("A-WALL", "A-WALL", "AMQ_RENAMED"):
        space.add_line((0, 0), (1, 0), dxfattribs={"layer": name})
    doc.blocks.new("AMQ_UNUSED")
    doc.blocks.new("AMQ_TITLE")
    doc.blocks.new("amq_ref", dxfattribs={"flags": 4, "xref_path": "ref\\amq_ref.dwg"})
    space.add_blockref("AMQ_TITLE", (0, 0)).add_attrib("DRAWN_BY", "AM")
    doc.saveas(tmp_path / "cases" / "keep" / "kept.dxf")
    return tmp_path


def failed(run):
    return {(row["case"], row["item"]) for row in qual.check(run, "26.0")["items"] if row["result"] == "FAIL"}


def test_a_correct_run_passes(run):
    assert failed(run) == set()
    assert qual.main(["check", str(run)]) == 0


def test_a_saved_source_fails(run):
    (run / "cases" / "discard" / "edit.dwg").write_bytes(b"saved")
    assert failed(run) == {("discard", "the command did not save the file")}


def test_a_discard_that_leaves_a_change_fails(run):
    state = run / "cases" / "discard" / "state.txt"
    state.write_text(state.read_text().replace("AMQ_RENAME=1", "AMQ_RENAME=0"))
    assert failed(run) == {("discard", "open drawing has the old state")}


def test_a_refusal_after_a_trial_fails(run):
    receipt = run / "cases" / "refuse-hash" / "request.json.1.receipt.jsonl"
    receipt.write_text('{"status": "measured"}\n{"status": "stopped"}')
    assert failed(run) == {("refuse-hash", "no trial ran")}


def test_no_output_at_all_fails(run):
    for path in (run / "cases" / "keep").iterdir():
        path.unlink()
    assert {item for case, item in failed(run) if case == "saved copy"} == qual.KINDS


def test_bad_requests_differ_from_the_good_one(run):
    good = json.loads((run / "request-good.json").read_text())
    for name in ("bad-hash", "bad-before", "bad-path"):
        assert json.loads((run / ("request-%s.json" % name)).read_text()) != good
    assert good["edits"] == builder.build_rows(copy.deepcopy(TARGETS), qual.plan(str(run)))
    assert hashlib.sha256(b"source").hexdigest() == qual.sha256(run / "edit.dwg")
