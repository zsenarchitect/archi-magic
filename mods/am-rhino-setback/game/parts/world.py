#! python3
# -*- coding: utf-8 -*-
"""Setback world: one shared model for the plan, street and ground scales.

Pure Python, no Rhino. Every standing building box and every park tree box lives in one
GridIndex. The world follows the city through city.take_changes() and tells the Rhino layer
which 8 x 8 plot chunks need a redraw (ChunkCache), instead of rebuilding every mesh.
The world is the only writer of ruins.
"""
import collections

import am_setback_geom as geom
import am_setback_city as city

MAX_SIZE = city.MAX_SIZE
BUILDING_HP = 100            # per floor
CHUNK = 8                    # plots per chunk side
TREE_ID0 = 100000
TREES_PER_PLOT = 5
REPAIR_COST = 60
DEFENSE_COST = 300
DEFENSE_MAX = 3
DEFENSE_CUT = 0.25           # monster damage cut per defense level
SOURCES = ("monster", "car", "shot")
TREE_SIZE = 1.2              # trunk box side, metres
TREE_HEIGHT = 6.0
# Tree spots inside a 30 m plot, from the old plan view.
TREE_SPOTS = ((8.0, 8.0), (22.0, 9.0), (10.0, 21.0), (21.0, 22.0), (15.0, 15.0))


