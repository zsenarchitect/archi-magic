"""App cards (shared/apps/<app>/card.md): the headings and the table of write routes."""
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CARDS = sorted((ROOT / "shared" / "apps").glob("*/card.md"))
HEADINGS = ("## Connect", "## Routes and operations", "## Traps")
HEADER = "| Route | Operation | Rehearsal | Approval | Undo | Save |"
REHEARSAL = ("required", "plan only", "none", "forbidden", "-")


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
