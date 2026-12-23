# -*- coding: utf-8 -*-
"""am-rhino-surface-pattern: put a flat pattern on a curved surface in the open Rhino 8 or 9 document.

It flattens the surface, lays the pattern on the flat shape, and maps the pattern back to 3D.
It uses only the geometry functions that come with Rhino. It needs no Grasshopper and no add-on.

Modes (INPUTS["mode"]):
  inspect   READ ONLY (default). Is the selected surface usable? If not, what must the user do?
  preview   READ ONLY. Computes the pattern and a distortion report, and writes one SVG picture to
            the temp folder. It does not change the document.
  apply     CHANGES THE MODEL. Adds the curves or the mesh on new layers, in ONE undo record. Run it
            only after the user saw the preview and said yes. It needs "expect_count" from that preview.

Inputs: put a line `INPUTS = {...}` before this script. Lengths are in document units.
  object_ids   ids of the surfaces. Default: the objects that are selected in Rhino.
  result       "curves" (default) | "relief" | "holes"
               "relief" makes a new mesh with bumps. "holes" makes a new closed mesh with a thickness
               and real holes. The user's surface does not change.
  pattern      for curves: "circles" | "hexagons" | "diamonds" | "curves" | "outline"
               "curves" uses the user's own curves, drawn inside the flat outline of an earlier apply.
               "outline" gives only the flat outline, so that the user can draw in it.
               for relief: "ribs" | "fins" | "diamonds" | "ripples" | "contours" | "maze"
               for holes: "circles" | "hexagons" | "diamonds"
  size         width of one cell (circle diameter, hexagon across flats, diamond width)
  spacing      distance between cell centers in a row (at least size). Relief: distance between ridges
  aspect       diamonds and ripples: height divided by width (default 1.0)
  angle        rotation of the pattern in degrees (default 0)
  offset       height above the surface along its normal (default 0)
  height       relief: height of the bumps. A negative value goes to the other side
  thickness    holes: thickness of the new sheet
  size_min     holes: size of the smallest hole. It needs "fade"
  fade         where the bumps die out, or the holes are smallest: "none" (default) | "left" | "right" |
               "top" | "bottom" | "outside" | "waves" (soft random areas). The sides are those of the flat shape
  border_fade  relief: the bumps die out over this distance from every border (default 0)
  center       relief and "outside": [x, y] from 0 to 1 on the flat shape (default [0.5, 0.5])
  seed         contours, maze and "waves": a whole number. Another number gives another shape (default 1)
  curve_ids    for "curves": ids of the flat curves
  method       "auto" (default) | "size" | "balanced" | "angle"
  expect_count for "apply": the "count" of the preview (curves, holes, or triangles of a relief)

Prints ONE line that starts with AM_RESULT, then a JSON object.
"""
import json
import math
import random
import struct
import zlib

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "

PATTERNS = ("circles", "hexagons", "diamonds", "curves", "outline")
CELL_PATTERNS = ("circles", "hexagons", "diamonds")
# Plain name -> flattening method of Rhino. "size" is the Squish function.
METHODS = {"size": "Squish", "balanced": "ARAP", "angle": "LSCM"}
RELIEF_PATTERNS = ("ribs", "fins", "diamonds", "ripples", "contours", "maze")
FADES = ("none", "left", "right", "top", "bottom", "outside", "waves")
MAX_CELLS = 5000
MAX_MISS = 0.006  # a relief may miss the exact bump by this part of its height
MAX_FINE = 260000  # triangles of a relief or of a sheet with holes, before it gets its back side
MAX_FACES = 40000
LAYER_ROOT = "Surface pattern"


# ---------------------------------------------------------------- pure functions (tested offline)

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_inputs(inputs):
    """Returns a list of problems in plain words (empty list = usable)."""
    problems = []
    mode = inputs.get("mode", "inspect")
    if mode not in ("inspect", "preview", "apply"):
        return ["mode must be inspect, preview or apply"]
    if mode == "inspect":
        return problems
    pattern = inputs.get("pattern")
    result = inputs.get("result", "curves")
    if result not in ("curves", "relief", "holes"):
        return ["result must be curves, relief or holes"]
    allowed = {"curves": PATTERNS, "relief": RELIEF_PATTERNS, "holes": CELL_PATTERNS}[result]
    if pattern not in allowed:
        problems.append("for %s, pattern must be one of: %s" % (result, ", ".join(allowed)))
    if inputs.get("method", "auto") not in ("auto",) + tuple(METHODS):
        problems.append("method must be auto, size, balanced or angle")
    fade = inputs.get("fade", "none")
    if result != "curves":
        if fade not in FADES:
            problems.append("fade must be one of: " + ", ".join(FADES))
        seed = inputs.get("seed", 1)
        if not isinstance(seed, int) or isinstance(seed, bool):
            problems.append("seed must be a whole number")
        center = inputs.get("center", [0.5, 0.5])
        if not isinstance(center, (list, tuple)) or len(center) != 2 or not all(_number(c) for c in center):
            problems.append("center must be two numbers, for example [0.5, 0.5]")
        elif not all(0 <= c <= 1 for c in center):
            problems.append("center must be two numbers from 0 to 1: [0.5, 0.5] is the middle")
    if result == "relief":
        if not _number(inputs.get("spacing")) or inputs["spacing"] <= 0:
            problems.append("spacing must be a number above 0")
        if not _number(inputs.get("height")) or inputs["height"] == 0:
            problems.append("height must be a number, and not 0")
        if not _number(inputs.get("border_fade", 0)) or inputs.get("border_fade", 0) < 0:
            problems.append("border_fade must be 0 or more")
    elif pattern in CELL_PATTERNS:
        size, spacing = inputs.get("size"), inputs.get("spacing")
        if result == "holes":
            small = inputs.get("size_min", size)
            if not _number(inputs.get("thickness")) or inputs["thickness"] <= 0:
                problems.append("thickness must be a number above 0")
            if _number(size) and (not _number(small) or not 0 < small <= size):
                problems.append("size_min must be a number above 0, and at most the size")
            elif small != size and fade == "none":
                problems.append("size_min needs fade: say where the holes are smallest")
            elif small == size and fade != "none":
                problems.append("fade needs size_min for holes: a smallest size that is below the size")
            if _number(size) and _number(spacing) and 0 < size <= spacing < 1.0999999 * size:
                problems.append("spacing must be at least 1.1 times the size, so that material stays between the holes")
        if not _number(size) or size <= 0:
            problems.append("size must be a number above 0")
        elif not _number(spacing) or spacing < size:
            problems.append("spacing must be a number, and at least the size")
    for key in ("angle", "offset"):
        if not _number(inputs.get(key, 0)):
            problems.append(key + " must be a number")
    aspect = inputs.get("aspect", 1.0)
    if not _number(aspect) or aspect <= 0:
        problems.append("aspect must be a number above 0")
    if pattern == "curves" and not inputs.get("curve_ids"):
        problems.append("curves needs curve_ids: the ids of the flat curves")
    if mode == "apply":
        expect = inputs.get("expect_count")
        if not isinstance(expect, int) or isinstance(expect, bool):
            problems.append("apply needs expect_count: the count of the preview that the user approved")
    return problems


def shape_problems(closed, manifold, pieces, loop_lengths, euler):
    """Says in plain words why a shape cannot be flattened. Empty list = usable.

    A flat sheet with windows and a pipe with two open ends have the same topology. The border
    lengths tell them apart: a window is much shorter than the outer border.
    """
    if closed or not loop_lengths:
        return ["The shape is closed. Extract only the faces that get the pattern (ExtractSrf)."]
    if not manifold:
        return ["Three or more surfaces meet at one edge. Select only the outer faces."]
    if pieces != 1:
        return ["The selection has %d separate pieces. Join them first (Join), or do one piece at a time." % pieces]
    loops = sorted(loop_lengths, reverse=True)
    if euler != 2 - len(loops):
        return ["The shape has a handle, like a ring. Cut it open first (Split)."]
    if len(loops) > 1 and loops[1] > 0.5 * loops[0]:
        return ["The shape is open at two ends, like a pipe. Cut it along one line and remove a thin strip "
                "there, so that it can unroll."]
    return []


