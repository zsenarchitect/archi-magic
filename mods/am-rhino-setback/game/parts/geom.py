#! python3
"""Setback geometry: ray / box tests, walking circles, a path search and a grid index.

Pure Python, no Rhino. A box is (x0, y0, z0, x1, y1, z1) in metres.
The first seven functions test every box they are given; GridIndex tests only the nearby ones.
"""
import math


def ray_box(o, d, box):
    """Distance t >= 0 along ray o + t*d to box, or None. d need not be unit length."""
    tmin, tmax = 0.0, float("inf")
    for i in range(3):
        lo, hi = box[i], box[i + 3]
        if abs(d[i]) < 1e-12:
            if o[i] < lo or o[i] > hi:
                return None
            continue
        t1 = (lo - o[i]) / d[i]
        t2 = (hi - o[i]) / d[i]
        if t1 > t2:
            t1, t2 = t2, t1
        if t1 > tmin:
            tmin = t1
        if t2 < tmax:
            tmax = t2
        if tmin > tmax:
            return None
    return tmin


def first_hit(o, d, boxes, max_t=float("inf")):
    """(t, index) of the nearest box hit before max_t, or (None, -1)."""
    best, idx = None, -1
    for i, b in enumerate(boxes):
        t = ray_box(o, d, b)
        if t is not None and t <= max_t and (best is None or t < best):
            best, idx = t, i
    return best, idx


def segment_clear(a, b, boxes):
    """True when the straight segment a-b touches no box."""
    d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    t, _ = first_hit(a, d, boxes, 1.0)
    return t is None


def circle_hits_box(x, y, r, box):
    nx = min(max(x, box[0]), box[3])
    ny = min(max(y, box[1]), box[4])
    return (x - nx) ** 2 + (y - ny) ** 2 < r * r


def move_circle(x, y, dx, dy, r, boxes):
    """Move a walking circle by (dx, dy) and slide along walls (one axis at a time)."""
    nx = x + dx
    if any(circle_hits_box(nx, y, r, b) for b in boxes):
        nx = x
    ny = y + dy
    if any(circle_hits_box(nx, ny, r, b) for b in boxes):
        ny = y
    return nx, ny


def bfs_path(blocked, w, h, start, goal):
    """Shortest 4-neighbor path of cells from start to goal (both included), or []."""
    if start == goal:
        return [start]
    if goal in blocked or not (0 <= goal[0] < w and 0 <= goal[1] < h):
        return []
    prev = {start: None}
    queue = [start]
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (cur[0] + dc, cur[1] + dr)
            if nxt in prev or nxt in blocked:
                continue
            if not (0 <= nxt[0] < w and 0 <= nxt[1] < h):
                continue
            prev[nxt] = cur
            if nxt == goal:
                path = [nxt]
                while prev[path[-1]] is not None:
                    path.append(prev[path[-1]])
                path.reverse()
                return path
            queue.append(nxt)
    return []


def angle_diff(a, b):
    """Signed smallest difference a - b in radians."""
    return (a - b + math.pi) % (2 * math.pi) - math.pi


