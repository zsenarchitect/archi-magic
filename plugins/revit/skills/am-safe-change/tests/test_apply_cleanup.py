"""apply_cleanup.py guards (issue #140). Revit is faked; nothing runs in Revit."""
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "apply_cleanup.py"


def load(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=NS()))
    monkeypatch.setitem(sys.modules, "System", NS(Int64=int))
    return runpy.run_path(str(SCRIPT))


def item(uid="u1", version="v1", pinned=False):
    return NS(UniqueId=uid, VersionGuid=version, Pinned=pinned)


WANT = [{"id": "11", "uid": "u1", "version_guid": "v1"}]


def test_matching_item_passes(monkeypatch):
    stale = load(monkeypatch)["stale_problems"]
    assert stale(WANT, lambda i: item()) == []


def test_missing_changed_and_pinned_items_are_named(monkeypatch):
    stale = load(monkeypatch)["stale_problems"]
    assert stale(WANT, lambda i: None) == ["11 no longer exists"]
    assert stale(WANT, lambda i: item(version="v2")) == ["11 changed since the inventory"]
    assert stale(WANT, lambda i: item(uid="x")) == ["11 changed since the inventory"]
    assert stale(WANT, lambda i: item(pinned=True)) == ["11 is pinned"]