def lattice(pattern, spacing, aspect, box, angle):
    """Cell centers that cover box = (x0, y0, x1, y1), turned by angle (degrees) about its center."""
    row = spacing * aspect / 2.0 if pattern == "diamonds" else spacing * math.sqrt(3) / 2.0
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    reach = math.hypot(box[2] - box[0], box[3] - box[1]) / 2.0 + spacing
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    nj, ni = int(math.ceil(reach / row)), int(math.ceil(reach / spacing)) + 1
    out = []
    for j in range(-nj, nj + 1):
        shift = spacing / 2.0 if j % 2 else 0.0
        for i in range(-ni, ni + 1):
            x, y = i * spacing + shift, j * row
            px, py = cx + x * ca - y * sa, cy + x * sa + y * ca
            if box[0] <= px <= box[2] and box[1] <= py <= box[3]:
                out.append((px, py))
    return out


def lattice_estimate(pattern, spacing, aspect, area):
    """Number of cells that fit on an area, without building them."""
    row = spacing * aspect / 2.0 if pattern == "diamonds" else spacing * math.sqrt(3) / 2.0
    return area / (spacing * row)


def cell_outline(pattern, center, size, aspect, angle, max_step):
    """Closed list of (x, y) (first point = last point). Straight sides are divided to max_step."""
    if pattern == "circles":
        n = max(24, min(96, int(math.ceil(math.pi * size / max_step))))
        corners = [(size / 2.0 * math.cos(2 * math.pi * k / n), size / 2.0 * math.sin(2 * math.pi * k / n))
                   for k in range(n)]
        parts = 1
    else:
        if pattern == "hexagons":
            r = size / math.sqrt(3)
            corners = [(r * math.cos(math.radians(30 + 60 * k)), r * math.sin(math.radians(30 + 60 * k)))
                       for k in range(6)]
        else:
            w, h = size / 2.0, size * aspect / 2.0
            corners = [(w, 0.0), (0.0, h), (-w, 0.0), (0.0, -h)]
        side = math.hypot(corners[1][0] - corners[0][0], corners[1][1] - corners[0][1])
        parts = max(2, min(32, int(math.ceil(side / max_step))))
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts = []
    for k, a in enumerate(corners):
        b = corners[(k + 1) % len(corners)]
        for s in range(parts):
            t = s / float(parts)
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            pts.append((center[0] + x * ca - y * sa, center[1] + x * sa + y * ca))
    pts.append(pts[0])
    return pts


def point_in_polygon(p, poly):
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def triangle_stretch(p3, p2):
    """p3: 3 points (x, y, z). p2: the same triangle, flat (x, y).
    Returns (largest, smallest) length ratio flat/3D and the signed flat area. None = no area in 3D."""
    a = [p3[1][k] - p3[0][k] for k in range(3)]
    b = [p3[2][k] - p3[0][k] for k in range(3)]
    la = math.sqrt(sum(v * v for v in a))
    if la < 1e-12:
        return None
    bx = sum(u * v for u, v in zip(a, b)) / la
    by2 = sum(v * v for v in b) - bx * bx
    if by2 < 1e-18:
        return None
    by = math.sqrt(by2)
    ux, uy = p2[1][0] - p2[0][0], p2[1][1] - p2[0][1]
    vx, vy = p2[2][0] - p2[0][0], p2[2][1] - p2[0][1]
    j11, j21 = ux / la, uy / la
    j12, j22 = (vx - j11 * bx) / by, (vy - j21 * bx) / by
    s = (j11 * j11 + j12 * j12 + j21 * j21 + j22 * j22) / 2.0
    d = j11 * j22 - j12 * j21
    t = math.sqrt(max(0.0, s * s - d * d))
    return math.sqrt(s + t), math.sqrt(max(0.0, s - t)), (ux * vy - vx * uy) / 2.0


def weighted_percentile(pairs, q):
    """pairs: [(value, weight)]. q from 0 to 1."""
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    run = 0.0
    for v, w in pairs:
        run += w
        if run >= q * total:
            return v
    return pairs[-1][0]


def length_error(largest, smallest):
    """Worst length change of one triangle, as a fraction. 0.1 = 10 percent too long or too short."""
    return max(largest, 1.0 / max(smallest, 1e-9)) - 1.0


def pick_method(reports):
    """reports: {name: {"usable", "length_error_p95", "size_error_p95"}}.
    The usable method with the least length error plus size error. Length error alone is not enough:
    people see holes of different sizes sooner than holes that are slightly oval."""
    usable = [(r["length_error_p95"] + r["size_error_p95"], n) for n, r in reports.items() if r.get("usable")]
    return min(usable)[1] if usable else None


def size_error(largest, smallest):
    """Change of the cell size (square root of the area), as a fraction."""
    k = math.sqrt(max(largest * smallest, 1e-18))
    return max(k, 1.0 / k) - 1.0


def rating(error_p95):
    if error_p95 <= 0.05:
        return "low"
    return "medium" if error_p95 <= 0.15 else "high"


def outline_length(pts):
    return sum(math.sqrt(sum((u - v) ** 2 for u, v in zip(a, b))) for a, b in zip(pts, pts[1:]))


def outline_area_3d(pts):
    """Area of a nearly flat closed outline in 3D."""
    s = [0.0, 0.0, 0.0]
    o = pts[0]
    for a, b in zip(pts[1:], pts[2:]):
        u = [a[k] - o[k] for k in range(3)]
        v = [b[k] - o[k] for k in range(3)]
        s[0] += u[1] * v[2] - u[2] * v[1]
        s[1] += u[2] * v[0] - u[0] * v[2]
        s[2] += u[0] * v[1] - u[1] * v[0]
    return math.sqrt(sum(c * c for c in s)) / 2.0


def axon(p):
    """Parallel view from the south-west, from above."""
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    x, y = p[0] * c + p[1] * s, -p[0] * s + p[1] * c
    return x, y * 0.6 + p[2] * 0.8


def svg_picture(flat_border, flat_cells, border_3d, cells_3d):
    """Two drawings side by side: the 3D result and the flat layout. Returns SVG text."""
    def block(border, cells, x0):
        pts = [p for line in border + cells for p in line]
        lo = (min(p[0] for p in pts), min(p[1] for p in pts))
        hi = (max(p[0] for p in pts), max(p[1] for p in pts))
        k = min(560.0 / max(hi[0] - lo[0], 1e-9), 440.0 / max(hi[1] - lo[1], 1e-9))
        out = []
        for lines, color, width in ((cells, "#b03020", 1.0), (border, "#222222", 1.6)):
            for line in lines:
                d = " ".join("%.1f,%.1f" % (x0 + 20 + (p[0] - lo[0]) * k, 500 - (p[1] - lo[1]) * k) for p in line)
                out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s"/>' % (d, color, width))
        return out
    body = block([[axon(p) for p in l] for l in border_3d], [[axon(p) for p in l] for l in cells_3d], 0)
    body += block(flat_border, flat_cells, 600)
    text = ('<text x="20" y="30" font-family="sans-serif" font-size="16">3D result</text>'
            '<text x="620" y="30" font-family="sans-serif" font-size="16">Flat layout</text>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 520" width="1200" height="520">'
            '<rect width="1200" height="520" fill="#ffffff"/>' + text + "".join(body) + "</svg>")


# ---------------------------------------------------------------- relief and holes (tested offline)