class GridIndex(object):
    """Uniform XY grid of boxes. nx * ny cells of size `cell` metres, origin at (0, 0).

    A box is stored in every cell it overlaps. Cell numbers are clamped to the grid, so a box
    that extends past the grid sits in the edge cells, and a ray that starts outside the grid
    still finds it. ray() returns the same (t, id) as first_hit; on equal t the smaller id wins.
    """

    def __init__(self, cell, nx, ny):
        self.cell = float(cell)
        self.nx = int(nx)
        self.ny = int(ny)
        self._boxes = {}
        self._cells = {}
        self._bounds = None          # (x0, y0, x1, y1) of every box ever added; only grows
        self.tests_done = 0

    # -- bookkeeping -------------------------------------------------------------------------
    def reset_counter(self):
        self.tests_done = 0

    def __len__(self):
        return len(self._boxes)

    def _cx(self, x):
        return min(max(int(math.floor(x / self.cell)), 0), self.nx - 1)

    def _cy(self, y):
        return min(max(int(math.floor(y / self.cell)), 0), self.ny - 1)

    def _keys(self, box):
        for cx in range(self._cx(box[0]), self._cx(box[3]) + 1):
            for cy in range(self._cy(box[1]), self._cy(box[4]) + 1):
                yield (cx, cy)

    def add(self, box_id, box):
        if box_id in self._boxes:
            self.remove(box_id)
        box = tuple(float(v) for v in box)
        self._boxes[box_id] = box
        for key in self._keys(box):
            self._cells.setdefault(key, set()).add(box_id)
        b = self._bounds
        if b is None:
            self._bounds = (box[0], box[1], box[3], box[4])
        else:
            self._bounds = (min(b[0], box[0]), min(b[1], box[1]),
                            max(b[2], box[3]), max(b[3], box[4]))

    def remove(self, box_id):
        box = self._boxes.pop(box_id, None)
        if box is None:
            return
        for key in self._keys(box):
            ids = self._cells.get(key)
            if ids is not None:
                ids.discard(box_id)
                if not ids:
                    del self._cells[key]

    def move(self, box_id, box):
        self.add(box_id, box)

    # -- queries -----------------------------------------------------------------------------
    def ray(self, o, d, max_t=float("inf")):
        """(t, box_id) of the nearest box hit with t <= max_t, or (None, -1)."""
        if self._bounds is None:
            return None, -1
        ox, oy = float(o[0]), float(o[1])
        dx, dy = float(d[0]), float(d[1])
        bx0, by0, bx1, by1 = self._bounds
        # Clip the ray to the rectangle that holds every box (the grid is not a limit).
        tin, tout = 0.0, float(max_t)
        for p, v, lo, hi in ((ox, dx, bx0, bx1), (oy, dy, by0, by1)):
            if abs(v) < 1e-12:
                if p < lo or p > hi:
                    return None, -1
                continue
            t1, t2 = (lo - p) / v, (hi - p) / v
            if t1 > t2:
                t1, t2 = t2, t1
            tin = max(tin, t1)
            tout = min(tout, t2)
        if tin > tout + 1e-9:
            return None, -1
        t = max(0.0, tin - 1e-9)
        cell = self.cell
        ix = int(math.floor((ox + dx * t) / cell))
        iy = int(math.floor((oy + dy * t) / cell))
        inf = float("inf")
        if abs(dx) < 1e-12:
            step_x, tmax_x, tdel_x = 0, inf, inf
        else:
            step_x = 1 if dx > 0 else -1
            edge = (ix + (1 if dx > 0 else 0)) * cell
            tmax_x, tdel_x = (edge - ox) / dx, cell / abs(dx)
        if abs(dy) < 1e-12:
            step_y, tmax_y, tdel_y = 0, inf, inf
        else:
            step_y = 1 if dy > 0 else -1
            edge = (iy + (1 if dy > 0 else 0)) * cell
            tmax_y, tdel_y = (edge - oy) / dy, cell / abs(dy)
        best, best_id = None, -1
        seen = set()
        limit = tout + 1e-9
        while True:
            ids = self._cells.get((min(max(ix, 0), self.nx - 1), min(max(iy, 0), self.ny - 1)))
            if ids:
                for bid in ids:
                    if bid in seen:
                        continue
                    seen.add(bid)
                    self.tests_done += 1
                    th = ray_box(o, d, self._boxes[bid])
                    if th is None or th > max_t:
                        continue
                    if best is None or th < best or (th == best and bid < best_id):
                        best, best_id = th, bid
            t_exit = tmax_x if tmax_x < tmax_y else tmax_y
            if t_exit == inf or t_exit > limit:
                break
            if best is not None and best <= t_exit:
                break
            if tmax_x < tmax_y:
                ix += step_x
                tmax_x += tdel_x
            else:
                iy += step_y
                tmax_y += tdel_y
        return best, best_id

    def near(self, x, y, r):
        """Ids of boxes stored in the cells that the square (x +- r, y +- r) touches."""
        out = set()
        for cx in range(self._cx(x - r), self._cx(x + r) + 1):
            for cy in range(self._cy(y - r), self._cy(y + r) + 1):
                ids = self._cells.get((cx, cy))
                if ids:
                    out.update(ids)
        return sorted(out)

    def move_circle(self, x, y, dx, dy, r):
        """Same result as move_circle() over every box, testing only nearby boxes."""
        lox, hix = min(x, x + dx), max(x, x + dx)
        loy, hiy = min(y, y + dy), max(y, y + dy)
        out = set()
        for cx in range(self._cx(lox - r), self._cx(hix + r) + 1):
            for cy in range(self._cy(loy - r), self._cy(hiy + r) + 1):
                ids = self._cells.get((cx, cy))
                if ids:
                    out.update(ids)
        boxes = [self._boxes[i] for i in out]
        self.tests_done += 2 * len(boxes)
        return move_circle(x, y, dx, dy, r, boxes)
