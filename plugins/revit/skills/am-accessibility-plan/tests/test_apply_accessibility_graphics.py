"""Run apply_accessibility_graphics.py and read_drawn_graphics.py against a small fake Revit API."""
import json
import math
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
FIXTURES = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import accessibility_checks as chk  # noqa: E402
import draw_plan as dp  # noqa: E402

APPLY = SCRIPTS / "apply_accessibility_graphics.py"
READ = SCRIPTS / "read_drawn_graphics.py"


class Eid(object):
    def __init__(self, value):
        self.Value = value


class XYZ(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z

    def DistanceTo(self, other):
        return math.sqrt((self.X - other.X) ** 2 + (self.Y - other.Y) ** 2 + (self.Z - other.Z) ** 2)


class Line(object):
    def __init__(self, a, b):
        self.a, self.b = a, b

    @staticmethod
    def CreateBound(a, b):
        return Line(a, b)

    def GetEndPoint(self, i):
        return self.a if i == 0 else self.b


class Param(object):
    def __init__(self):
        self.value, self.IsReadOnly = None, False

    def AsString(self):
        return self.value

    def Set(self, value):
        self.value = value
        return True


class Base(object):
    def __init__(self, doc):
        doc.counter += 1
        self.Id = Eid(doc.counter)
        self._comment = Param()
        doc.elements[doc.counter] = self
        self.OwnerViewId = None

    def get_Parameter(self, key):
        return self._comment if key == "COMMENTS" else None


class View(object):
    IsTemplate = False

    def __init__(self, i, view_type, name="View", level=None, scale=48):
        self.Id, self.ViewType, self.Name = Eid(i), view_type, name
        self.GenLevel, self.Scale = level, scale
        self.Origin = XYZ(0.0, 0.0, 0.0 if level is None else 0.0)
        self.RightDirection, self.UpDirection = XYZ(1.0, 0.0, 0.0), XYZ(0.0, 1.0, 0.0)


class ViewPlan(View):
    pass


class DetailCurve(Base):
    def __init__(self, doc, view, line):
        Base.__init__(self, doc)
        self.OwnerViewId, self.line, self.LineStyle = view.Id, line, None

    @property
    def GeometryCurve(self):
        return self.line


class FamilyInstance(Base):
    def __init__(self, doc, view, point, symbol):
        Base.__init__(self, doc)
        self.OwnerViewId, self.Location, self.Symbol = view.Id, NS(Point=point), symbol


class TextNote(Base):
    def __init__(self, doc, view_id, point, text, type_id):
        Base.__init__(self, doc)
        self.OwnerViewId, self.Coord, self.Text, self._type = Eid(view_id.Value), point, text, type_id

    def GetTypeId(self):
        return self._type

    @staticmethod
    def Create(doc, view_id, point, text, type_id):
        return TextNote(doc, view_id, point, text, type_id)


class FamilySymbol(object):
    def __init__(self, i, family, name, active=True, placement="ViewBased"):
        self.Id, self.FamilyName, self.Name, self.IsActive = Eid(i), family, name, active
        self.Family = NS(FamilyPlacementType=placement)
        self.activated = False

    def Activate(self):
        self.IsActive = self.activated = True


class TextNoteType(object):
    def __init__(self, i, name):
        self.Id, self.Name = Eid(i), name


class Sub(object):
    def __init__(self, name):
        self.Name, self.style = name, NS(Name=name)

    def GetGraphicsStyle(self, kind):
        return self.style


class Collector(object):
    def __init__(self, doc, view_id=None):
        self._doc, self._view = doc, view_id
        self._items = None

    def OfClass(self, cls):
        self._items = [e for e in self._doc.elements.values() if isinstance(e, cls)]
        return self

    def WhereElementIsNotElementType(self):
        if self._items is None:
            self._items = [e for e in self._doc.elements.values()
                           if self._view is None or (getattr(e, "OwnerViewId", None) is not None and e.OwnerViewId.Value == self._view.Value)]
        return self

    def __iter__(self):
        return iter(self._items or [])


class FakeDoc(object):
    def __init__(self):
        self.counter, self.elements, self.Title, self.IsWorkshared = 100, {}, "Example Model", False
        self.level = NS(Name="Level 1")
        self.plan = View(500, "FloorPlan", level=self.level)
        self.plan.__class__ = ViewPlan
        self.legend = View(600, "Legend", scale=48)
        for v in (self.plan, self.legend):
            self.elements[v.Id.Value] = v
        subs = [Sub(n) for n in ("Route", "Clear", "Clear Fail")]
        self.Settings = NS(Categories=NS(get_Item=lambda cat: NS(SubCategories=subs)))
        self.symbol = FamilySymbol(900, "Access Symbol", "Standard")
        self.text_type = TextNoteType(901, "Note")
        for e in (self.symbol, self.text_type):
            self.elements[e.Id.Value] = e
        self.Create = NS(NewDetailCurve=self._curve, NewFamilyInstance=self._instance)
        self.fail_at = None

    def _curve(self, view, line):
        return DetailCurve(self, view, line)

    def _instance(self, point, symbol, view):
        return FamilyInstance(self, view, point, symbol)

    def GetElement(self, element_id):
        return self.elements.get(element_id.Value)

    def Regenerate(self):
        pass


class Transaction(object):
    log = []

    def __init__(self, doc, name):
        self.doc, self.started, self.ended = doc, False, False
        self.before = None

    def Start(self):
        self.started, self.before = True, dict(self.doc.elements)
        Transaction.log.append("start")

    def Commit(self):
        self.ended = True
        Transaction.log.append("commit")

    def RollBack(self):
        self.doc.elements.clear()
        self.doc.elements.update(self.before)
        self.ended = True
        Transaction.log.append("rollback")

    def HasStarted(self):
        return self.started

    def HasEnded(self):
        return self.ended


def make_db():
    return NS(
        ViewPlan=ViewPlan, View=View, DetailCurve=DetailCurve, FamilyInstance=FamilyInstance, TextNote=TextNote,
        FamilySymbol=FamilySymbol, TextNoteType=TextNoteType, ElementId=lambda n: Eid(n), XYZ=XYZ, Line=Line,
        Transaction=Transaction, FilteredElementCollector=lambda doc, view_id=None: Collector(doc, view_id),
        BuiltInCategory=NS(OST_Lines="lines"), GraphicsStyleType=NS(Projection="proj"),
        BuiltInParameter=NS(ALL_MODEL_INSTANCE_COMMENTS="COMMENTS"),
        Element=NS(Name=NS(GetValue=lambda e: e.Name)),
        WorksharingUtils=NS(GetCheckoutStatus=lambda doc, i: "NotOwned"))


@pytest.fixture()
def rig(monkeypatch):
    db = make_db()
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    doc = FakeDoc()
    Transaction.log = []

    def go(script, inputs):
        return runpy.run_path(str(script), init_globals={"doc": doc, "inputs": inputs})["result"]
    go.doc = doc
    return go


@pytest.fixture()
def plan():
    read = json.loads((FIXTURES / "plan_geometry.json").read_text(encoding="utf-8"))
    checks = chk.run_checks(read, chk.load_config(), "Level 1", ["101"])
    return dp.build_plan(read, checks, {
        "plan_view_id": 500, "level": "Level 1", "parts": ["route", "clearance", "symbols", "legend"],
        "route_line_style": "Route", "clearance_line_style": "Clear", "clearance_fail_line_style": "Clear Fail",
        "symbol_family": "Access Symbol", "symbol_type": "Standard", "symbol_room_regex": "office",
        "legend_view_id": 600, "legend_text_type": "Note", "entrance_doors": ["4"]})


def test_unconfirmed_entrance_doors_stop_before_any_change(rig, plan):
    for value in (False, None):
        loose = json.loads(json.dumps(plan))
        loose["entrance_confirmed"] = value
        before = dict(rig.doc.elements)
        with pytest.raises(ValueError, match="entrance doors are not confirmed"):
            rig(APPLY, {"plan": loose})
        assert rig.doc.elements == before and Transaction.log == []
    # a plan without entrance items needs no confirmation
    none = json.loads(json.dumps(plan))
    none["items"] = [i for i in none["items"] if not (i["key"].startswith("route:entry:")
                                                      or i["key"].startswith("symbol:door:"))]
    none["entrance_confirmed"] = False
    assert rig(APPLY, {"plan": none})["status"] == "ok"


def test_happy_path_draws_every_key_and_writes_the_receipt(rig, plan, tmp_path):
    target = tmp_path / "receipt.json"
    out = rig(APPLY, {"plan": plan, "receipt_path": str(target)})
    assert out["status"] == "ok" and out["keys"] == len(plan["items"])
    receipt = json.loads(out["receipt_json"])
    assert json.loads(target.read_text(encoding="utf-8")) == receipt
    assert [c["key"] for c in receipt["created"]] == [i["key"] for i in plan["items"]]
    assert out["elements"] == sum(dp.expected_elements(i) for i in plan["items"])
    assert Transaction.log == ["start", "commit"]
    assert receipt["plan_sha256"] == plan["plan_sha256"] and receipt["activated"] == []
    view_ids = set(c["view_id"] for c in receipt["created"])
    assert view_ids == {500, 600}
    first = rig.doc.elements[receipt["created"][0]["ids"][0]]
    assert first.LineStyle.Name == "Route" and first._comment.value == "am-access:" + plan["items"][0]["key"]


def test_end_to_end_with_the_read_back_and_verify(rig, plan):
    out = rig(APPLY, {"plan": plan})
    receipt = json.loads(out["receipt_json"])
    ids = [i for c in receipt["created"] for i in c["ids"]]
    back = rig(READ, {"ids": ids})
    rows = json.loads(back["verification_json"])["rows"]
    assert len(rows) == len(ids) and all(r["exists"] for r in rows)

    def run(run_id, mode, decision, payload, **kw):
        base = {"run_id": run_id, "mode": mode, "decision": decision, "status": "ok", "exit_code": 0,
                "approval": kw.get("approval"), "result_truncated": False, "error": None, "failures": [],
                "dialogs": [], "blocked": None, "warnings": [], "unclosed_documents": [],
                "changes": {"other_documents": [], "added_count": len(ids), "modified_count": 0,
                            "deleted_count": 0, "added_ids": ids, "modified_ids": []}, "result": payload}
        if mode == "query":
            base["changes"].update(added_count=0, added_ids=[])
        return base
    dry = run("a", "dry_run", "rolled_back", {"status": "ok", "receipt_json": out["receipt_json"]})
    real = run("b", "modify", "committed", {"status": "ok", "receipt_json": out["receipt_json"]}, approval="user")
    fresh = run("c", "query", "rolled_back", back)
    result = dp.verify_outcome(plan, dry, real, fresh)
    assert result["elements"] == len(ids) and result["checked"] == len(ids)
    fresh["result"] = dict(back, verification_json=json.dumps(
        {"kind": "accessibility-draw-readback", "rows": [dict(r, exists=False) if r["id"] == ids[0] else r
                                                         for r in rows]}))
    with pytest.raises(dp.DrawError, match="not in the model"):
        dp.verify_outcome(plan, dry, real, fresh)


def test_missing_line_style_stops_and_changes_nothing(rig, plan):
    plan = json.loads(json.dumps(plan))
    for item in plan["items"]:
        if item["kind"] == "route_line":
            item["style"] = "Dashed Route"
    before = dict(rig.doc.elements)
    with pytest.raises(ValueError, match="Line style 'Dashed Route' is not in the model"):
        rig(APPLY, {"plan": plan})
    assert rig.doc.elements == before and Transaction.log == []


def test_missing_symbol_text_type_or_wrong_symbol_stops(rig, plan):
    del rig.doc.elements[900]
    with pytest.raises(ValueError, match="Load the family first"):
        rig(APPLY, {"plan": plan})
    rig.doc.symbol = FamilySymbol(900, "Access Symbol", "Standard", placement="OneLevelBased")
    rig.doc.elements[900] = rig.doc.symbol
    with pytest.raises(ValueError, match="view-based"):
        rig(APPLY, {"plan": plan})
    rig.doc.symbol = FamilySymbol(900, "Access Symbol", "Standard")
    rig.doc.elements[900] = rig.doc.symbol
    del rig.doc.elements[901]
    with pytest.raises(ValueError, match="Text note type 'Note'"):
        rig(APPLY, {"plan": plan})
    assert Transaction.log == []


def test_missing_or_wrong_view_stops(rig, plan):
    gone = json.loads(json.dumps(plan))
    gone["view"]["id"] = 12345
    with pytest.raises(ValueError, match="does not exist or is not a plan view"):
        rig(APPLY, {"plan": gone})
    wrong_level = json.loads(json.dumps(plan))
    wrong_level["level"] = "Level 2"
    with pytest.raises(ValueError, match="belongs to level 'Level 1'"):
        rig(APPLY, {"plan": wrong_level})
    template = rig.doc.plan
    template.IsTemplate = True
    with pytest.raises(ValueError, match="view template"):
        rig(APPLY, {"plan": plan})
    template.IsTemplate = False
    no_legend = json.loads(json.dumps(plan))
    no_legend["legend_view"]["id"] = 500            # a plan view is not a legend view
    with pytest.raises(ValueError, match="never creates a legend view"):
        rig(APPLY, {"plan": no_legend})
    assert Transaction.log == []


def test_a_second_run_with_the_same_keys_stops(rig, plan, tmp_path):
    rig(APPLY, {"plan": plan})
    count = len(rig.doc.elements)
    with pytest.raises(ValueError, match="Already drawn"):
        rig(APPLY, {"plan": plan})
    assert len(rig.doc.elements) == count
    target = tmp_path / "r.json"
    target.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="receipt file exists"):
        rig(APPLY, {"plan": plan, "receipt_path": str(target)})