def chunk_of(c, r):
    return (c // CHUNK, r // CHUNK)


class ChunkCache(object):
    """Dirty chunks waiting for a redraw. take() hands out at most a budget, oldest first."""

    def __init__(self, budget_per_frame=2):
        self.budget_per_frame = budget_per_frame
        self._dirty = collections.OrderedDict()

    def mark(self, chunk):
        if chunk not in self._dirty:
            self._dirty[chunk] = True

    def take(self, budget=None):
        n = self.budget_per_frame if budget is None else budget
        out = []
        while self._dirty and len(out) < n:
            out.append(self._dirty.popitem(last=False)[0])
        return out

    def pending(self):
        return len(self._dirty)


class World(object):
    def __init__(self, city_obj, budget_per_frame=2):
        self.city = city_obj
        self.index = geom.GridIndex(city.CELL, MAX_SIZE, MAX_SIZE)
        self.cache = ChunkCache(budget_per_frame)
        self.hp = {}                                      # (c, r) -> health of a standing building
        self.defense = collections.defaultdict(int)       # district (dc, dr) -> 0..3
        self.damage_log = {"monster": 0, "car": 0, "shot": 0}
        self._floors = {}                                 # (c, r) -> floors of the indexed box
        self._trees = {}                                  # (c, r) -> set of standing tree ids
        self._ruined = set()
        self._ruined_level = {}                           # (c, r) -> level before it fell
        self._streets = set()
        self._street_list = None
        # The world owns the change queue from here on; the first draw is "everything".
        city_obj.take_changes()
        for r in range(city_obj.h):
            for c in range(city_obj.w):
                self._refresh(c, r)
                self.cache.mark(chunk_of(c, r))

    # ---- ids and boxes -----------------------------------------------------------------------
    @staticmethod
    def building_id(c, r):
        return r * MAX_SIZE + c

    @staticmethod
    def plot_of_id(i):
        return (i % MAX_SIZE, i // MAX_SIZE)

    @staticmethod
    def tree_plot(tree_id):
        n = (tree_id - TREE_ID0) // 8
        return (n % MAX_SIZE, n // MAX_SIZE)

    def building_box(self, c, r):
        """(x0, y0, z0, x1, y1, z1) of the building on a plot, or None. Setback on all sides."""
        cy = self.city
        if not cy.inside(c, r):
            return None
        fl = cy.floors(c, r)
        k = cy.zone[r][c]
        if fl <= 0 or k not in city.SETBACK:
            return None
        s = city.SETBACK[k]
        x0, y0 = c * city.CELL, r * city.CELL
        return (x0 + s, y0 + s, 0.0, x0 + city.CELL - s, y0 + city.CELL - s, fl * city.STOREY)

    @staticmethod
    def _tree_box(c, r, k):
        sx, sy = TREE_SPOTS[k]
        h = TREE_SIZE / 2.0
        x, y = c * city.CELL + sx, r * city.CELL + sy
        return (x - h, y - h, 0.0, x + h, y + h, TREE_HEIGHT)

    def tree_boxes(self, c, r):
        """[(tree_id, box)] for the trees standing on a plot right now."""
        base = TREE_ID0 + (r * MAX_SIZE + c) * 8
        return [(i, self._tree_box(c, r, i - base)) for i in sorted(self._trees.get((c, r), ()))]

    # ---- keeping the index in step with the city ---------------------------------------------
    def _refresh(self, c, r):
        cy = self.city
        p = (c, r)
        bid = self.building_id(c, r)
        box = self.building_box(c, r)
        if box is None:
            if p in self._floors:
                self.index.remove(bid)
                del self._floors[p]
            self.hp.pop(p, None)
        else:
            fl = cy.floors(c, r)
            old = self._floors.get(p)
            if old != fl:
                if old is None:
                    self.hp[p] = float(BUILDING_HP * fl)
                else:   # keep the damage share when the building grows or shrinks
                    self.hp[p] = self.hp.get(p, BUILDING_HP * old) / (BUILDING_HP * old) \
                        * BUILDING_HP * fl
                self._floors[p] = fl
                self.index.move(bid, box)
        if cy.ruin[r][c]:
            self._ruined.add(p)
        else:
            self._ruined.discard(p)
            self._ruined_level.pop(p, None)      # cleared by itself: nothing to restore
        # trees
        ids = self._trees.get(p)
        want = 0 if (cy.zone[r][c] != city.GRN or cy.ruin[r][c]) else min(cy.trees[r][c],
                                                                          TREES_PER_PLOT)
        have = len(ids) if ids else 0
        if want != have:
            base = TREE_ID0 + (r * MAX_SIZE + c) * 8
            if ids is None:
                ids = self._trees[p] = set()
            while len(ids) > want:
                gone = max(ids)
                ids.discard(gone)
                self.index.remove(gone)
            k = 0
            while len(ids) < want:
                if base + k not in ids:
                    ids.add(base + k)
                    self.index.add(base + k, self._tree_box(c, r, k))
                k += 1
            if not ids:
                del self._trees[p]
        # streets
        is_street = cy.zone[r][c] == city.ROAD and not cy.ruin[r][c]
        if is_street != (p in self._streets):
            (self._streets.add if is_street else self._streets.discard)(p)
            self._street_list = None

    def sync(self):
        """Apply the city's changed plots to the index and mark their chunks dirty."""
        for (c, r) in self.city.take_changes():
            if not self.city.inside(c, r):
                continue
            self._refresh(c, r)
            self.cache.mark(chunk_of(c, r))

    # ---- damage and repair -------------------------------------------------------------------
    def damage_building(self, c, r, amount, source):
        """Hurt a standing building. True when it became a ruin."""
        if source not in SOURCES:
            raise ValueError("unknown damage source: %r" % (source,))
        p = (c, r)
        if p not in self.hp:
            return False
        if source == "monster":
            level = min(self.defense[self.city.district_of(c, r)], DEFENSE_MAX)
            amount = amount * (1.0 - DEFENSE_CUT * level)
        self.damage_log[source] += 1
        self.hp[p] -= amount
        self.cache.mark(chunk_of(c, r))
        if self.hp[p] > 0:
            return False
        self._ruined_level[p] = self.city.level[r][c]
        self.city.set_ruin(c, r)
        self._refresh(c, r)
        return True

    def hit_tree(self, tree_id):
        c, r = self.tree_plot(tree_id)
        ids = self._trees.get((c, r))
        if not ids or tree_id not in ids:
            return
        ids.discard(tree_id)
        self.index.remove(tree_id)
        self.city.remove_tree(c, r)
        if not ids:
            del self._trees[(c, r)]
        self.cache.mark(chunk_of(c, r))

    def repair(self, c, r):
        """Fix a ruin (back to its old level) or heal a damaged building. Costs REPAIR_COST."""
        cy = self.city
        if not cy.inside(c, r) or cy.budget < REPAIR_COST:
            return False
        p = (c, r)
        if cy.ruin[r][c]:
            if p not in self._ruined_level:
                return False
            lvl = self._ruined_level.pop(p)
            cy.budget -= REPAIR_COST
            cy.clear_ruin(c, r)
            cy.restore_trees(c, r)
            cy.level[r][c] = lvl
            self._refresh(c, r)
        elif p in self.hp and self.hp[p] < BUILDING_HP * self._floors[p]:
            cy.budget -= REPAIR_COST
            self.hp[p] = float(BUILDING_HP * self._floors[p])
        else:
            return False
        self.cache.mark(chunk_of(c, r))
        return True

    def buy_defense(self, d):
        if self.defense[d] >= DEFENSE_MAX or self.city.budget < DEFENSE_COST:
            return False
        self.city.budget -= DEFENSE_COST
        self.defense[d] += 1
        return True

    # ---- queries -----------------------------------------------------------------------------
    def intact_share(self):
        """Standing buildings over standing plus ruined ones. 1.0 when nothing was ever built."""
        standing = len(self._floors)
        lost = len(self._ruined)
        if standing + lost == 0:
            return 1.0
        return standing / float(standing + lost)

    def street_points(self):
        if self._street_list is None:
            half = city.CELL / 2.0
            self._street_list = [(c * city.CELL + half, r * city.CELL + half)
                                 for (c, r) in sorted(self._streets, key=lambda q: (q[1], q[0]))]
        return list(self._street_list)

    def nearest_street(self, x, y):
        pts = self.street_points()
        if not pts:
            return (x, y)
        return min(pts, key=lambda q: (q[0] - x) ** 2 + (q[1] - y) ** 2)
