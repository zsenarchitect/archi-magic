"""apply_toposolid.py and toposolid_apply_plan.py with fake readers and probes (issue #167).

The vertex and floor geometry checks have their own tests (test_toposolid_*). These tests check the apply
logic: the digest, the re-check, one transaction, the readback against the preview, and rollback.
"""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest

from apply_fakes import ElementId, FakeDocument, make_db

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import toposolid_apply_plan as plan_lib  # noqa: E402

PROJECT = {"uid": "proj", "path_sha256": "1" * 64}
VERTICES = [[0.0, 0.0, 10.0], [10.0, 0.0, 11.0], [10.0, 10.0, 12.0]]


def alignment_baseline(blocked=False, same=False):
    rows = [{"point": 1, "requested_xy_ft": [0.0, 0.0], "before_ft": [0.0, 0.0, 10.0],
             "after_ft": [0.0, 0.0, 10.0 if same else 10.5], "support_distance_ft": 0.0},
            {"point": 2, "requested_xy_ft": [10.0, 0.0], "before_ft": [10.0, 0.0, 11.0],
             "after_ft": [10.0, 0.0, 11.0 if same else 11.25], "support_distance_ft": 0.0}]
    return {"document": PROJECT, "toposolid": {"id": "50", "uid": "topo"}, "vertices_ft": deepcopy(VERTICES),
            "alignment": {"support": {"kind": "edge", "id": "60"}, "tolerance_ft": 0.01, "blocked": blocked,
                          "rows": rows, "request": {"points_xy_ft": [[0, 0], [10, 0]], "support_reference": "r",
                                                    "tolerance_ft": 0.01}}}


def floor_baseline():
    return {"document": PROJECT, "region": {"id": "70", "uid": "region"}, "floor_type": {"id": "80", "uid": "ft"},
            "level": {"id": "90", "uid": "lv"}, "level_project_elevation_ft": 0.0,
            "profile_loops": [[{"kind": "line", "points_ft": [[0, 0], [1, 0]]}]]}


FLOOR_PLAN = {"baseline": None, "shape": {"boundary_ft": [[0, 0, 1]], "interior_ft": [], "split_lines_xy_ft": []},
              "floor_offset_ft": 0.5, "xy_tolerance_ft": 0.01, "area_tolerance_sqft": 0.1,
              "elevation_tolerance_ft": 0.01}


def floor_plan():
    return dict(deepcopy(FLOOR_PLAN), baseline=floor_baseline())


# ---------------------------------------------------------------- pure plan module

def test_digest_changes_with_any_value():
    plan = alignment_baseline()
    first = plan_lib.build_apply_input("alignment", {"baseline": plan})
    changed = deepcopy(plan)
    changed["alignment"]["rows"][0]["after_ft"][2] = 10.6
    second = plan_lib.build_apply_input("alignment", {"baseline": changed})
    assert first["approved_input_sha256"] != second["approved_input_sha256"]
    with pytest.raises(ValueError):
        plan_lib.check_apply_input(dict(first, plan={"baseline": changed}))
    assert plan_lib.check_apply_input(first)[0] == "alignment"


@pytest.mark.parametrize("kind,plan", [
    ("alignment", None),
    ("alignment", {"baseline": alignment_baseline(blocked=True)}),
    ("alignment", {"baseline": alignment_baseline(same=True)}),
    ("alignment", {"baseline": alignment_baseline(), "extra": 1}),
    ("floor", dict(floor_plan(), shape={"boundary_ft": []})),
    ("wall", {"baseline": {}}),
])
def test_plans_the_apply_must_not_run_are_refused(kind, plan):
    with pytest.raises(ValueError):
        plan_lib.build_apply_input(kind, plan)


def test_expected_vertices_move_only_the_reviewed_rows_in_z():
    rows = alignment_baseline()["alignment"]["rows"]
    after = plan_lib.expected_vertices(VERTICES, rows)
    assert after == [[0.0, 0.0, 10.5], [10.0, 0.0, 11.25], [10.0, 10.0, 12.0]]
    assert plan_lib.vertex_problems(after, deepcopy(after), 1e-7) == []
    moved = deepcopy(after)
    moved[2][2] += 0.5
    assert len(plan_lib.vertex_problems(after, moved, 1e-7)) == 1
    assert plan_lib.vertex_problems(after, after[:2], 1e-7)


