# -*- coding: utf-8 -*-
"""Doc guard for am-detail-sheet: the rules that must stay in the
skill text, the 300-line net cap, and the house-rules tail sync."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "SKILL.md")
ROOT = os.path.join(HERE, "..", "..", "..", "..", "..")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def test_net_lines_under_cap_and_tail_synced():
    text = read(SKILL)
    house = read(os.path.join(ROOT, "HOUSE-RULES.md")).strip()
    assert text.rstrip().endswith("\n\n" + house)
    net = len(text.rstrip().splitlines()) - len(house.splitlines())
    assert net <= 300, net


def test_key_rules_stay_in_skill_text():
    text = read(SKILL)
    for phrase in [
        "ask four questions first",
        "never silently drop a mark",
        "row scheme is a config, not a law",
        "temporary unique",
        "ChangeTypeId",
        "Regenerate",
        "SetBoxCenter",
        "capture the sheet by its **name**",
        "nothing was synchronised with central",
        "blast radius",
        "Not verified on a live Revit yet",
        "am-safe-change",
    ]:
        assert phrase.lower() in text.lower(), phrase


def test_no_private_or_namespaced_text():
    for base, _dirs, files in os.walk(os.path.join(HERE, "..")):
        for name in files:
            if name.endswith((".md", ".py")) and name != "test_doc_guard.py":
                text = read(os.path.join(base, name))
                assert ("archi-magic:" + "am-") not in text, name
