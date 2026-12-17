"""Offline tests for the Keep/Discard spec family wrapper.

Geometry creation and load/place readback are covered by the rollback probe
tests. These tests fake the DB transaction group and the sibling modules,
and check the wrapper: confirmed-table gates, assimilate on success, and
rollback on failure, for both build_family and load_place modes.
"""

import hashlib
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

METADATA = {"PDF Source File": "Equipment.pdf", "PDF Source Pages": "1",
            "PDF Source SHA256": "a" * 64, "PDF Product": "Equipment",
            "PDF Variant": "AB"}


def load(monkeypatch, tmp_path, fault=None):
    calls = []
    states = NS(Started="started", Committed="committed", RolledBack="rolled_back",
                Uninitialized="new")

    class Scope:
        def __init__(self, _document, name):
            self.state = states.Uninitialized
            calls.append(("scope", name))

        def Start(self):
            self.state = states.Started
            calls.append("start")
            return self.state

        def GetStatus(self):
            return self.state

        def Commit(self):
            calls.append("commit")
            self.state = states.Committed
            return self.state

        def Assimilate(self):
            calls.append("assimilate")
            self.state = states.Committed
            return self.state

        def RollBack(self):
            calls.append("rollback")
            self.state = states.RolledBack
            return self.state

        def Dispose(self):
            pass

    api = ModuleType("pyrevit.api")
    api.DB = NS(Transaction=Scope, TransactionGroup=Scope, TransactionStatus=states)
    monkeypatch.setitem(sys.modules, "pyrevit.api", api)

    def stub(name, **attrs):
        module = ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        monkeypatch.setitem(sys.modules, name, module)

    def prepare(document, args, require_constraints=False):
        calls.append(("prepare", require_constraints))
        if require_constraints and "constraint_view" not in args:
            raise ValueError("Supply the constraint view.")
        return {"dimensions": [1.0, 2.0, 3.0], "metadata": dict(METADATA)}

    def build(document, prepared, created):
        calls.append("build")
        created.extend([NS(Value=10), NS(Value=11)])
        if fault == "build_failure":
            raise ValueError("bounds differ")
        width = 1.5 if fault == "table_mismatch" else 1.0
        return {"geometry": {"min_ft": [0, 0, 0], "max_ft": [width, 2.0, 3.0]},
                "clearance_geometry": None, "flexed_geometry": {},
                "flexed_clearance": {}, "source_parameters": dict(METADATA)}

    stub("probe_spec_family_box", AXES=("width", "depth", "height"), TOLERANCE_FT=1e-7,
         build=build, prepare=prepare,
         specification=lambda text, digest: ([1.0, 2.0, 3.0], {"kind": "spec"}))

    def validate_request(document, request):
        calls.append("validate_request")
        verified = dict(request["verified_rfa"])
        return (request["baseline"], request["type_name"],
                request["placement_level_relative_ft"], verified, b"fixture RFA")

    def load_and_place(document, path, baseline, type_name, coordinates, verified, created):
        calls.append("load_and_place")
        assert Path(path).read_bytes() == b"fixture RFA"
        created.extend([NS(Value=20), NS(Value=21), NS(Value=22)])
        if fault == "place_failure":
            raise ValueError("placement differs")
        return {"dimensions_ft": {"width": 1.0, "depth": 2.0, "height": 3.0},
                "source_parameters": dict(METADATA), "instance_uid": "instance"}

    stub("probe_spec_family_placement", load_and_place=load_and_place,
         validate_request=validate_request)
    stub("spec_family_source_parameters", source_values=lambda spec: dict(METADATA))
    monkeypatch.delitem(sys.modules, "apply_spec_family", raising=False)
    import apply_spec_family
    monkeypatch.setattr(apply_spec_family, "require_ask",
                        lambda context: calls.append(("require_ask", context)))
    document = NS(IsModifiable=False, GetElement=lambda identifier: object())
    return apply_spec_family, document, calls


