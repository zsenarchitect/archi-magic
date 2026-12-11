#! python3
# -*- coding: utf-8 -*-
"""Setback city model: a grid of 30 m plots that zones and builds itself, then grows to 32 x 32.

Pure Python, no Rhino. Grids are indexed [r][c]; row 0 is the south edge. The lists are always
sized to the current w x h, and they grow when the city expands east and north.
"""
import collections
import random

CELL = 30.0             # a plot is 30 x 30 m
STOREY = 3.5            # floor-to-floor height
START_SIZE = 16
MAX_SIZE = 32
GROW_STEP = 8
DISTRICT = 8
EXPAND_FILL = 0.8       # built share of the bounds that triggers an expansion

EMPTY = "."
ROAD = "#"
RES = "R"
COM = "C"
CIV = "V"
GRN = "G"

LABEL = {EMPTY: "vacant plot", ROAD: "street", RES: "housing", COM: "shops + offices",
         CIV: "civic (school, library, clinic)", GRN: "park"}
COST = {ROAD: 10, RES: 20, COM: 30, CIV: 150, GRN: 25, EMPTY: 5}   # used to order growth
UPKEEP = {ROAD: 1.0, CIV: 12.0, GRN: 2.0}                           # per plot per month
SETBACK = {RES: 5.0, COM: 3.0, CIV: 6.0}                            # on every side of the plot
FLOORS = {RES: (0, 1, 2, 4, 6), COM: (0, 1, 3, 6, 10)}              # floors per density level
CIVIC_FLOORS = 2
MAX_LEVEL = 4
M2_PER_RESIDENT = 40.0
M2_PER_JOB = 30.0
CIVIC_REACH = 4         # plots (walking distance along the grid)
PARK_REACH = 3
SHOP_REACH = 3          # shops grow faster with housing this close
GROW_PER_TICK = 6       # building permits per month
TAX_RESIDENT = 0.2      # per resident per month
TAX_JOB = 0.15          # per job per month
START_BUDGET = 1500
RUIN_MONTHS = 12        # a ruin clears by itself after this many months
PARK_TREES = 5          # trees on a new park plot

BIASES = ("housing", "shops", "civic_park")
# Zoned plots in a district (40 = rows 1, 2, 4, 5, 7 of 8 plots): counts of civic, park, shops.
# Housing takes the rest.
MIX = {"housing": (1, 3, 4), "shops": (1, 2, 20), "civic_park": (3, 8, 3)}
STREET_ROWS = (0, 3, 6)  # local rows of a district that are streets


def footprint(kind):
    """Building footprint in m2 after the setback on all four sides."""
    side = CELL - 2.0 * SETBACK[kind]
    return side * side