def smooth_step(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def make_waves(seed, length, count=24):
    """Waves of one length in random directions. The same seed always gives the same waves."""
    rng = random.Random(seed)
    k = 2.0 * math.pi / length
    out = []
    for i in range(count):
        a = math.pi * (i + rng.random()) / count  # spread the directions, so that no direction wins
        out.append((k * math.cos(a), k * math.sin(a), 2.0 * math.pi * rng.random()))
    return out


def wave_field(waves, x, y):
    """Value (about -2 to 2) and its slope in x and y."""
    f = gx = gy = 0.0
    for kx, ky, phase in waves:
        a = kx * x + ky * y + phase
        s = math.sin(a)
        f += math.cos(a)
        gx -= kx * s
        gy -= ky * s
    k = math.sqrt(2.0 / len(waves))
    return f * k, gx * k, gy * k


def saw(position, period, riser):
    """A wave from 0 to 1 with a long side and a short side. It has no sharp edge: the slope is 0 at the
    top and at the bottom. The short side is never narrower than `riser`, so the mesh can show it smoothly."""
    f = position - math.floor(position)
    r = min(0.5, max(0.35, riser / period))
    return 1.0 - smooth_step(0.0, 1.0 - r, f) if f < 1.0 - r else smooth_step(1.0 - r, 1.0, f)


def relief_function(pattern, spacing, angle, aspect, seed, center, riser):
    """Returns height(x, y) from 0 to 1. riser = the smallest width that the mesh can show."""
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    cx, cy = center
    if pattern == "maze":
        waves = make_waves(seed, spacing)
    elif pattern == "contours":
        waves = make_waves(seed, 8.0 * spacing)

    def height(x, y):
        dx, dy = x - cx, y - cy
        u, v = (dx * ca + dy * sa) / spacing, (-dx * sa + dy * ca) / spacing
        if pattern == "ribs":
            return 0.5 + 0.5 * math.cos(2.0 * math.pi * v)
        if pattern == "fins":
            return saw(v, spacing, riser)
        if pattern == "ripples":
            return 0.5 + 0.5 * math.cos(2.0 * math.pi * math.hypot(u, v / aspect))
        if pattern == "diamonds":
            return 0.5 + 0.5 * math.cos(math.pi * (u + v / aspect)) * math.cos(math.pi * (u - v / aspect))
        if pattern == "maze":
            f = 0.9 * wave_field(waves, dx, dy)[0]
            return 0.5 + 0.5 * f / math.sqrt(1.0 + f * f)
        f, gx, gy = wave_field(waves, dx, dy)
        slope = math.hypot(gx - 0.5 * sa / spacing, gy + 0.5 * ca / spacing)
        period = 1.0 / max(slope, 0.2 / spacing)  # distance to the next line, here
        return min(1.0, period / spacing) * saw(f + 0.5 * v, period, riser)
    return height


def fade_function(fade, box, center, seed):
    """Returns weight(x, y) from 0 (the pattern is gone or smallest) to 1 (full)."""
    w, h = max(box[2] - box[0], 1e-9), max(box[3] - box[1], 1e-9)
    if fade == "waves":
        waves = make_waves(seed + 1, 0.5 * math.sqrt(w * h))
        return lambda x, y: smooth_step(-1.2, 1.2, wave_field(waves, x - box[0], y - box[1])[0])
    return {
        "none": lambda x, y: 1.0,
        "left": lambda x, y: smooth_step(0.05, 0.85, (x - box[0]) / w),
        "right": lambda x, y: smooth_step(0.05, 0.85, (box[2] - x) / w),
        "bottom": lambda x, y: smooth_step(0.05, 0.85, (y - box[1]) / h),
        "top": lambda x, y: smooth_step(0.05, 0.85, (box[3] - y) / h),
        "outside": lambda x, y: 1.0 - smooth_step(0.35, 1.0, math.hypot(
            (x - center[0]) / (0.5 * w), (y - center[1]) / (0.5 * h))),
    }[fade]


def refine(points, tris, limit, max_tris, near=None):
    """Splits every edge that is longer than limit. Neighbors always stay connected.
    points: tuples that start with x, y, z; all other values are carried along.
    near(start, end, middle, length), if given, says whether an edge needs a split. It saves triangles.
    Returns (points, tris), or None if the result has more than max_tris."""
    points, tris = list(points), list(tris)
    top = limit * limit
    for _ in range(16):
        middle = {}

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in middle:
                p, q = points[a], points[b]
                d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2
                m = tuple([(s + t) / 2.0 for s, t in zip(p, q)]) if d > top else None
                if m and (near is None or near(p, q, m, math.sqrt(d))):
                    points.append(m)
                    middle[key] = len(points) - 1
                else:
                    middle[key] = None
            return middle[key]
        out = []
        for a, b, c in tris:
            for _turn in range(3):  # turn the triangle until its split edges come first
                x, y, z = mid(a, b), mid(b, c), mid(c, a)
                if (x is None and (y is not None or z is not None)) or (y is None and z is not None):
                    a, b, c = b, c, a
                else:
                    break
            if x is None:
                out.append((a, b, c))
            elif y is None:
                out += [(a, x, c), (x, b, c)]
            elif z is None:
                out += [(x, b, y), (a, x, y), (a, y, c)]
            else:
                out += [(a, x, z), (x, b, y), (z, y, c), (x, y, z)]
        if len(out) > max_tris:
            return None
        if len(out) == len(tris):
            return points, out
        tris = out
    return points, tris


def turn_edges(plan, tris):
    """Replaces needle triangles: turns the shared edge of two triangles when the other diagonal gives better
    angles. A needle makes a visible speck in a relief. All other edges stay: they follow the joints of the
    surface, and a turned edge there makes teeth. plan: the flat (x, y) of each point.
    The points and the outline do not change."""
    tris = [tuple(t) for t in tris]
    owner = {}
    for i, (a, b, c) in enumerate(tris):
        owner[(a, b)] = owner[(b, c)] = owner[(c, a)] = i
    if len(owner) != 3 * len(tris):
        return tris

    def corner(p, q, r):  # the angle at p, as (sine, cosine) times the same length
        ux, uy, vx, vy = q[0] - p[0], q[1] - p[1], r[0] - p[0], r[1] - p[1]
        return ux * vy - uy * vx, ux * vx + uy * vy
    todo, left = [e for e in owner if e[0] < e[1]], 20 * len(tris)
    while todo and left:
        left -= 1
        a, b = todo.pop()
        i, j = owner.get((a, b)), owner.get((b, a))
        if i is None or j is None:
            continue
        c = [k for k in tris[i] if k != a and k != b][0]
        d = [k for k in tris[j] if k != a and k != b][0]
        s1, c1 = corner(plan[c], plan[a], plan[b])
        s2, c2 = corner(plan[d], plan[b], plan[a])
        size = math.sqrt((s1 * s1 + c1 * c1) * (s2 * s2 + c2 * c2))
        if c1 > -0.94 * math.hypot(s1, c1) and c2 > -0.94 * math.hypot(s2, c2):
            continue  # no needle: both angles are below about 160 degrees
        if s1 * c2 + c1 * s2 >= -1e-9 * size or (c, d) in owner or (d, c) in owner:
            continue  # the two angles make less than 180 degrees: a good pair
        if corner(plan[a], plan[d], plan[c])[0] <= 0 or corner(plan[b], plan[c], plan[d])[0] <= 0:
            continue
        del owner[(a, b)], owner[(b, a)]
        tris[i], tris[j] = (a, d, c), (b, c, d)
        owner[(a, d)] = owner[(d, c)] = owner[(c, a)] = i
        owner[(b, c)] = owner[(c, d)] = owner[(d, b)] = j
        todo += [(a, d), (d, b), (b, c), (c, a)]
    return tris


def cross_of(p, q, r):
    ax, ay, az = q[0] - p[0], q[1] - p[1], q[2] - p[2]
    bx, by, bz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
    return ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx


def unit_vector(v):
    d = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / d, v[1] / d, v[2] / d) if d > 1e-30 else (0.0, 0.0, 0.0)


