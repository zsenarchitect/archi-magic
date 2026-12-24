"""MEP system type assignment (issue #186): preview and guarded apply with a fake Revit."""
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS

import pytest

import apply_fakes as fakes

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from mep_system_type_preview import main, plan  # noqa: E402

CATEGORY = NS(OST_DuctCurves=-1, OST_PipeCurves=-2, OST_DuctSystem=-3, OST_PipingSystem=-4)


def run(number, **extra):
    row = {"id": number, "category": "Ducts", "system_type": None, "system": None, "connected": False,
           "in_group": False, "status": "NotOwned"}
    row.update(extra)
    return row


def read_result(rows):
    return {"document": "Fixture", "escaped": False, "elements": rows,
            "system_types": [{"id": 30, "domain": "Ducts", "name": "Supply Air"},
                             {"id": 31, "domain": "Pipes", "name": "Domestic Cold Water"}]}


def test_clean_scope_has_no_step_and_no_skip():
    preview = plan(read_result([]), "Supply Air")
    assert preview["steps"] == [] and preview["blocked"]
    assert [w["text"] for w in preview["warnings"]] == ["No open, isolated run can take this system type."]


def test_seeded_runs_give_exact_steps_and_skip_reasons():
    preview = plan(read_result([
        run(1), run(2, connected=True), run(3, in_group=True), run(4, status="OwnedByOtherUser"),
        run(5, system_type=30, system=90), run(6, connected=None), run(7, category="Pipes"),
        run(8, system_type=40, system=91),
    ]), "30")
    assert preview["steps"] == [
        {"id": 1, "before_type": None, "before_system": None, "after_type": 30},
        {"id": 8, "before_type": 40, "before_system": 91, "after_type": 30},
    ]
    assert [(w["row"], w["text"], w["blocking"]) for w in preview["warnings"]] == [
        (2, "Skipped: connected: change the System Type of the network in Revit.", False),
        (3, "Skipped: in a group.", False),
        (4, "Skipped: borrowed by another user.", False),
        (5, "Skipped: already has this system type.", False),
        (6, "Skipped: Revit gave no connector state.", False),
    ]
    assert preview["after"] == [[1, "Ducts", 30], [8, "Ducts", 30]] and not preview["blocked"]


def test_cli_rejects_an_unknown_system_type(tmp_path, capsys):
    path, out = tmp_path / "read.json", tmp_path / "preview.json"
    path.write_text(json.dumps({"response": {"result": read_result([run(1)])}}))
    assert main(["--read", str(path), "--system-type", "Exhaust", "--out", str(out)]) == 2
    assert not out.exists()
    assert main(["--read", str(path), "--system-type", "Supply Air", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["ownership_ids"] == [1]


def element(number, category):
    return NS(Id=fakes.ElementId(number), Category=NS(Id=fakes.ElementId(category)))


@pytest.fixture
def revit(monkeypatch):
    document = fakes.FakeDocument()
    api = fakes.make_db(document)
    api.DB.BuiltInCategory = CATEGORY
    system = ModuleType("System")
    system.Int64 = int
    for name, module in (("System", system), ("pyrevit", ModuleType("pyrevit")), ("pyrevit.api", api)):
        monkeypatch.setitem(sys.modules, name, module)
    for name in ("read_mep_system_types", "apply_mep_system_type", "apply_guard"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    apply = importlib.import_module("apply_mep_system_type")
    document.state = {1: run(1), 2: run(2, system_type=40, system=91)}
    document.elements = {91: element(91, -3)}
    document.fault = None

    def set_type(number):
        def setter(type_id):
            new = 500 + number
            document.elements[new] = element(new, -3)
            document.elements[new].GetTypeId = lambda: type_id
            row = document.state[number]
            if row["system"] is not None:
                document.pending["deleted"].append(row["system"])
            document.pending["added"].append(new)
            row.update(system_type=type_id.Value, system=new)
            if document.fault == "extra_delete":
                document.pending["deleted"].append(777)
            if document.fault == "extra_add":
                document.elements[888] = element(888, -1)
                document.pending["added"].append(888)
            if document.fault == "setter":
                raise RuntimeError("Revit refused the type")
        return setter

    for number in (1, 2):
        document.elements[number] = NS(SetSystemType=set_type(number))

    def read(doc, ids):
        return dict(read_result([dict(doc.state[number]) for number in ids]))

    monkeypatch.setattr(apply.reader, "read", read)
    return apply, document


def test_apply_assigns_every_reviewed_run(revit):
    apply, document = revit
    preview = plan(read_result([dict(row) for row in document.state.values()]), "Supply Air")
    assert apply.apply_preview(document, preview) == {"rows": [[1, "Ducts", 30], [2, "Ducts", 30]],
                                                      "steps_applied": 2}


@pytest.mark.parametrize("fault,message", [
    ("stale", "Model changed since the preview. Element 1 differs."),
    ("extra_delete", "deleted elements other than the previous systems"),
    ("extra_add", "added elements other than one ducts system"),
    ("setter", "Revit refused the type"),
])
def test_apply_leaves_no_change_on_a_fault(revit, fault, message):
    apply, document = revit
    preview = plan(read_result([dict(row) for row in document.state.values()]), "Supply Air")
    if fault == "stale":
        document.state[1]["connected"] = True
    document.fault = fault
    before = {key: dict(value) for key, value in document.state.items()}
    with pytest.raises(ValueError, match=message):
        apply.apply_preview(document, preview)
    assert document.state == before