def test_error_in_the_middle_rolls_back_and_nothing_existing_changes(rig, plan):
    bad = json.loads(json.dumps(plan))
    bad["items"][2]["points"] = [[1.0, 1.0], [1.0, 1.0]]       # a zero-length line
    before = dict(rig.doc.elements)
    with pytest.raises(ValueError, match="shorter than"):
        rig(APPLY, {"plan": bad})
    assert rig.doc.elements == before and Transaction.log == ["start", "rollback"]


def test_inactive_symbol_is_activated_and_listed(rig, plan):
    rig.doc.symbol.IsActive = False
    receipt = json.loads(rig(APPLY, {"plan": plan})["receipt_json"])
    assert receipt["activated"] == [900] and rig.doc.symbol.activated


def test_relative_receipt_path_and_wrong_document_stop(rig, plan):
    with pytest.raises(ValueError, match="absolute"):
        rig(APPLY, {"plan": plan, "receipt_path": "receipt.json"})
    other = json.loads(json.dumps(plan))
    other["document"] = "Another Model"
    with pytest.raises(ValueError, match="active model"):
        rig(APPLY, {"plan": other})


def test_legend_sizes_scale_with_the_legend_view(rig, plan):
    receipt = json.loads(rig(APPLY, {"plan": plan})["receipt_json"])
    assert receipt["legend_scale"] == 48.0
    entry = [c for c in receipt["created"] if c["key"] == "legend:route"][0]
    line, note = [rig.doc.elements[i] for i in entry["ids"]]
    assert abs(line.line.b.X - 1.0 * 48 / 12.0) < 1e-9          # 1.0 paper inch at 1:48 is 4 ft
    assert note.Text == "Accessible route"


def test_a_second_run_stops_when_detail_lines_have_no_comments_parameter(rig, plan, monkeypatch):
    # Live (Revit 2026): a detail line has no Comments parameter, so no key is written on it.
    monkeypatch.setattr(DetailCurve, "get_Parameter", lambda self, key: None)
    rig(APPLY, {"plan": plan})
    count = len(rig.doc.elements)
    keyless = json.loads(json.dumps(plan))
    keyless["items"] = [i for i in keyless["items"] if i["kind"] in ("route_line", "clearance_box")]
    with pytest.raises(ValueError, match="Already drawn"):
        rig(APPLY, {"plan": keyless})
    assert len(rig.doc.elements) == count