def smooth_normals(points, tris, rounds=2):
    """One unit normal for each point. The rounds make the direction turn slowly across a joint."""
    n = [[0.0, 0.0, 0.0] for _ in points]
    for t in tris:
        c = cross_of(points[t[0]], points[t[1]], points[t[2]])
        for i in t:
            m = n[i]
            m[0] += c[0]
            m[1] += c[1]
            m[2] += c[2]
    n = [unit_vector(v) for v in n]
    for _ in range(rounds):
        s = [[0.0, 0.0, 0.0] for _ in points]
        for a, b, c in tris:
            p, q, r = n[a], n[b], n[c]
            v = (p[0] + q[0] + r[0], p[1] + q[1] + r[1], p[2] + q[2] + r[2])
            for i in (a, b, c):
                m = s[i]
                m[0] += v[0]
                m[1] += v[1]
                m[2] += v[2]
        n = [unit_vector(v) for v in s]
    return n


def smooth_rounds(points, tris, distance):
    """Rounds of smooth_normals that spread a turn over about this distance."""
    edge = weighted_percentile([(math.sqrt(sum((points[a][k] - points[b][k]) ** 2 for k in (0, 1, 2))), 1.0)
                                for a, b, _ in tris], 0.5)
    return int(max(2, min(60, 2.0 * (distance / edge) ** 2)))


def folded_part(before, after, tris):
    """Part of the triangles that turned over: the move was larger than a tight curve allows."""
    bad = 0
    for a, b, c in tris:
        u, v = cross_of(before[a], before[b], before[c]), cross_of(after[a], after[b], after[c])
        bad += 1 if u[0] * v[0] + u[1] * v[1] + u[2] * v[2] < 0 else 0
    return bad / float(max(1, len(tris)))


def cell_distance(pattern, dx, dy, size, aspect):
    """Distance from the edge of a cell at (0, 0). Negative = inside the cell."""
    if pattern == "circles":
        return math.hypot(dx, dy) - size / 2.0
    if pattern == "hexagons":
        h = 0.5 * math.sqrt(3)
        return max(abs(dx), abs(0.5 * dx + h * dy), abs(0.5 * dx - h * dy)) - size / 2.0
    w, h = size / 2.0, size * aspect / 2.0
    return (abs(dx) / w + abs(dy) / h - 1.0) * w * h / math.hypot(w, h)


def hole_feature(pattern, size, small, spacing, aspect):
    """The mesh size that shows the smallest hole and the narrowest bridge between two holes."""
    if pattern == "diamonds":
        gap = (spacing - size) * aspect / math.hypot(1.0, aspect)
        return min(small * min(1.0, aspect) / 5.0, gap / 2.0)
    return min(small / 5.0, (spacing - size) / 2.0)


def connected(sets):
    """Joins sets of point numbers that share a point. Returns one list of point numbers for each group."""
    up = {}

    def top(i):
        while up.setdefault(i, i) != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for s in sets:
        for k in s:
            up[top(k)] = top(s[0])
    out = {}
    for i in list(up):
        out.setdefault(top(i), []).append(i)
    return list(out.values())


def pieces_and_loops(tris):
    """(number of separate pieces, number of border loops) of a mesh. It proves that every hole is there."""
    return len(connected(tris)), len(connected(border_edges(tris)))


def drop_specks(tris, field, snap, pattern, small, aspect):
    """The sharp tip of a diamond can leave a speck: a tiny extra hole beside the real one. Fills it.
    A real hole has mesh points near its middle. A speck has only points near the edge.
    snap: the same value as for cut_holes, because the snap can cut a speck off."""
    field = [snap if abs(f) < snap else f for f in field]
    middle = cell_distance(pattern, 0.0, 0.0, small, aspect)  # of the smallest hole; negative
    inside = connected([[i for i in t if field[i] < 0] for t in tris if min(field[i] for i in t) < 0])
    for group in inside:
        if min(field[i] for i in group) > 0.25 * middle:
            for i in group:
                field[i] = -field[i]
    return field


def cells_field(pattern, cells, aspect, angle, reach):
    """cells: [(x, y, size)]. Returns distance(x, y) to the nearest cell edge; reach = the largest cell radius."""
    grid = {}
    for c in cells:
        grid.setdefault((math.floor(c[0] / reach), math.floor(c[1] / reach)), []).append(c)
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))

    def distance(x, y):
        best = reach
        i, j = math.floor(x / reach), math.floor(y / reach)
        for a in (i - 1, i, i + 1):
            for b in (j - 1, j, j + 1):
                for cx, cy, size in grid.get((a, b), ()):
                    dx, dy = x - cx, y - cy
                    best = min(best, cell_distance(pattern, dx * ca + dy * sa, -dx * sa + dy * ca, size, aspect))
        return best
    return distance


def cut_holes(values, tris, field, snap):
    """Removes the part where field < 0. values: one tuple of numbers for each point.
    Returns (values, tris) with new points on the hole edges."""
    values = list(values)
    field = [snap if abs(f) < snap else f for f in field]
    made, out = {}, []

    def cut(a, b):
        key = (a, b) if a < b else (b, a)
        if key not in made:
            a, b = key
            t = field[a] / (field[a] - field[b])
            values.append(tuple([p + (q - p) * t for p, q in zip(values[a], values[b])]))
            made[key] = len(values) - 1
        return made[key]
    for a, b, c in tris:
        inside = (field[a] < 0) + (field[b] < 0) + (field[c] < 0)
        if inside == 0:
            out.append((a, b, c))
        elif inside < 3:
            while (field[a] < 0) != (inside == 1) or (field[b] < 0) == (field[a] < 0) or (field[c] < 0) == (field[a] < 0):
                a, b, c = b, c, a  # a is the point that is different from the other two
            p, q = cut(a, b), cut(a, c)
            out += [(p, b, c), (p, c, q)] if inside == 1 else [(a, p, q)]
    used = sorted(set(i for t in out for i in t))
    index = dict((old, new) for new, old in enumerate(used))
    return [values[i] for i in used], [(index[a], index[b], index[c]) for a, b, c in out]


def border_edges(tris):
    """Edges that only one triangle uses, in the direction of that triangle."""
    seen = set()
    for a, b, c in tris:
        seen.update(((a, b), (b, c), (c, a)))
    return [(a, b) for a, b in seen if (b, a) not in seen]


def thicken(points, normals, tris, thickness):
    """A closed solid: the sheet, a second sheet at the back, and walls along every border."""
    n = len(points)
    back = [tuple([p[k] - v[k] * thickness for k in (0, 1, 2)]) for p, v in zip(points, normals)]
    out = list(tris) + [(c + n, b + n, a + n) for a, b, c in tris]
    for a, b in sorted(border_edges(tris)):
        out += [(b, a, a + n), (b, a + n, b + n)]
    return list(points) + back, out


