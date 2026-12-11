# -*- coding: utf-8 -*-
"""Tests for parts/species.py. They run without Rhino."""
import pytest


def test_cycle_is_one_ring_over_all_materials(parts):
    S = parts["species"]
    seen, m = [], "steel"
    for _ in S.MATERIALS:
        seen.append(m)
        m = S.BEATS[m]
    assert m == "steel"
    assert sorted(seen) == sorted(S.MATERIALS)


@pytest.mark.parametrize("a,d,want", [
    ("steel", "timber", "STRONG"), ("timber", "steel", "WEAK"),
    ("concrete", "steel", "STRONG"), ("steel", "glass", 1.0), ("glass", "glass", 1.0),
    (None, "steel", 1.0),
])
def test_multiplier(parts, a, d, want):
    S = parts["species"]
    want = getattr(S, want) if isinstance(want, str) else want
    assert S.multiplier(a, d) == want


def test_every_species_is_complete_and_drawable(parts):
    S = parts["species"]
    assert len(S.SPECIES) >= 6
    used = set()
    for name, sp in S.SPECIES.items():
        for key in ("material", "hp", "atk", "df", "spd", "blurb"):
            assert key in sp
        assert "moves" not in sp
        used.add(sp["material"])
        lines, eyes = S.creature_wire(name)
        assert len(lines) >= 6 and len(eyes) == 2
    assert used == set(S.MATERIALS)
    assert set(S.WILD_POOL) <= set(S.SPECIES)
    assert len(S.WILD_POOL) == len(S.WILD_WEIGHTS)


def test_wire_bounds_are_positive_and_ground_based(parts):
    S = parts["species"]
    for name in S.SPECIES:
        x0, y0, z0, x1, y1, z1 = S.wire_bounds(name)
        assert x1 > x0 and y1 > y0
        assert z0 >= -1e-9 and z1 > 0
    assert S.MONSTER_SCALE == 4.0