def test_command_line_prints_the_apply_input(tmp_path):
    source = tmp_path / "probe.json"
    source.write_text(json.dumps({"baseline": alignment_baseline()}))
    done = subprocess.run([sys.executable, str(SCRIPTS / "toposolid_apply_plan.py"), "alignment", str(source)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["mode"] == "alignment"
    bad = subprocess.run([sys.executable, str(SCRIPTS / "toposolid_apply_plan.py"), "floor", str(source)],
                         capture_output=True, text=True)
    assert bad.returncode == 2


# ---------------------------------------------------------------- apply script

class Rig(object):
    def __init__(self, monkeypatch):
        self.doc = FakeDocument()
        self.doc.PathName = "model.rvt"
        self.doc.state = {"vertices": deepcopy(VERTICES), "floors": 0}
        self.drift = None          # the terrain differs from the baseline
        self.miss = False          # the native alignment does not reach the target
        self.disturb = False       # another vertex moves
        self.modify_extra = False  # Revit reports another modified element
        self.floor_matches = True
        self.floor_modifies = False
        self.valid_boundary = True
        rig = self

        vertices = ModuleType("read_toposolid_vertices")
        vertices.element_id = lambda value, label: ElementId(int(value))
        vertices.project_identity = lambda document: PROJECT

        def read_vertices(document, args):
            snap = alignment_baseline()
            snap["vertices_ft"] = sorted(deepcopy(rig.doc.state["vertices"]))
            for row in snap["alignment"]["rows"]:
                row["before_ft"] = [v for v in snap["vertices_ft"] if v[:2] == row["before_ft"][:2]][0]
            if rig.drift:
                snap["vertices_ft"][2][2] += 1.0
            return {"status": "ok", "snapshot_json": json.dumps(snap)}

        vertices.read_vertices = read_vertices

        align = ModuleType("probe_toposolid_alignment")

        def measure_alignment(document, terrain_id, rows, points, tolerance):
            out = []
            for row in rows:
                for v in rig.doc.state["vertices"]:
                    if v[:2] == row["before_ft"][:2]:
                        v[2] = row["after_ft"][2] + (0.2 if rig.miss else 0.0)
                        out.append({"point": row["point"], "position_ft": list(v),
                                    "elevation_error_ft": 0.2 if rig.miss else 0.0})
            if rig.disturb:
                rig.doc.state["vertices"][2][2] += 3.0
            rig.doc.pending["modified"] = [int(terrain_id.Value)] + ([999] if rig.modify_extra else [])
            return out

        align.measure_alignment = measure_alignment

        offset = ModuleType("probe_toposolid_vertex_offset")
        offset.TOLERANCE_FT = 1e-7

        conv = ModuleType("probe_toposolid_floor_conversion")
        conv.check_shape = lambda source, shape: None
        conv.profile_at_level = lambda loops, elevation: ["profile"]
        conv.shape_floor = lambda document, floor, shape: None

        region = ModuleType("read_toposolid_floor_region")
        region.read_region = lambda document, request: {"snapshot_json": json.dumps(floor_baseline())}
        region.read_floor = lambda document, request: {"snapshot_json": json.dumps({"floor": {"id": "300"}})}

        grade = ModuleType("toposolid_grade_check")
        grade.compare_conversion = lambda *a: {"matches_floor": rig.floor_matches}

        db = make_db(self.doc)

        class Floor(object):
            @staticmethod
            def Create(document, profiles, floor_type, level):
                rig.doc.state["floors"] += 1
                rig.doc.pending["added"] += [300, 301]
                if rig.floor_modifies:
                    rig.doc.pending["modified"].append(50)
                floor = NS(Id=ElementId(300))
                param = NS(IsReadOnly=False, StorageType="Double", Set=lambda v: True, AsDouble=lambda: 0.5)
                floor.get_Parameter = lambda key: param
                return floor

        db.DB.Floor = Floor
        db.DB.BoundaryValidation = NS(IsValidHorizontalBoundary=lambda profiles: rig.valid_boundary)
        db.DB.BuiltInParameter = NS(FLOOR_HEIGHTABOVELEVEL_PARAM=1)
        db.DB.StorageType = NS(Double="Double")
        for name, module in (("read_toposolid_vertices", vertices), ("probe_toposolid_alignment", align),
                             ("probe_toposolid_vertex_offset", offset), ("probe_toposolid_floor_conversion", conv),
                             ("read_toposolid_floor_region", region), ("toposolid_grade_check", grade),
                             ("pyrevit.api", db)):
            monkeypatch.setitem(sys.modules, name, module)
        for name in ("apply_toposolid", "apply_guard"):
            sys.modules.pop(name, None)

    def run(self, kind, plan, digest=None):
        args = plan_lib.build_apply_input(kind, plan)
        if digest is not None:
            args["approved_input_sha256"] = digest
        values = runpy.run_path(str(SCRIPTS / "apply_toposolid.py"),
                                init_globals={"doc": self.doc, "inputs": args})
        return values["result"]


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


def test_alignment_commits_once_and_moves_only_the_reviewed_vertices(rig):
    result = rig.run("alignment", {"baseline": alignment_baseline()})
    assert result["status"] == "applied"
    assert result["vertices"] == [[0.0, 0.0, 10.5], [10.0, 0.0, 11.25], [10.0, 10.0, 12.0]]
    assert rig.doc.log == ["transaction started", "commit", "group assimilated"]


def test_alignment_with_a_changed_terrain_is_stale(rig):
    rig.drift = True
    with pytest.raises(ValueError) as stopped:
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert "stale" in str(stopped.value)
    assert rig.doc.log == []


def test_wrong_digest_or_other_project_stops_before_any_transaction(rig):
    with pytest.raises(ValueError):
        rig.run("alignment", {"baseline": alignment_baseline()}, digest="0" * 64)
    other = alignment_baseline()
    other["document"] = {"uid": "other", "path_sha256": "2" * 64}
    with pytest.raises(ValueError):
        rig.run("alignment", {"baseline": other})
    rig.doc.IsReadOnly = True
    with pytest.raises(ValueError):
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert rig.doc.log == []


def test_a_vertex_that_misses_the_support_rolls_back(rig):
    rig.miss = True
    with pytest.raises(ValueError) as stopped:
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert "rolled_back" in str(stopped.value)
    assert rig.doc.state["vertices"] == VERTICES


def test_another_vertex_moving_rolls_back(rig):
    rig.disturb = True
    with pytest.raises(ValueError):
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert rig.doc.state["vertices"] == VERTICES


def test_an_unreviewed_modified_element_rolls_back(rig):
    rig.modify_extra = True
    with pytest.raises(ValueError) as stopped:
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert "modified" in str(stopped.value)
    assert rig.doc.state["vertices"] == VERTICES


def test_failed_rollback_is_unresolved(rig):
    rig.miss = True
    rig.doc.rollback_failure = True
    with pytest.raises(ValueError) as stopped:
        rig.run("alignment", {"baseline": alignment_baseline()})
    assert "transaction_unresolved" in str(stopped.value)


def test_floor_commits_once_when_it_matches_the_terrain(rig):
    result = rig.run("floor", floor_plan())
    assert result["status"] == "applied" and result["floor"] == {"id": "300"}
    assert rig.doc.state["floors"] == 1
    assert rig.doc.log == ["transaction started", "commit", "group assimilated"]


def test_floor_that_does_not_match_rolls_back(rig):
    rig.floor_matches = False
    with pytest.raises(ValueError) as stopped:
        rig.run("floor", floor_plan())
    assert "does not match the Toposolid" in str(stopped.value)
    assert rig.doc.state["floors"] == 0


def test_floor_that_modifies_another_element_rolls_back(rig):
    rig.floor_modifies = True
    with pytest.raises(ValueError):
        rig.run("floor", floor_plan())
    assert rig.doc.state["floors"] == 0


def test_floor_with_an_invalid_boundary_stops_before_any_transaction(rig):
    rig.valid_boundary = False
    with pytest.raises(ValueError) as stopped:
        rig.run("floor", floor_plan())
    assert "stale" in str(stopped.value)
    assert rig.doc.log == []


def test_a_flat_terrain_floor_plan_with_an_empty_shape_is_accepted():
    flat = dict(floor_plan(), shape={"boundary_ft": [], "interior_ft": [], "split_lines_xy_ft": []})
    built = plan_lib.build_apply_input("floor", flat)
    assert plan_lib.check_apply_input(built)[0] == "floor"
