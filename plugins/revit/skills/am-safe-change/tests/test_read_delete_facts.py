"""read_delete_facts.py (issue #428) with small fake Revit objects, and its fit with
side_effects.label_deletes(). Checks the Python logic only, not Revit behaviour."""
import os
import sys
import types
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "read_delete_facts.py")
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "lib"))
import side_effects as se  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _restore_modules():
    saved = dict((k, sys.modules.get(k)) for k in ("pyrevit", "pyrevit.api"))
    yield
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v


class FamilySymbol(object):
    def __init__(self, i, family):
        self.Id = NS(Value=i)
        self.Family = family
        self.Category = NS(Name="Detail Items")


class FamilyInstance(object):
    def __init__(self, i, host=None):
        self.Id = NS(Value=i)
        self.Host = host
        self.Category = NS(Name="Electrical Fixtures")


class Wall(object):
    def __init__(self, i):
        self.Id = NS(Value=i)
        self.Category = NS(Name="Walls")


def run(elements, users, ids):
    """elements: id -> object; users: symbol id -> count."""
    db = types.ModuleType("pyrevit.api")

    class ElementId(object):
        def __init__(self, v):
            self.Value = int(v)

    class _Name(object):
        @staticmethod
        def GetValue(el):
            return "name%d" % el.Id.Value

    class Element(object):
        Name = _Name

    class Collector(object):
        def __init__(self, document):
            self.n = 0

        def WherePasses(self, flt):
            self.n = users.get(flt.sym_id, 0)
            return [0] * self.n

    class Filter(object):
        def __init__(self, document, sym_id):
            self.sym_id = sym_id.Value

    db.DB = NS(ElementId=ElementId, Element=Element, FamilySymbol=FamilySymbol,
               FamilyInstance=FamilyInstance, FilteredElementCollector=Collector,
               FamilyInstanceFilter=Filter)
    pkg = types.ModuleType("pyrevit")
    pkg.api = db
    sys.modules["pyrevit"] = pkg
    sys.modules["pyrevit.api"] = db
    doc = NS(Title="Project A", GetElement=lambda eid: elements.get(eid.Value))
    ns = {"doc": doc, "inputs": {"ids": ids}}
    with open(SCRIPT) as handle:
        exec(compile(handle.read(), SCRIPT, "exec"), ns)
    return ns["result"]


def make_family(name, listed):
    return NS(Name=name, GetFamilySymbolIds=lambda: [NS(Value=i) for i in listed])


def test_facts_feed_label_deletes():
    fam = make_family("Fam A", [502])
    elements = {501: FamilySymbol(501, fam), 502: FamilySymbol(502, fam),
                503: FamilyInstance(503, host=NS(Id=NS(Value=7))), 504: Wall(504)}
    out = run(elements, {501: 0, 502: 2}, [501, 502, 503, 504, 999])
    facts = out["facts"]
    assert out["document"] == "Project A"
    assert facts["501"]["is_symbol"] and facts["501"]["instances"] == 0
    assert facts["501"]["in_family_symbols"] is False
    assert facts["502"]["instances"] == 2 and facts["502"]["in_family_symbols"] is True
    assert facts["503"]["host_id"] == 7
    assert facts["504"]["exists"] and not facts["504"]["is_symbol"]
    assert facts["999"]["exists"] is False
    labels = se.label_deletes([501, 502, 503, 504, 999], facts,
                              edited_families=["Fam A"], edited_ids=[7])
    kinds = dict((r["id"], r["kind"]) for r in labels)
    assert kinds[501] == se.HIDDEN_VARIANT
    assert kinds[502] == se.UNEXPLAINED
    assert kinds[503] == se.HOSTED_DEPENDENT
    assert kinds[504] == se.UNEXPLAINED
    assert kinds[999] == se.UNEXPLAINED


def test_no_ids_gives_empty_facts():
    assert run({}, {}, [])["facts"] == {}