def shaded_png(points, tris, views, width=900, height=620):
    """Shaded pictures side by side, as PNG bytes. views: [(right, up, toward the viewer)], unit vectors.
    The side that faces the pattern is gray. The other side is blue."""
    rows = [bytearray() for _ in range(height)]
    for right, up, eye in views:
        flat = [(p[0] * right[0] + p[1] * right[1] + p[2] * right[2], p[0] * up[0] + p[1] * up[1] + p[2] * up[2],
                 p[0] * eye[0] + p[1] * eye[1] + p[2] * eye[2]) for p in points]
        x0, x1 = min(p[0] for p in flat), max(p[0] for p in flat)
        y0, y1 = min(p[1] for p in flat), max(p[1] for p in flat)
        k = min((width - 40) / max(x1 - x0, 1e-9), (height - 40) / max(y1 - y0, 1e-9))
        ox, oy = (width - (x1 - x0) * k) / 2.0, (height - (y1 - y0) * k) / 2.0
        flat = [(ox + (x - x0) * k, height - oy - (y - y0) * k, z * k) for x, y, z in flat]
        depth = [-1e300] * (width * height)
        color = bytearray(b"\x26\x28\x2c" * (width * height))
        for a, b, c in tris:
            p, q, r = flat[a], flat[b], flat[c]
            area = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
            if abs(area) < 1e-12:
                continue
            nx, ny, nz = unit_vector(cross_of(p, q, r))
            front = nz < 0  # the picture has y down, so a front face turns the other way
            if front:
                nx, ny, nz = -nx, -ny, -nz
            light = max(0.0, -0.62 * nx - 0.55 * ny + 0.56 * nz)
            g = 40 + 205 * light
            rgb = (int(g), int(g), int(g * 0.98)) if front else (int(g * 0.55), int(g * 0.7), int(g))
            for y in range(max(0, int(math.ceil(min(p[1], q[1], r[1])))), min(height - 1, int(max(p[1], q[1], r[1]))) + 1):
                for x in range(max(0, int(math.ceil(min(p[0], q[0], r[0])))), min(width - 1, int(max(p[0], q[0], r[0]))) + 1):
                    u = ((q[0] - x) * (r[1] - y) - (q[1] - y) * (r[0] - x)) / area
                    v = ((r[0] - x) * (p[1] - y) - (r[1] - y) * (p[0] - x)) / area
                    if u < -1e-9 or v < -1e-9 or u + v > 1 + 1e-9:
                        continue
                    z = u * p[2] + v * q[2] + (1 - u - v) * r[2]
                    i = y * width + x
                    if z > depth[i]:
                        depth[i] = z
                        color[3 * i:3 * i + 3] = bytearray(rgb)
        for y in range(height):
            rows[y] += color[3 * y * width:3 * (y + 1) * width]

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    head = struct.pack(">IIBBBBB", width * len(views), height, 8, 2, 0, 0, 0)
    body = zlib.compress(b"".join(b"\x00" + bytes(r) for r in rows), 6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", body) + chunk(b"IEND", b"")


# ---------------------------------------------------------------- Rhino part

class Stop(Exception):
    """A problem that the user must fix. The text goes to the user."""


def run(doc, inputs):
    import os
    import tempfile
    import System
    import Rhino
    import Rhino.Geometry as rg

    tol = doc.ModelAbsoluteTolerance
    mode = inputs.get("mode", "inspect")
    problems = validate_inputs(inputs)
    if problems:
        return {"status": "invalid_inputs", "problems": problems}

    def find(sid):
        try:
            return doc.Objects.FindId(System.Guid(sid))
        except Exception:
            return None

    # ---- the surfaces
    ids = inputs.get("object_ids")
    objects = [find(i) for i in ids] if ids else list(doc.Objects.GetSelectedObjects(False, False))
    if not objects or any(o is None for o in objects):
        raise Stop("No surface found. Select the surface in Rhino, then run this again."
                   if not ids else "At least one object id does not exist in this document.")
    targets = []
    for o in objects:
        g = o.Geometry
        if isinstance(g, rg.Mesh):
            targets.append(g.DuplicateMesh())
        elif isinstance(g, rg.SubD):
            targets.append(g.ToBrep())
        elif isinstance(g, rg.Extrusion):
            targets.append(g.ToBrep(True))
        elif isinstance(g, rg.Brep):
            targets.append(g.DuplicateBrep())
        else:
            raise Stop("A selected object is a %s. Select only surfaces, polysurfaces, meshes or SubD objects. "
                       "Explode a block first." % o.ObjectType)
    area = 0.0
    for g in targets:
        props = rg.AreaMassProperties.Compute(g)
        area += props.Area if props else 0.0
    if area <= 0:
        raise Stop("Rhino cannot compute the area of the selection. Run Check on it.")
    # Work near the origin: far from it, mesh points lose precision. The targets are copies.
    # `home` brings every result back to its place.
    whole = rg.BoundingBox.Empty
    for g in targets:
        whole.Union(g.GetBoundingBox(True))
    home = rg.Vector3d(whole.Center)
    for g in targets:
        g.Translate(-home)
    # A tolerance that is very small for the size of the shape only finds noise.
    tol = max(tol, 1e-5 * whole.Diagonal.Length)

    # ---- one clean triangle mesh. The size of the triangles follows the pattern.
    coarse, fine = math.sqrt(2 * area / 8000.0), math.sqrt(2 * area / float(MAX_FACES))
    result = inputs.get("result", "curves")
    size = inputs.get("size") if inputs.get("pattern") in CELL_PATTERNS and result != "relief" else None
    edge = max(fine, min(coarse, size / 2.0) if size and result == "curves" else coarse)

    raw = rg.Mesh()
    for g in targets:
        if isinstance(g, rg.Mesh):
            raw.Append(g)
            continue
        mp = rg.MeshingParameters()
        mp.MaximumEdgeLength = edge
        mp.MinimumEdgeLength = edge * 0.05
        mp.JaggedSeams = False
        mp.SimplePlanes = False
        for part in rg.Mesh.CreateFromBrep(g, mp) or []:
            raw.Append(part)
    raw.Faces.ConvertQuadsToTriangles()
    raw.Vertices.CombineIdentical(True, True)
    naked = raw.GetNakedEdges()
    # Joined faces can leave thin cracks in the mesh. Close them. Leave real openings.
    # A gap that the user cut to open a pipe is a real opening: keep the limit small.
    crack = max(2 * tol, min(10 * tol, edge * 0.02))
    raw.HealNakedEdges(crack)
    mesh = rg.Mesh()  # a new mesh: the healed one keeps old border data
    for i in range(raw.Vertices.Count):
        mesh.Vertices.Add(raw.Vertices.Point3dAt(i))
    for i in range(raw.Faces.Count):
        mesh.Faces.AddFace(raw.Faces[i])
    mesh.Vertices.CombineIdentical(True, True)
    mesh.Weld(math.pi)
    mesh.Faces.CullDegenerateFaces()
    mesh.Compact()
    mesh.UnifyNormals()
    mesh.Normals.ComputeNormals()

    borders = [[(p.X, p.Y, p.Z) for p in e] for e in (mesh.GetNakedEdges() or [])]
    closed = bool(mesh.IsClosed)
    answer = mesh.IsManifold(True)
    manifold = bool(answer[0] if isinstance(answer, tuple) else answer)
    euler = mesh.TopologyVertices.Count - mesh.TopologyEdges.Count + mesh.Faces.Count
    trouble = shape_problems(closed, manifold, mesh.DisjointMeshCount, [outline_length(b) for b in borders], euler)
    units = str(doc.ModelUnitSystem)
    base = {"mode": mode, "document": doc.Name or "(not saved)", "units": units, "objects": len(objects),
            "object_ids": [str(o.Id) for o in objects], "surface_area": round(area, 4),
            "openings_in_surface": max(0, len(borders) - 1), "mesh_triangles": mesh.Faces.Count,
            "cracks_closed": max(0, (len(naked) if naked else 0) - len(borders))}
    if trouble:
        base["smallest_gap_kept"] = round(2 * crack, 6)
        base.update({"status": "not_usable", "problems": trouble})
        return base
    if mode == "inspect":
        bb = mesh.GetBoundingBox(True)
        base.update({"status": "ok", "usable": True,
                     "box": [round(bb.Max[k] - bb.Min[k], 4) for k in range(3)],
                     "suggested_spacing": float("%.1g" % math.sqrt(area / 300.0))})
        return base

    pattern = inputs["pattern"]
    spacing, aspect = inputs.get("spacing"), inputs.get("aspect", 1.0)
    angle, offset = inputs.get("angle", 0), inputs.get("offset", 0)
    if result != "curves":
        # Triangles that are small enough to show the pattern. An even triangle has the area 0.433 * side^2.
        if result == "holes":
            feature = hole_feature(pattern, size, inputs.get("size_min", size), spacing, aspect)
        else:  # flat diamonds and rings have ridges that are closer together in one direction
            feature = spacing * (min(1.0, aspect) if pattern in ("diamonds", "ripples") else 1.0) / 12.0
        need = 2.3 * area / feature ** 2
        if result == "relief" and need > MAX_FINE:
            raise Stop("The pattern is too fine for a surface of this area. Use a spacing of at least %.3g, or a "
                       "part of the surface." % (1.05 * spacing * math.sqrt(need / MAX_FINE)))
    if size:
        guess = lattice_estimate(pattern, spacing, aspect, area)
        if guess > MAX_CELLS:
            raise Stop("This gives about %d cells. The limit is %d. Use a larger spacing, or a part of the surface."
                       % (int(guess), MAX_CELLS))

    # ---- flatten
    nv, nf = mesh.Vertices.Count, mesh.Faces.Count
    v3 = [mesh.Vertices.Point3dAt(i) for i in range(nv)]
    c3 = [(p.X, p.Y, p.Z) for p in v3]
    tris = [(mesh.Faces[i].A, mesh.Faces[i].B, mesh.Faces[i].C) for i in range(nf)]

    # The flat shape gets the direction that a person expects: X to the right, up is up.
    normal = rg.Vector3d.Zero
    for a, b, c in tris:
        normal += rg.Vector3d.CrossProduct(v3[b] - v3[a], v3[c] - v3[a])
    if not normal.Unitize():
        normal = rg.Vector3d.ZAxis
    up = rg.Vector3d.YAxis if abs(normal.Z) > 0.7 else rg.Vector3d.ZAxis
    right = rg.Vector3d.CrossProduct(up, normal)
    right.Unitize()
    up = rg.Vector3d.CrossProduct(normal, right)
    bb3 = mesh.GetBoundingBox(True)
    gap = 0.1 * bb3.Diagonal.Length

    def flatten(name):
        work = mesh.DuplicateMesh()
        if name == "Squish":
            flat = rg.Squisher().SquishMesh(rg.SquishParameters.Default, work)
            if flat is None or flat.Vertices.Count != nv or flat.Faces.Count != nf:
                return None, {"usable": False, "why": "Rhino could not flatten the shape"}
            if any((flat.Faces[i].A, flat.Faces[i].B, flat.Faces[i].C) != tris[i] for i in range(nf)):
                return None, {"usable": False, "why": "Rhino changed the triangle order"}
            uv = [(p.X, p.Y) for p in (flat.Vertices.Point3dAt(i) for i in range(nv))]
        else:
            tool = rg.MeshUnwrapper(work)
            ok = tool.Unwrap(getattr(rg.MeshUnwrapMethod, name))
            tool.Dispose()
            if not ok or work.TextureCoordinates.Count != nv:
                return None, {"usable": False, "why": "Rhino could not flatten the shape"}
            uv = [(float(t.X), float(t.Y)) for t in (work.TextureCoordinates[i] for i in range(nv))]

        def measure(points):
            rows = []
            for t in tris:
                r = triangle_stretch([c3[k] for k in t], [points[k] for k in t])
                if r:
                    rows.append(r)
            return rows
        rows = measure(uv)
        flat_area = sum(r[2] for r in rows)
        if flat_area < 0:
            uv = [(-x, y) for x, y in uv]
        if abs(flat_area) < 1e-12:
            return None, {"usable": False, "why": "the flat shape has no area"}
        area3 = sum(abs(r[2]) / max(r[0] * r[1], 1e-18) for r in rows)
        k = math.sqrt(area3 / abs(flat_area))
        # Turn the flat shape to fit the view of the 3D shape.
        mu = [sum(p[i] for p in uv) / nv for i in (0, 1)]
        dot = cross = 0.0
        for p, q in zip(v3, uv):
            w = rg.Vector3d(p)
            tx, ty = w * right, w * up
            x, y = q[0] - mu[0], q[1] - mu[1]
            dot += x * tx + y * ty
            cross += x * ty - y * tx
        turn = math.atan2(cross, dot)
        ca, sa = math.cos(turn) * k, math.sin(turn) * k
        uv = [((x - mu[0]) * ca - (y - mu[1]) * sa, (x - mu[0]) * sa + (y - mu[1]) * ca) for x, y in uv]
        # Put the flat shape to the right of the 3D shape, on the world XY plane.
        dx = bb3.Max.X + gap - min(p[0] for p in uv)
        dy = bb3.Min.Y - min(p[1] for p in uv)
        uv = [(x + dx, y + dy) for x, y in uv]
        rows = measure(uv)
        weights = [abs(r[2]) for r in rows]
        flipped = sum(1 for r in rows if r[2] <= 0)
        err = [(length_error(r[0], r[1]), w) for r, w in zip(rows, weights)]
        m = mesh.DuplicateMesh()
        for i, (x, y) in enumerate(uv):
            m.Vertices.SetVertex(i, x, y, 0.0)
        overlap = False
        for e in m.GetNakedEdges() or []:
            hits = rg.Intersect.Intersection.CurveSelf(rg.PolylineCurve(e), tol)
            overlap = overlap or bool(hits and hits.Count)
        rep = {"usable": not flipped and not overlap,
               "length_error_median": round(weighted_percentile(err, 0.5), 4),
               "length_error_p95": round(weighted_percentile(err, 0.95), 4),
               "length_error_max": round(max(e for e, _ in err), 4),
               "size_error_p95": round(weighted_percentile(
                   [(size_error(r[0], r[1]), w) for r, w in zip(rows, weights)], 0.95), 4)}
        if flipped or overlap:
            rep["why"] = "the flat shape folds over itself"
        return m, rep

    wanted = inputs.get("method", "auto")
    names = list(METHODS) if wanted == "auto" else [wanted]
    flats, reports = {}, {}
    for n in names:
        flats[n], reports[n] = flatten(METHODS[n])
    chosen = pick_method(reports)
    base["methods"] = reports
    if chosen is None:
        base.update({"status": "not_usable",
                     "problems": ["The shape cannot lie flat in one piece. Split it into simpler parts, "
                                  "for example at a sharp corner."]})
        return base
    flat, rep = flats[chosen], reports[chosen]
    flat_borders = [[(p.X, p.Y) for p in e] for e in flat.GetNakedEdges()]
    flat_borders.sort(key=outline_length, reverse=True)
    holes = flat_borders[1:]
    on_flat = max(1e-6 * bb3.Diagonal.Length, 1e-9)

    # ---- map a flat point to 3D
    def locate(x, y):
        p = rg.Point3d(x, y, 0.0)
        hit = flat.ClosestMeshPoint(p, 0.0)
        return hit if hit is not None and hit.Point.DistanceTo(p) <= on_flat else None

    def to_3d(hit):
        t = hit.T
        q = mesh.PointAt(hit.FaceIndex, t[0], t[1], t[2], t[3])
        n = mesh.NormalAt(hit.FaceIndex, t[0], t[1], t[2], t[3])
        best = None
        for g in targets:  # pull to the real surface: the mesh is only near it
            c = g.ClosestPoint(q)
            if best is None or c.DistanceTo(q) < best.DistanceTo(q):
                best = c
        r = best + n * offset
        return (r.X, r.Y, r.Z)

    flat_lines, lines, is_loop, dropped, trimmed = [], [], [], 0, 0

    def add_loop(pts):
        hits = [locate(x, y) for x, y in pts[:-1]]
        if any(h is None for h in hits) or any(point_in_polygon(h[0], pts[:-1]) for h in holes):
            return False
        q = [to_3d(h) for h in hits]
        flat_lines.append(pts)
        lines.append(q + [q[0]])
        is_loop.append(True)
        return True

    if result != "curves":
        return make_mesh(locals())
    if pattern in CELL_PATTERNS:
        fb = flat.GetBoundingBox(True)
        for c in lattice(pattern, spacing, aspect, (fb.Min.X, fb.Min.Y, fb.Max.X, fb.Max.Y), angle):
            pts = cell_outline(pattern, c, size, aspect, angle, max(edge, size / 12.0))
            if not add_loop(pts):
                # Count only the cells that touch the surface.
                dropped += 1 if locate(*c) or any(locate(*p) for p in pts[:-1]) else 0
    elif pattern == "curves":
        for sid in inputs["curve_ids"]:
            o = find(sid)
            if o is None or not isinstance(o.Geometry, rg.Curve):
                raise Stop("A curve id does not exist, or it is not a curve: %s" % sid)
            crv = o.Geometry
            step = max(edge / 2.0, 10 * tol)
            ok, pl = crv.TryGetPolyline()
            corners = [crv.ClosestPoint(p)[1] for p in pl] if ok else []
            n = max(8, min(2000, int(math.ceil(crv.GetLength() / step))))
            params = sorted(set(list(crv.DivideByCount(n, True)) + corners + [crv.Domain.Min, crv.Domain.Max]))
            pts = [(p.X - home.X, p.Y - home.Y) for p in (crv.PointAt(t) for t in params)]
            if any(abs(crv.PointAt(t).Z) > 10 * tol for t in params):
                raise Stop("The flat curves must lie on the world XY plane (Z = 0), inside the flat outline.")
            if crv.IsClosed:
                pts[-1] = pts[0]
                dropped += 0 if add_loop(pts) else 1
                continue
            # An open curve keeps the parts that are inside the outline.
            runs, now = [], []
            for a in pts:
                if locate(*a) is not None:
                    if not now and a is not pts[0]:
                        now.append(edge_point(locate, a, before))
                    now.append(a)
                elif now:
                    now.append(edge_point(locate, now[-1], a))
                    runs.append(now)
                    now = []
                before = a
            if now:
                runs.append(now)
            if not runs:
                dropped += 1
            elif len(runs) > 1 or len(runs[0]) != len(pts):
                trimmed += 1
            for r in runs:
                if len(r) > 1:
                    flat_lines.append(r)
                    lines.append([to_3d(locate(*p)) for p in r])
                    is_loop.append(False)

    count = len(lines)
    ratios = [outline_length(q) / outline_length(p) for p, q in zip(flat_lines, lines) if outline_length(p) > 0]
    base.update({"status": "ok", "pattern": pattern, "method_used": chosen,
                 "distortion": rating(rep["length_error_p95"]), "count": count,
                 "dropped_at_border": dropped, "trimmed_at_border": trimmed,
                 "size_on_surface_percent": [round(100 * min(ratios), 1), round(100 * max(ratios), 1)] if ratios else None})
    if any(is_loop) and offset == 0:
        opened = sum(outline_area_3d(q) for q, l in zip(lines, is_loop) if l)
        base["pattern_area_percent"] = round(100 * opened / area, 1)
    if pattern != "outline" and not count:
        base.update({"status": "empty", "problems": ["No part of the pattern fits inside the outline. "
                                                     "Use a smaller size, or move the curves inside it."]})
        return base

    if mode == "preview":
        folder = os.path.join(tempfile.gettempdir(), "am-rhino-surface-pattern")
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, "preview.svg")
        with open(path, "w") as fh:
            fh.write(svg_picture(flat_borders, flat_lines, borders, lines))
        base["preview_file"] = path
        return base

    # ---- apply
    if inputs["expect_count"] != count:
        base.update({"status": "changed", "problems": [
            "The preview had %d curves and the model now gives %d. Show a new preview first."
            % (inputs["expect_count"], count)]})
        return base

    undo = doc.BeginUndoRecord("am-rhino-surface-pattern")
    made = []
    try:
        head, top, add_layer = new_layers(doc, pattern)

        def on_plan(points):
            return [(x + home.X, y + home.Y, 0.0) for x, y in points]
        jobs = [("Flat outline", [(on_plan(b), False) for b in flat_borders], (40, 40, 40))]
        if count and pattern != "curves":
            jobs.append(("Flat pattern", [(on_plan(p), pattern == "circles") for p in flat_lines],
                         (120, 120, 120)))
        if count:
            jobs.append(("3D pattern", [([(x + home.X, y + home.Y, z + home.Z) for x, y, z in q], pattern == "circles")
                                         for q in lines], (176, 48, 32)))
        for name, items, color in jobs:
            attrs = Rhino.DocObjects.ObjectAttributes()
            attrs.LayerIndex = add_layer(name, top, color)
            attrs.AddToGroup(doc.Groups.Add())
            added = 0
            for pts, smooth in items:
                p3 = [rg.Point3d(*p) for p in pts]
                crv = None
                if smooth:
                    crv = rg.Curve.CreateInterpolatedCurve(p3, 3, rg.CurveKnotStyle.ChordPeriodic)
                if crv is None or not crv.IsValid:
                    crv = rg.PolylineCurve(p3)
                if doc.Objects.AddCurve(crv, attrs) != System.Guid.Empty:
                    added += 1
            made.append({"layer": "%s::%s::%s" % (LAYER_ROOT, head, name), "curves": added, "expected": len(items)})
    finally:
        doc.EndUndoRecord(undo)
    doc.Views.Redraw()
    if any(m["curves"] != m["expected"] for m in made):
        base["status"] = "partial"
    base["added"] = made
    base["undo"] = "One Undo in Rhino removes all of this."
    return base


