"""Offline tests for the DWG audit qualification (issue #188). No AutoCAD.

ezdxf draws DXF files that stand in for the DXF copies from AutoCAD. The real
audit reads them, so these tests also hold the expected result and the audit together.
"""
import hashlib
from pathlib import Path
import sys

import pytest

ezdxf = pytest.importorskip("ezdxf")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dwg_audit_qualification as qual  # noqa: E402


def draw(path, seeded, change=None):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    for name in ("A-WALL", "A-ANNO"):
        doc.layers.add(name)
    space = doc.modelspace()
    space.add_line((0, 0), (1, 0), dxfattribs={"layer": "A-WALL"})
    title = doc.blocks.new("AMQ_TITLE")
    title.add_line((0, 0), (1, 0), dxfattribs={"layer": "A-ANNO"})
    for tag in ("SHEET", "DRAWN_BY"):
        title.add_attdef(tag, (0, 0), dxfattribs={"layer": "A-ANNO"})
    insert = space.add_blockref("AMQ_TITLE", (0, 0), dxfattribs={"layer": "A-ANNO"})
    insert.add_attrib("SHEET", "S-101", dxfattribs={"layer": "A-ANNO"})
    insert.add_attrib("DRAWN_BY", "" if seeded else "AM", dxfattribs={"layer": "A-ANNO"})
    if seeded:
        doc.layers.add("NonStandard")
        space.add_line((0, 1), (1, 1), dxfattribs={"layer": "NonStandard"})
        doc.blocks.new("AMQ_UNUSED").add_line((0, 0), (1, 0), dxfattribs={"layer": "A-ANNO"})
        doc.blocks.new("amq_ref", dxfattribs={"flags": 4, "xref_path": "amq_ref.dwg"})
        space.add_blockref("amq_ref", (0, 0), dxfattribs={"layer": "A-WALL"})
    if change:
        change(doc)
    doc.saveas(path)


def make_run(tmp_path, seeded_change=None, control_change=None):
    (tmp_path / "dxf").mkdir()
    before = {}
    for name, change in (("seeded", seeded_change), ("control", control_change)):
        content = name.encode()
        (tmp_path / (name + ".dwg")).write_bytes(content)
        (tmp_path / "dxf" / (name + ".dwg")).write_bytes(content)
        before[name] = hashlib.sha256(content).hexdigest()
        draw(tmp_path / "dxf" / (name + ".dxf"), name == "seeded", change)
    return before


def failures(record):
    return {(row["drawing"], row["item"]) for row in record["items"] if row["result"] == "FAIL"}


def test_expected_fixtures_pass_with_the_real_audit(tmp_path):
    record = qual.check(tmp_path, make_run(tmp_path), {})
    assert failures(record) == set()
    assert record["result"] == "PASS"


def test_extra_finding_fails_the_control(tmp_path):
    def change(doc):
        doc.layers.add("Sketch")

    record = qual.check(tmp_path, make_run(tmp_path, control_change=change), {})
    assert record["result"] == "FAIL"
    assert ("control", "no extra findings") in failures(record)
    assert ("control", "layers") in failures(record)


def test_missed_seed_fails(tmp_path):
    def change(doc):
        doc.modelspace().query("INSERT[name=='AMQ_TITLE']").first.get_attrib("DRAWN_BY").dxf.text = "AM"

    record = qual.check(tmp_path, make_run(tmp_path, seeded_change=change), {})
    assert ("seeded", "finding: blank attribute") in failures(record)
    assert ("seeded", "attributes") in failures(record)


def test_a_changed_or_missing_dwg_fails(tmp_path):
    before = make_run(tmp_path)
    (tmp_path / "seeded.dwg").write_bytes(b"changed")
    (tmp_path / "control.dwg").unlink()
    record = qual.check(tmp_path, before, {})
    assert failures(record) == {("seeded", "source DWG SHA-256 unchanged"),
                                ("control", "source DWG SHA-256 unchanged")}


def test_no_dxf_copy_fails(tmp_path):
    before = make_run(tmp_path)
    (tmp_path / "dxf" / "seeded.dxf").unlink()
    record = qual.check(tmp_path, before, {})
    assert ("seeded", "AutoCAD wrote the DXF copy") in failures(record)
    assert ("seeded", "audit report") in failures(record)


def test_record_holds_no_folder_path(tmp_path):
    record = qual.check(tmp_path, make_run(tmp_path), {})
    assert str(tmp_path) not in str(record)


def test_main_exit_codes(tmp_path, capsys):
    before = make_run(tmp_path)
    hashes = tmp_path / "before.json"
    hashes.write_text("{%s}" % ",".join('"%s":"%s"' % (k, v.upper()) for k, v in before.items()))
    assert qual.main([str(tmp_path), "--before", str(hashes), "--acad-year", "2027"]) == 0
    assert '"autocad_year": "2027"' in (tmp_path / "result.json").read_text()
    assert qual.main([str(tmp_path), "--before", str(tmp_path / "none.json")]) == 2
    assert "could not run" in capsys.readouterr().out
