# -*- coding: utf-8 -*-
"""Tests for scripts/finish_delete_guard.py (no Revit, fake objects)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import finish_delete_guard as guard  # noqa: E402

ERROR, WARNING, DELETE, OTHER = "Error", "Warning", "DeleteElements", "Other"


class FakeId(object):
    def __init__(self, value):
        self.Value = value


class FakeCategory(object):
    def __init__(self, token):
        self.BuiltInCategory = token


class FakeElement(object):
    def __init__(self, token):
        self.Category = FakeCategory(token) if token else None


class FakeDoc(object):
    def __init__(self, elements):
        self.elements = elements

    def GetElement(self, element_id):
        return self.elements.get(element_id.Value)


class FakeMessage(object):
    def __init__(self, severity, resolutions, ids, text="msg"):
        self.severity, self.resolutions, self.ids, self.text = severity, resolutions, ids, text

    def GetSeverity(self):
        return self.severity

    def HasResolutionOfType(self, kind):
        return kind in self.resolutions

    def GetFailingElementIds(self):
        return [FakeId(i) for i in self.ids]

    def GetDescriptionText(self):
        return self.text


class FakeAccessor(object):
    def __init__(self, messages):
        self.messages = messages

    def GetFailureMessages(self):
        return self.messages


DOC = FakeDoc({1: FakeElement("OST_Ceilings"), 2: FakeElement("OST_Floors"),
               3: FakeElement("OST_Walls"), 4: FakeElement(None)})


def run(messages):
    return guard.find_protected(DOC, FakeAccessor(messages), error_severity=ERROR,
                                delete_resolution=DELETE)


def test_ceiling_and_floor_found():
    found = run([FakeMessage(ERROR, [DELETE], [1, 2, 3, 4])])
    assert [f["id"] for f in found] == [1, 2]
    assert found[0]["category"] == "OST_Ceilings"


def test_warning_is_ignored():
    assert run([FakeMessage(WARNING, [DELETE], [1])]) == []


def test_error_without_delete_resolution_is_ignored():
    assert run([FakeMessage(ERROR, [OTHER], [1])]) == []


def test_wall_only_is_ignored():
    assert run([FakeMessage(ERROR, [DELETE], [3])]) == []


def test_duplicates_listed_once():
    found = run([FakeMessage(ERROR, [DELETE], [1]), FakeMessage(ERROR, [DELETE], [1])])
    assert len(found) == 1


def test_missing_element_is_skipped():
    assert run([FakeMessage(ERROR, [DELETE], [99])]) == []


def test_summarize():
    assert guard.summarize([]) == ""
    text = guard.summarize(run([FakeMessage(ERROR, [DELETE], [1, 2])]))
    assert "1 ceiling(s) and 1 floor(s)" in text
