"""The effect recorder ignores Revit housekeeping elements (live check, issue #167)."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import apply_guard  # noqa: E402


class Id(object):
    def __init__(self, value):
        self.Value = value


class Event(object):
    def __init__(self, document, modified):
        self.document, self.modified = document, modified
        self.Operation = "TransactionCommitted"

    def GetDocument(self):
        return self.document

    def GetAddedElementIds(self):
        return []

    def GetModifiedElementIds(self):
        return [Id(v) for v in self.modified]

    def GetDeletedElementIds(self):
        return []


def test_housekeeping_elements_are_not_reported_as_modified():
    def plain(name, cls="Element"):
        return NS(Category=None, Name=name, GetType=lambda: NS(Name=cls))

    elements = {
        1: NS(Category=NS(), Name="Toposolid 1", GetType=lambda: NS(Name="Toposolid")),
        2: plain("System Data"),
        3: plain("AutoJoin Tracker Element"),
        4: plain("Some Other Element"),
        5: plain(""),
        6: plain("", "Level"),
    }
    document = NS(GetElement=lambda item: elements.get(item.Value))
    document.Equals = lambda other: other is document
    recorder = apply_guard.EffectRecorder(document)
    recorder.on_changed(None, Event(document, [1, 2, 3, 4, 5, 6]))
    assert recorder.committed()["modified"] == {"1", "4", "6"}


# Bounded check for extra added ids (room views, issue #160).
WALL, SUN_PATH, GRID = -2000011, -2000300, -2000400


def run_extras(extras, facts, limit=24):
    return apply_guard.extra_added_problems(
        set(extras), lambda item: facts.get(item), {100, 101}, {SUN_PATH, GRID}, limit)


def test_live_seen_helpers_pass():
    facts = {"1": (None, None), "2": (SUN_PATH, None), "3": (GRID, None), "4": (WALL, 100), "5": (None, 101)}
    assert run_extras(facts, facts) == []


def test_an_unexpected_model_element_fails():
    facts = {"1": (SUN_PATH, None), "2": (WALL, None)}
    assert run_extras(facts, facts)


def test_a_missing_element_fails():
    assert run_extras(["9"], {})


def test_more_extras_than_the_limit_fail():
    facts = dict((str(i), (None, None)) for i in range(5))
    assert run_extras(facts, facts, limit=4)
    assert run_extras(facts, facts, limit=5) == []


def test_effect_problems_calls_the_extra_check():
    expected = {"added_includes": {"1"}, "modified": set(), "deleted": set(),
                "added_extra_check": lambda extras: ["bad %s" % sorted(extras)]}
    actual = {"added": {"1", "2"}, "modified": set(), "deleted": set()}
    assert apply_guard.effect_problems(actual, expected, exact=("modified", "deleted")) == ["bad ['2']"]
