#! python3
# -*- coding: utf-8 -*-
"""Setback part: materials, type chart, species and wireframes. Pure Python, no Rhino."""
from __future__ import division

import math

# Five construction materials. Each one beats the next in the ring.
MATERIALS = ["steel", "timber", "masonry", "glass", "concrete"]
BEATS = {
    "steel": "timber",       # steel saws through timber
    "timber": "masonry",     # timber roots split masonry joints
    "masonry": "glass",      # a loose brick breaks a glass pane
    "glass": "concrete",     # glass heat gain cracks a curing slab
    "concrete": "steel",     # concrete encases steel
}
STRONG = 1.5
WEAK = 0.67
TAG = {"steel": "STL", "timber": "TMB", "masonry": "MAS", "glass": "GLS", "concrete": "CON"}


def multiplier(attack_material, defend_material):
    """Damage multiplier of an attack material against a creature material."""
    if attack_material is None:
        return 1.0
    if BEATS.get(attack_material) == defend_material:
        return STRONG
    if BEATS.get(defend_material) == attack_material:
        return WEAK
    return 1.0


SPECIES = {
    "Cantilevix": {"material": "steel", "hp": 68, "atk": 62, "df": 44, "spd": 58,
                   "blurb": "a beast that is mostly overhang"},
    "Trussel":    {"material": "steel", "hp": 60, "atk": 56, "df": 50, "spd": 66,
                   "blurb": "a lattice that never sags"},
    "Brickard":   {"material": "masonry", "hp": 84, "atk": 52, "df": 60, "spd": 34,
                   "blurb": "a golem laid in running bond"},
    "Voussy":     {"material": "masonry", "hp": 70, "atk": 58, "df": 50, "spd": 48,
                   "blurb": "an arch that holds a grudge"},
    "Glazelle":   {"material": "glass", "hp": 58, "atk": 66, "df": 38, "spd": 72,
                   "blurb": "a curtain-wall sprite"},
    "Glulamb":    {"material": "timber", "hp": 72, "atk": 56, "df": 50, "spd": 52,
                   "blurb": "laminated, curved and stubborn"},
    "Joistle":    {"material": "timber", "hp": 62, "atk": 60, "df": 42, "spd": 62,
                   "blurb": "its back is all joists"},
    "Slabbit":    {"material": "concrete", "hp": 76, "atk": 54, "df": 56, "spd": 46,
                   "blurb": "a flat slab with column ears"},
    "Domeling":   {"material": "concrete", "hp": 80, "atk": 50, "df": 62, "spd": 30,
                   "blurb": "a shell with one bright eye"},
}
WILD_POOL = ["Cantilevix", "Trussel", "Slabbit", "Joistle", "Voussy", "Domeling",
             "Glulamb", "Brickard", "Glazelle"]
WILD_WEIGHTS = [3, 3, 3, 3, 2, 2, 1, 1, 1]

# Draw and collision scale of a monster in the city.
MONSTER_SCALE = 4.0


# ---- wire shapes (pure geometry, local metres, z up) --------------

def _box(a, b):
    x0, y0, z0 = a
    x1, y1, z1 = b
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    out = [[(x, y, z0) for x, y in ring], [(x, y, z1) for x, y in ring]]
    out += [[(x, y, z0), (x, y, z1)] for x, y in ring[:4]]
    return out


def _arc(c, r, plane="xy", a0=0.0, a1=2 * math.pi, n=24):
    pts = []
    for i in range(n + 1):
        t = a0 + (a1 - a0) * i / n
        u, v = r * math.cos(t), r * math.sin(t)
        if plane == "xy":
            pts.append((c[0] + u, c[1] + v, c[2]))
        elif plane == "xz":
            pts.append((c[0] + u, c[1], c[2] + v))
        else:
            pts.append((c[0], c[1] + u, c[2] + v))
    return [pts]