def plot_name(c, r):
    """Grid-line style name: column A..Z, AA..AF and row number 1.. (row 1 is south)."""
    col = chr(65 + c) if c < 26 else "A" + chr(65 + c - 26)
    return "%s-%d" % (col, r + 1)


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class City(object):
    def __init__(self, seed=None):
        if seed is None:
            seed = random.Random().randrange(1 << 30)
        self.seed = seed
        self.w = START_SIZE
        self.h = START_SIZE
        self.zone = [[EMPTY] * self.w for _ in range(self.h)]    # zone[r][c]
        self.level = [[0] * self.w for _ in range(self.h)]
        self.ruin = [[False] * self.w for _ in range(self.h)]
        self.trees = [[0] * self.w for _ in range(self.h)]
        for c in range(self.w):
            self.zone[0][c] = ROAD                                # the existing street, south edge
        self.bias = collections.defaultdict(lambda: "housing")    # bias[(dc, dr)]
        self.budget = float(START_BUDGET)
        self.month = 0
        self.rev = 0                                              # bumps on every change
        self.changed = set()
        self.ruin_since = {}                                      # (c, r) -> month it fell
        self.last_income = 0.0
        self.last_upkeep = 0.0
        self.happy = 0
        self._plans = {}

    # ---- queries -----------------------------------------------------------------------------
    def inside(self, c, r):
        return 0 <= c < self.w and 0 <= r < self.h

    def cells(self, kind):
        return [(c, r) for r in range(self.h) for c in range(self.w) if self.zone[r][c] == kind]

    def road_network(self):
        """Street plots connected to a street on the edge of the current bounds (the way out)."""
        w, h = self.w, self.h
        stack = [(c, r) for (c, r) in self.cells(ROAD)
                 if (c in (0, w - 1) or r in (0, h - 1)) and not self.ruin[r][c]]
        net = set(stack)
        while stack:
            c, r = stack.pop()
            for nc, nr in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)):
                if (self.inside(nc, nr) and (nc, nr) not in net and self.zone[nr][nc] == ROAD
                        and not self.ruin[nr][nc]):
                    net.add((nc, nr))
                    stack.append((nc, nr))
        return net

    @staticmethod
    def access(c, r, net):
        return any(n in net for n in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)))

    def floors(self, c, r):
        if self.ruin[r][c]:
            return 0
        k = self.zone[r][c]
        if k in FLOORS:
            return FLOORS[k][self.level[r][c]]
        return CIVIC_FLOORS if k == CIV else 0

    def gfa(self, c, r):
        """Gross floor area of the building on a plot, m2."""
        k = self.zone[r][c]
        if k not in SETBACK:
            return 0.0
        return footprint(k) * self.floors(c, r)

    def far(self, c, r):
        return self.gfa(c, r) / (CELL * CELL)

    def population(self):
        return int(sum(self.gfa(c, r) for (c, r) in self.cells(RES)) / M2_PER_RESIDENT)

    def jobs(self):
        return int(sum(self.gfa(c, r) for (c, r) in self.cells(COM)) / M2_PER_JOB)

    def site_far(self):
        total = sum(self.gfa(c, r) for r in range(self.h) for c in range(self.w))
        return total / (self.w * self.h * CELL * CELL)

    def demand(self):
        """(housing, shops) demand. Positive means the market wants more of it."""
        pop, jobs = self.population(), self.jobs()
        return jobs * 2 + 200 - pop, pop * 0.6 + 60 - jobs

    def upkeep(self):
        return sum(UPKEEP.get(self.zone[r][c], 0.0)
                   for r in range(self.h) for c in range(self.w) if not self.ruin[r][c])

    def analyze(self):
        """Per zoned plot: access, civic reach, park reach and the density it wants (target)."""
        net = self.road_network()
        civic = [p for p in self.cells(CIV)
                 if not self.ruin[p[1]][p[0]] and self.access(p[0], p[1], net)]
        parks = [p for p in self.cells(GRN)
                 if self.trees[p[1]][p[0]] > 0 and not self.ruin[p[1]][p[0]]]
        homes = [p for p in self.cells(RES) if self.level[p[1]][p[0]] >= 1]
        d_res, d_com = self.demand()
        info = {}
        for kind in (RES, COM):
            for p in self.cells(kind):
                acc = self.access(p[0], p[1], net)
                sc = any(manhattan(p, q) <= CIVIC_REACH for q in civic)
                sp = any(manhattan(p, q) <= PARK_REACH for q in parks)
                if not acc or self.ruin[p[1]][p[0]]:
                    target = 0
                elif kind == RES:
                    target = 1 + int(sc) + int(sp) + int(d_res > 0)
                else:
                    near_homes = any(manhattan(p, q) <= SHOP_REACH for q in homes)
                    target = 1 + int(sc) + int(d_com > 0) + int(near_homes)
                info[p] = {"access": acc, "civic": sc, "park": sp,
                           "target": min(target, MAX_LEVEL)}
        return net, info

    def happiness(self, info=None):
        """Residents' share of civic and park reach, 0-100, weighted by residents."""
        if info is None:
            info = self.analyze()[1]
        total = score = 0.0
        for p in self.cells(RES):
            people = self.gfa(p[0], p[1]) / M2_PER_RESIDENT
            if people <= 0:
                continue
            i = info[p]
            s = 100 if (i["civic"] and i["park"]) else (60 if (i["civic"] or i["park"]) else 25)
            total += people
            score += people * s
        return int(round(score / total)) if total else 0

    # ---- districts and the growth plan -------------------------------------------------------
    @staticmethod
    def district_of(c, r):
        return (c // DISTRICT, r // DISTRICT)

    def districts(self):
        """Districts inside the current bounds, nearest the south-west corner first."""
        out = [(dc, dr) for dr in range(self.h // DISTRICT) for dc in range(self.w // DISTRICT)]
        out.sort(key=lambda d: (d[0] + d[1], d[1], d[0]))
        return out

    def plan_for_district(self, d):
        """Ordered list of (zone, c, r) for one 8 x 8 district: streets first, then by cost.

        Street rows are at local rows 0, 3 and 6; the other plots take the mix of the district's
        bias. The layout is fixed for a given seed and bias.
        """
        bias = self.bias[d]
        key = (d, bias)
        if key not in self._plans:
            dc, dr = d
            c0, r0 = dc * DISTRICT, dr * DISTRICT
            rng = random.Random("%s:%d:%d:%s" % (self.seed, dc, dr, bias))
            open_plots = [(c0 + lc, r0 + lr) for lr in range(DISTRICT)
                          if lr not in STREET_ROWS for lc in range(DISTRICT)]
            rng.shuffle(open_plots)
            n_civ, n_grn, n_com = MIX[bias]
            kinds = [CIV] * n_civ + [GRN] * n_grn + [COM] * n_com
            kinds += [RES] * (len(open_plots) - len(kinds))
            plan = [(ROAD, c0 + lc, r0 + lr) for lr in STREET_ROWS for lc in range(DISTRICT)]
            plan += [(k, c, r) for k, (c, r) in zip(kinds, open_plots)]
            plan.sort(key=lambda a: (COST[a[0]], a[2], a[1]))
            self._plans[key] = plan
        return list(self._plans[key])

    # ---- change tracking ---------------------------------------------------------------------
    def _touch(self, c, r):
        self.changed.add((c, r))
        self.rev += 1

    def take_changes(self):
        """Return the plots whose zone, level, ruin or trees changed, and forget them."""
        out = self.changed
        self.changed = set()
        return out

    # ---- actions for the world ---------------------------------------------------------------
    def set_ruin(self, c, r):
        """A monster (or anything else) wrecked this plot: level goes to 0, the ruin timer starts."""
        if not self.inside(c, r) or self.zone[r][c] == EMPTY or self.ruin[r][c]:
            return False
        self.ruin[r][c] = True
        self.level[r][c] = 0
        self.ruin_since[(c, r)] = self.month
        self._touch(c, r)
        return True

    def clear_ruin(self, c, r):
        """Repair: the plot is no longer a ruin. It builds up again from level 0."""
        if not self.inside(c, r) or not self.ruin[r][c]:
            return False
        self.ruin[r][c] = False
        self.ruin_since.pop((c, r), None)
        self._touch(c, r)
        return True

    def remove_tree(self, c, r):
        """One tree less on this plot (minimum 0)."""
        if not self.inside(c, r) or self.trees[r][c] <= 0:
            return False
        self.trees[r][c] -= 1
        self._touch(c, r)
        return True

    def restore_trees(self, c, r):
        """Bring a park plot back to PARK_TREES trees. Other zones keep 0 trees."""
        if not self.inside(c, r) or self.zone[r][c] != GRN or self.trees[r][c] == PARK_TREES:
            return False
        self.trees[r][c] = PARK_TREES
        self._touch(c, r)
        return True

    # ---- growth ------------------------------------------------------------------------------
    def _zone_plot(self, kind, c, r):
        self.zone[r][c] = kind
        self.level[r][c] = 0
        self.trees[r][c] = PARK_TREES if kind == GRN else 0
        self._touch(c, r)

    def _has_street_neighbour(self, c, r):
        for nc, nr in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)):
            if self.inside(nc, nr) and self.zone[nr][nc] == ROAD:
                return True
        return False

    def _zone_new_plots(self):
        """Zone up to GROW_PER_TICK vacant plots from the district plans, cheapest first."""
        budget = GROW_PER_TICK
        for d in self.districts():
            items = [a for a in self.plan_for_district(d)
                     if self.inside(a[1], a[2]) and self.zone[a[2]][a[1]] == EMPTY]
            for kind, c, r in items:
                if budget <= 0:
                    return
                if kind == ROAD or self._has_street_neighbour(c, r):
                    self._zone_plot(kind, c, r)
                    budget -= 1
            # one district at a time: a later district only starts when this one is done
            if any(self.zone[a[2]][a[1]] == EMPTY for a in items):
                return

    def built_share(self):
        built = sum(1 for r in range(self.h) for c in range(self.w) if self.zone[r][c] != EMPTY)
        return built / float(self.w * self.h)

    def _expand(self):
        """Add GROW_STEP plots to the east and to the north. Existing plots keep their (c, r)."""
        old_w, old_h = self.w, self.h
        new_w, new_h = old_w + GROW_STEP, old_h + GROW_STEP
        for grid, fill in ((self.zone, EMPTY), (self.level, 0), (self.ruin, False),
                           (self.trees, 0)):
            for row in grid:
                row.extend([fill] * GROW_STEP)
            for _ in range(GROW_STEP):
                grid.append([fill] * new_w)
        self.w, self.h = new_w, new_h
        for c in range(old_w, new_w):
            self.zone[0][c] = ROAD                    # the south street runs on
        for r in range(new_h):
            for c in range(new_w):
                if c >= old_w or r >= old_h:
                    self._touch(c, r)

    def grow_month(self):
        """One month: new zoning, density growth and decline, money, ruins clearing, expansion."""
        self.month += 1
        self._zone_new_plots()
        net, info = self.analyze()
        lvl = self.level
        grow = [(i["target"] - lvl[p[1]][p[0]], p) for p, i in info.items()
                if i["target"] > lvl[p[1]][p[0]] and not self.ruin[p[1]][p[0]]]
        shrink = [(lvl[p[1]][p[0]] - i["target"], p) for p, i in info.items()
                  if i["target"] < lvl[p[1]][p[0]] and not self.ruin[p[1]][p[0]]]
        for _, (c, r) in sorted(grow, key=lambda g: (-g[0], g[1][1], g[1][0]))[:GROW_PER_TICK]:
            lvl[r][c] += 1
            self._touch(c, r)
        for _, (c, r) in sorted(shrink, key=lambda g: (-g[0], g[1][1], g[1][0]))[:GROW_PER_TICK]:
            lvl[r][c] -= 1
            self._touch(c, r)
        pop, jobs = self.population(), self.jobs()
        self.last_income = pop * TAX_RESIDENT + jobs * TAX_JOB
        self.last_upkeep = self.upkeep()
        self.budget += self.last_income - self.last_upkeep
        self.happy = self.happiness(info)
        for (c, r), since in sorted(self.ruin_since.items()):
            if self.month - since >= RUIN_MONTHS:
                self.clear_ruin(c, r)
        if self.w < MAX_SIZE and self.built_share() >= EXPAND_FILL:
            self._expand()
        self.rev += 1

    def seed_town(self, months=24):
        """Run some months so the first frame shows a small town. Changes stay in `changed`."""
        for _ in range(months):
            self.grow_month()
