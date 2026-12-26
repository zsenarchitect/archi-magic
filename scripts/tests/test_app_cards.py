"""App cards (shared/apps/<app>/card.md): the headings and the table of write routes."""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CARDS = sorted((ROOT / "shared" / "apps").glob("*/card.md"))
HEADINGS = ("## Connect", "## Routes and operations", "## Traps")
HEADER = "| Route | Operation | Rehearsal | Approval | Undo | Save |"
REHEARSAL = ("required", "plan only", "none", "forbidden", "-")
SETUP = ROOT / "plugins" / "rhino" / "skills" / "am-rhino-setup" / "scripts" / "rhino-setup.ps1"


def table_rows(card):
    """The rows below the table header, as lists of cells."""
    lines = card.read_text(encoding="utf-8").splitlines()
    rows = []
    for line in lines[lines.index(HEADER) + 2:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


def test_cards_exist():
    assert {"revit", "rhino"} <= {card.parent.name for card in CARDS}


@pytest.mark.parametrize("card", CARDS, ids=lambda c: c.parent.name)
def test_headings_and_header(card):
    lines = card.read_text(encoding="utf-8").splitlines()
    for heading in HEADINGS:
        assert heading in lines
    assert HEADER in lines
    assert table_rows(card)


@pytest.mark.parametrize("card", CARDS, ids=lambda c: c.parent.name)
def test_rows(card):
    for row in table_rows(card):
        assert len(row) == 6, row
        rehearsal = row[2]
        assert rehearsal.startswith(REHEARSAL), row
        if rehearsal == "-":
            assert row[1] == "read", row  # only a read row can skip the rehearsal
        else:
            assert all(row), row  # a row that writes has no empty cell


def test_revit_forbids_definition_level_rehearsal():
    rows = table_rows(ROOT / "shared" / "apps" / "revit" / "card.md")
    assert any("definition-level" in row[1] and row[2].startswith("forbidden") for row in rows)


def ask_tools():
    """The tool names of $WriteTools in the setup script: each has a permission ask rule."""
    text = SETUP.read_text(encoding="utf-8-sig")
    block = re.search(r"^\$WriteTools = @\((.*?)^\)", text, re.S | re.M).group(1)
    code = [line for line in block.splitlines() if not line.strip().startswith("#")]
    return re.findall(r"'(\w+)'", "\n".join(code))


def test_every_ask_tool_is_in_the_rhino_card():
    routes = [row[0] for row in table_rows(ROOT / "shared" / "apps" / "rhino" / "card.md")]
    tools = ask_tools()
    assert {"run_python", "g1_start"} <= set(tools)  # the list was read
    missing = []
    for tool in tools:
        if tool.startswith(("g1_", "g2_")):
            covered = any("Grasshopper tools" in route for route in routes)
        else:
            covered = any("`%s`" % tool in route for route in routes)
        if not covered:
            missing.append(tool)
    assert not missing, "add a row to shared/apps/rhino/card.md for: " + ", ".join(missing)