def build_args():
    return {"mode": "build_family", "baseline": {}, "specification_json": "{}",
            "specification_sha256": "spec-digest",
            "constraint_view": {"id": "20", "uid": "plan"}}


def place_args(tmp_path, fault=None):
    rfa = tmp_path / "equipment.rfa"
    rfa.write_bytes(b"fixture RFA")
    verified = {"specification_sha256": "other" if fault == "wrong_table" else "spec-digest",
                "dimensions_ft": {"width": 1.0, "depth": 2.0, "height": 3.0},
                "source_parameters": dict(METADATA)}
    if fault == "receipt_mismatch":
        verified["dimensions_ft"] = {"width": 9.0, "depth": 2.0, "height": 3.0}
    return {"mode": "load_place", "baseline": {}, "type_name": "Reviewed",
            "rfa_path": str(rfa),
            "rfa_sha256": hashlib.sha256(b"fixture RFA").hexdigest(),
            "placement_level_relative_ft": [3, 4, 2.5], "verified_rfa": verified,
            "specification_json": "{}", "specification_sha256": "spec-digest"}


def test_build_family_assimilates_after_table_readback(monkeypatch, tmp_path):
    module, document, calls = load(monkeypatch, tmp_path)
    result = module.apply(document, build_args(), "context")
    assert result["status"] == "awaiting_bridge_decision"
    assert result["mode"] == "build_family"
    assert result["dimensions_ft"] == {"width": 1.0, "depth": 2.0, "height": 3.0}
    assert result["source_parameters"] == METADATA
    assert ("prepare", True) in calls
    assert calls.index("build") < calls.index("commit") < calls.index("assimilate")
    assert "rollback" not in calls


def test_build_family_requires_constraint_view(monkeypatch, tmp_path):
    module, document, calls = load(monkeypatch, tmp_path)
    args = build_args()
    del args["constraint_view"]
    with pytest.raises(ValueError, match="constraint view"):
        module.apply(document, args, "context")
    assert "start" not in calls


@pytest.mark.parametrize("fault", ["build_failure", "table_mismatch"])
def test_build_failure_rolls_back_and_raises(monkeypatch, tmp_path, fault):
    module, document, calls = load(monkeypatch, tmp_path, fault)
    with pytest.raises(ValueError):
        module.apply(document, build_args(), "context")
    assert "assimilate" not in calls and "rollback" in calls


def test_load_place_assimilates_after_table_readback(monkeypatch, tmp_path):
    module, document, calls = load(monkeypatch, tmp_path)
    result = module.apply(document, place_args(tmp_path), "context")
    assert result["status"] == "awaiting_bridge_decision"
    assert result["mode"] == "load_place"
    assert result["placement"]["instance_uid"] == "instance"
    assert calls.index("load_and_place") < calls.index("commit") < calls.index("assimilate")
    assert "rollback" not in calls


@pytest.mark.parametrize("fault,message", [
    ("wrong_table", "different confirmed table"),
    ("receipt_mismatch", "width dimension differs"),
])
def test_load_place_table_gates_stop_before_transaction(monkeypatch, tmp_path, fault, message):
    module, document, calls = load(monkeypatch, tmp_path, fault)
    with pytest.raises(ValueError, match=message):
        module.apply(document, place_args(tmp_path, fault), "context")
    assert "start" not in calls and "load_and_place" not in calls


def test_place_failure_rolls_back_and_raises(monkeypatch, tmp_path):
    module, document, calls = load(monkeypatch, tmp_path, "place_failure")
    with pytest.raises(ValueError, match="placement differs"):
        module.apply(document, place_args(tmp_path), "context")
    assert "assimilate" not in calls and "rollback" in calls


def test_unknown_mode_stops(monkeypatch, tmp_path):
    module, document, calls = load(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="build_family"):
        module.apply(document, {"mode": "read"}, "context")
    assert not calls