def new_layers(doc, title):
    """Adds "Surface pattern::NN title". Returns its name, its index and a function that adds a layer in it."""
    import System
    import Rhino

    def add_layer(name, parent, color):
        layer = Rhino.DocObjects.Layer()
        layer.Name = name
        layer.ParentLayerId = doc.Layers[parent].Id
        layer.Color = System.Drawing.Color.FromArgb(*color)
        index = doc.Layers.Add(layer)
        if index < 0:
            raise Stop("Rhino refused to add the layer " + name)
        return index
    root = doc.Layers.FindByFullPath(LAYER_ROOT, -1)
    if root < 0:
        layer = Rhino.DocObjects.Layer()
        layer.Name = LAYER_ROOT
        root = doc.Layers.Add(layer)
    n = 1
    while doc.Layers.FindByFullPath("%s::%02d %s" % (LAYER_ROOT, n, title), -1) >= 0:
        n += 1
    head = "%02d %s" % (n, title)
    return head, add_layer(head, root, (0, 0, 0)), add_layer


def make_mesh(job):
    """Relief or holes. job: the local values of run(), after the surface is flat."""
    import os
    import tempfile
    import System
    import Rhino
    import Rhino.Geometry as rg

    doc, inputs, base, home, targets = job["doc"], job["inputs"], job["base"], job["home"], job["targets"]
    result, pattern, feature = job["result"], job["pattern"], job["feature"]
    spacing, aspect, angle, offset = job["spacing"], job["aspect"], job["angle"], job["offset"]
    size, rep, locate, add_loop = job["size"], job["rep"], job["locate"], job["add_loop"]
    flat, borders = job["flat"], job["flat_borders"]
    fb = flat.GetBoundingBox(True)
    box = (fb.Min.X, fb.Min.Y, fb.Max.X, fb.Max.Y)
    rel = inputs.get("center", [0.5, 0.5])
    center = (box[0] + rel[0] * (box[2] - box[0]), box[1] + rel[1] * (box[3] - box[1]))
    seed = inputs.get("seed", 1)
    weight = fade_function(inputs.get("fade", "none"), box, center, seed)

    # The direction of the bumps must turn slowly at a kink between two faces. A quick turn breaks a ridge
    # into a step there. So smooth the directions on the coarse mesh, over about the size of one bump.
    turn = max(2.0 * abs(inputs.get("height", 0)), 0.5 * spacing, inputs.get("thickness", 0))
    normals = smooth_normals(job["c3"], job["tris"], smooth_rounds(job["c3"], job["tris"], turn))
    rows = [c + (p.X, p.Y) + n for c, p, n in zip(job["c3"], [flat.Vertices.Point3dAt(i) for i in
                                                              range(len(job["c3"]))], normals)]
    limit = 1.4 * feature
    dropped, ratios = 0, []
    if result == "relief":
        # Small triangles only where they are needed: on the steep sides and on the round tops.
        coarse_limit, limit = limit, limit / 3.5
        shape = relief_function(pattern, spacing, angle, aspect, seed, center, 0.25 * spacing)
        known = {}
        near = inputs.get("border_fade", 0)
        curves = [rg.PolylineCurve([rg.Point3d(x, y, 0.0) for x, y in b]) for b in borders] if near > 0 else []

        def border_weight(x, y):
            p, d = rg.Point3d(x, y, 0.0), near
            for c in curves:
                ok, t = c.ClosestPoint(p, d)
                d = min(d, c.PointAt(t).DistanceTo(p)) if ok else d
            return smooth_step(0.0, near, d) if curves else 1.0

        def bump(x, y):
            if (x, y) not in known:
                known[(x, y)] = shape(x, y) * weight(x, y) * border_weight(x, y)
            return known[(x, y)]

        def split(p, q, m, length):
            return length > coarse_limit or abs(
                bump(m[3], m[4]) - (bump(p[3], p[4]) + bump(q[3], q[4])) / 2.0) > MAX_MISS
    else:
        small = inputs.get("size_min", size)
        cells = []
        for c in lattice(pattern, spacing, aspect, box, angle):
            w = small + (size - small) * weight(*c)
            # A little space around the hole: a hole must not cut into the border.
            wide = cell_outline(pattern, c, w + 3.0 * limit, aspect, angle, w / 6.0)
            true = cell_outline(pattern, c, w, aspect, angle, w / 6.0)
            if all(locate(*p) for p in wide[:-1]) and add_loop(true):
                cells.append(c + (w,))
            elif locate(*c) or any(locate(*p) for p in true[:-1]):
                dropped += 1
        if not cells:
            base.update({"status": "empty", "count": 0, "problems": [
                "No hole fits inside the outline. Use a smaller size, or a smaller spacing."]})
            return base
        ratios = [outline_length(q) / outline_length(p) for p, q in zip(job["flat_lines"], job["lines"])]
        reach = size / 2.0 * max(1.0, aspect, 2.0 / math.sqrt(3)) * 1.01
        field = cells_field(pattern, cells, aspect, angle, reach)

        def split(p, q, m, length):
            return abs(field(m[3], m[4])) < length
    fine = refine(rows, job["tris"], limit, MAX_FINE, split)
    if fine is None:
        raise Stop("The pattern is too fine for this surface. Use a larger size and spacing, or a part of the surface.")
    rows, tris = fine
    plan = [(r[3], r[4]) for r in rows]
    tris = turn_edges(plan, tris)
    points = []
    for r in rows:  # pull to the real surface: the coarse mesh is only near it
        q = rg.Point3d(r[0], r[1], r[2])
        best = None
        for g in targets:
            c = g.ClosestPoint(q)
            if best is None or c.DistanceTo(q) < best.DistanceTo(q):
                best = c
        points.append((best.X, best.Y, best.Z))
    normals = [unit_vector(r[5:]) for r in rows]

    if result == "relief":
        high = [inputs["height"] * bump(x, y) for x, y in plan]
        moved = [tuple([p[k] + n[k] * (h + offset) for k in (0, 1, 2)]) for p, n, h in zip(points, normals, high)]
        folded = folded_part(points, moved, tris)
        if max(abs(h) for h in high) < 0.01 * abs(inputs["height"]):
            raise Stop("The relief is flat everywhere. Use a smaller border_fade, or another fade or center.")
        count = len(tris)
        base["height_range"] = [round(min(high), 4), round(max(high), 4)]
        word = "height"
    else:
        values = [p + n for p, n in zip(points, normals)]
        values, tris = cut_holes(values, tris, drop_specks(
            tris, [field(x, y) for x, y in plan], 0.02 * feature, pattern, small, aspect), 0.02 * feature)
        found = pieces_and_loops(tris)
        if found != (1, len(cells) + len(borders)):
            raise Stop("Some holes run into each other, or a hole is too small for the mesh. Use a larger spacing, "
                       "or a larger smallest hole.")
        normals = [unit_vector(v[3:]) for v in values]
        front = [tuple([v[k] + n[k] * offset for k in (0, 1, 2)]) for v, n in zip(values, normals)]
        back = [tuple([v[k] - n[k] * inputs["thickness"] for k in (0, 1, 2)]) for v, n in zip(front, normals)]
        folded = max(folded_part([v[:3] for v in values], front, tris), folded_part(front, back, tris))
        moved, tris = thicken(front, normals, tris, inputs["thickness"])
        count = len(cells)
        base["hole_sizes"] = [round(min(c[2] for c in cells), 4), round(max(c[2] for c in cells), 4)]
        word = "thickness"

    base.update({"status": "ok", "result": result, "pattern": pattern, "method_used": job["chosen"],
                 "distortion": rating(rep["length_error_p95"]), "count": count, "dropped_at_border": dropped,
                 "result_triangles": len(tris), "folded_percent": round(100.0 * folded, 3)})
    if ratios:
        base["size_on_surface_percent"] = [round(100 * min(ratios), 1), round(100 * max(ratios), 1)]
    if folded > 0.002:
        base.update({"status": "not_usable", "problems": [
            "The %s is too large for the tight curves of this surface: the new mesh folds over itself. "
            "Use a smaller %s%s." % (word, word, ", or the other side (a negative height)" if result == "relief"
                                     else " or offset")]})
        return base

    if inputs["mode"] == "preview":
        n, r, u = [(v.X, v.Y, v.Z) for v in (job["normal"], job["right"], job["up"])]

        def view(side, lift):
            eye = unit_vector([n[k] + side * r[k] + lift * u[k] for k in (0, 1, 2)])
            across = unit_vector(cross_of((0.0, 0.0, 0.0), u, eye))
            return across, cross_of((0.0, 0.0, 0.0), eye, across), eye
        folder = os.path.join(tempfile.gettempdir(), "am-rhino-surface-pattern")
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, "preview.png")
        with open(path, "wb") as fh:
            fh.write(shaded_png(moved, tris, [view(0.7, 0.35), view(-0.7, -0.35)]))
        base["preview_file"] = path
        return base

    if inputs["expect_count"] != count:
        base.update({"status": "changed", "problems": [
            "The preview had the count %d and the model now gives %d. Show a new preview first."
            % (inputs["expect_count"], count)]})
        return base
    out = rg.Mesh()
    out.Vertices.UseDoublePrecisionVertices = True
    for x, y, z in moved:
        out.Vertices.Add(rg.Point3d(x + home.X, y + home.Y, z + home.Z))
    for a, b, c in tris:
        out.Faces.AddFace(a, b, c)
    if result == "holes":
        out.Unweld(math.radians(50), True)  # sharp hole edges in a rendered view
        out.Normals.ComputeNormals()
    else:  # smooth light and shadow: the plain normals of small triangles look rough
        for x, y, z in smooth_normals(moved, tris, 3):
            out.Normals.Add(x, y, z)
    base["closed"] = bool(out.IsClosed)
    if result == "holes" and not (out.IsClosed and out.IsValid):
        raise Stop("The new sheet is not closed, so nothing was added. Use a slightly different size.")
    undo = doc.BeginUndoRecord("am-rhino-surface-pattern")
    try:
        head, top, add_layer = new_layers(doc, "%s %s" % (result, pattern))
        attrs = Rhino.DocObjects.ObjectAttributes()
        attrs.LayerIndex = add_layer("Mesh", top, (150, 148, 144))
        new = doc.Objects.AddMesh(out, attrs)
    finally:
        doc.EndUndoRecord(undo)
    doc.Views.Redraw()
    done = new != System.Guid.Empty
    base["status"] = "ok" if done else "partial"
    base["added"] = [{"layer": "%s::%s::Mesh" % (LAYER_ROOT, head), "meshes": 1 if done else 0, "expected": 1}]
    base["undo"] = "One Undo in Rhino removes all of this."
    return base


def edge_point(locate, inside, outside):
    """The last point on the surface between a point inside and a point outside the flat outline."""
    a, b = inside, outside
    for _ in range(24):
        m = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        if locate(*m) is not None:
            a = m
        else:
            b = m
    return a


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(run(__rhino_doc__, INPUTS)))
    except Stop as stop:
        print(RESULT_PREFIX + json.dumps({"status": "stopped", "problems": [str(stop)]}))
    except Exception as ex:  # report, never crash silently
        import traceback
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex),
                                          "traceback": traceback.format_exc()}))