def _cyl(c, r, h, n=20):
    out = _arc(c, r, "xy", n=n) + _arc((c[0], c[1], c[2] + h), r, "xy", n=n)
    for k in range(4):
        t = math.pi / 4 + k * math.pi / 2
        x, y = c[0] + r * math.cos(t), c[1] + r * math.sin(t)
        out.append([(x, y, c[2]), (x, y, c[2] + h)])
    return out


def _poly(*pts):
    return [list(pts)]


def creature_wire(species):
    """Return (polylines, eyes) for a species. Front face is y = 0."""
    L, eyes = [], []
    if species == "Cantilevix":
        L += _box((0.0, 0.0, 0.0), (0.5, 0.5, 1.4))
        L += _box((-0.9, 0.0, 1.4), (2.6, 0.5, 1.8))
        L += _box((-0.9, 0.05, 0.85), (-0.4, 0.45, 1.4))
        L += _poly((2.6, 0.0, 1.4), (2.45, 0.0, 1.22), (2.3, 0.0, 1.4), (2.15, 0.0, 1.22), (2.0, 0.0, 1.4))
        eyes = [(2.35, 0.0, 1.62), (2.05, 0.0, 1.62)]
    elif species == "Trussel":
        for y in (0.0, 0.5):
            L += _poly((0.0, y, 0.6), (2.4, y, 0.6))
            L += _poly((0.0, y, 1.4), (2.4, y, 1.4))
            L += _poly(*[(0.4 * i, y, 0.6 if i % 2 == 0 else 1.4) for i in range(7)])
        for x in (0.0, 2.4):
            L += _poly((x, 0.0, 1.4), (x, 0.5, 1.4))
            L += _poly((x, 0.0, 0.6), (x, 0.5, 0.6))
        for x in (0.2, 2.2):
            L += _poly((x, 0.25, 0.6), (x - 0.15, 0.25, 0.0))
            L += _poly((x, 0.25, 0.6), (x + 0.15, 0.25, 0.0))
        eyes = [(2.1, 0.0, 1.15), (1.85, 0.0, 1.15)]
    elif species == "Brickard":
        L += _box((0.1, 0.1, 0.0), (0.45, 0.6, 0.6))
        L += _box((0.75, 0.1, 0.0), (1.1, 0.6, 0.6))
        L += _box((0.0, 0.0, 0.6), (1.2, 0.7, 1.6))
        for k in range(1, 5):
            z = 0.6 + 0.2 * k
            L += _poly((0.0, 0.0, z), (1.2, 0.0, z))
        for k in range(5):
            z0 = 0.6 + 0.2 * k
            off = 0.15 if k % 2 else 0.45
            x = off
            while x < 1.2:
                L += _poly((x, 0.0, z0), (x, 0.0, z0 + 0.2))
                x += 0.6
        L += _box((0.3, 0.1, 1.6), (0.9, 0.6, 2.0))
        L += _box((-0.35, 0.15, 0.9), (0.0, 0.55, 1.4))
        L += _box((1.2, 0.15, 0.9), (1.55, 0.55, 1.4))
        eyes = [(0.48, 0.1, 1.82), (0.72, 0.1, 1.82)]
    elif species == "Voussy":
        L += _box((0.0, 0.0, 0.0), (0.5, 0.6, 1.0))
        L += _box((1.7, 0.0, 0.0), (2.2, 0.6, 1.0))
        for y in (0.0, 0.6):
            L += _arc((1.1, y, 1.0), 0.6, "xz", 0.0, math.pi, 16)
            L += _arc((1.1, y, 1.0), 1.1, "xz", 0.0, math.pi, 16)
        for k in range(1, 7):
            t = math.pi * k / 7
            L += _poly((1.1 + 0.6 * math.cos(t), 0.0, 1.0 + 0.6 * math.sin(t)),
                       (1.1 + 1.1 * math.cos(t), 0.0, 1.0 + 1.1 * math.sin(t)))
        L += _box((0.95, 0.0, 2.1), (1.25, 0.6, 2.35))
        eyes = [(0.95, 0.0, 1.85), (1.25, 0.0, 1.85)]
    elif species == "Glazelle":
        L += _box((0.0, 0.0, 0.3), (1.0, 0.12, 2.8))
        for x in (0.25, 0.5, 0.75):
            L += _poly((x, 0.0, 0.3), (x, 0.0, 2.8))
        for z in (0.8, 1.3, 1.8, 2.3):
            L += _poly((0.0, 0.0, z), (1.0, 0.0, z))
        L += _poly((0.2, 0.06, 0.3), (0.1, 0.06, 0.0))
        L += _poly((0.8, 0.06, 0.3), (0.9, 0.06, 0.0))
        L += _poly((-0.2, 0.06, 2.95), (0.5, 0.06, 3.2), (1.2, 0.06, 2.95))
        eyes = [(0.37, 0.0, 2.05), (0.63, 0.0, 2.05)]
    elif species == "Glulamb":
        for i, r in enumerate((0.95, 1.05, 1.15)):
            L += _arc((1.0, 0.0, 0.4), r, "xz", 0.25, math.pi - 0.25, 18)
            L += _arc((1.0, 0.6, 0.4), r, "xz", 0.25, math.pi - 0.25, 18)
        for x in (0.2, 0.55, 1.45, 1.8):
            L += _box((x - 0.06, 0.24, 0.0), (x + 0.06, 0.36, 0.75))
        L += _box((1.9, 0.05, 0.9), (2.4, 0.55, 1.3))
        L += _poly((1.9, 0.05, 1.3), (2.0, 0.05, 1.55), (2.1, 0.05, 1.3))
        eyes = [(2.07, 0.05, 1.13), (2.28, 0.05, 1.13)]
    elif species == "Joistle":
        L += _box((0.0, 0.0, 0.3), (2.0, 0.6, 0.8))
        for k in range(8):
            x = 0.15 + 0.24 * k
            h = 1.2 + 0.25 * math.sin(k * 0.9)
            L += _box((x, 0.2, 0.8), (x + 0.06, 0.4, h))
        for x in (0.2, 1.7):
            L += _poly((x, 0.3, 0.3), (x, 0.3, 0.0))
        L += _poly((2.0, 0.1, 0.65), (2.35, 0.3, 0.5), (2.0, 0.5, 0.65))
        eyes = [(1.8, 0.0, 0.62), (1.6, 0.0, 0.62)]
    elif species == "Slabbit":
        for x, y in ((0.2, 0.2), (1.4, 0.2), (0.2, 0.8), (1.4, 0.8)):
            L += _cyl((x, y, 0.0), 0.08, 0.6, 10)
        L += _box((0.0, 0.0, 0.6), (1.6, 1.0, 0.85))
        L += _cyl((0.5, 0.5, 0.85), 0.11, 0.9, 12)
        L += _cyl((1.1, 0.5, 0.85), 0.11, 0.9, 12)
        eyes = [(0.6, 0.0, 0.73), (1.0, 0.0, 0.73)]
    elif species == "Domeling":
        L += _cyl((1.0, 1.0, 0.0), 1.0, 0.5, 28)
        for a in (0.0, math.pi / 2):
            pts = []
            for i in range(17):
                t = math.pi * i / 16
                pts.append((1.0 + math.cos(t) * math.cos(a), 1.0 + math.cos(t) * math.sin(a),
                            0.5 + math.sin(t)))
            L.append(pts)
        L += _arc((1.0, 1.0, 1.21), 0.71, "xy", n=24)
        L += _arc((1.0, 1.0, 1.47), 0.22, "xy", n=12)
        eyes = [(0.85, 0.0, 0.28), (1.15, 0.0, 0.28)]
    else:
        raise KeyError(species)
    return L, eyes


def wire_bounds(species):
    """Bounding box (x0, y0, z0, x1, y1, z1) of creature_wire(species), local metres."""
    lines, eyes = creature_wire(species)
    pts = [p for pl in lines for p in pl] + list(eyes)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
