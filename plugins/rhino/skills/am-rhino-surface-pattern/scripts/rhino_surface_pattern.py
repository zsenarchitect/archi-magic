# -*- coding: utf-8 -*-
"""am-rhino-surface-pattern: put a flat pattern on a curved surface in the open Rhino 8 or 9 document.

It flattens the surface, lays the pattern on the flat shape, and maps the pattern back to 3D.
It uses only the geometry functions that come with Rhino. It needs no Grasshopper and no add-on.

Modes (INPUTS["mode"]):
  inspect   READ ONLY (default). Is the selected surface usable? If not, what must the user do?
  preview   READ ONLY. Computes the pattern and a distortion report, and writes one SVG picture to
            the temp folder. It does not change the document.
  apply     CHANGES THE MODEL. Adds the curves on new layers, in ONE undo record. Run it only after
            the user saw the preview and said yes. It needs "expect_count" from that preview.

Inputs: put a line `INPUTS = {...}` before this script. Lengths are in document units.
  object_ids   ids of the surfaces. Default: the objects that are selected in Rhino.
  pattern      "circles" | "hexagons" | "diamonds" | "curves" | "outline"
               "curves" uses the user's own curves, drawn inside the flat outline of an earlier apply.
               "outline" gives only the flat outline, so that the user can draw in it.
  size         width of one cell (circle diameter, hexagon across flats, diamond width)
  spacing      distance between cell centers in a row (at least size)
  aspect       diamonds only: height divided by width (default 1.0)
  angle        rotation of the pattern in degrees (default 0)
  offset       height above the surface along its normal (default 0)
  curve_ids    for "curves": ids of the flat curves
  method       "auto" (default) | "size" | "balanced" | "angle"
  expect_count for "apply": the number of 3D curves in the preview

Prints ONE line that starts with AM_RESULT, then a JSON object.
"""
import json
import math

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "

PATTERNS = ("circles", "hexagons", "diamonds", "curves", "outline")
CELL_PATTERNS = ("circles", "hexagons", "diamonds")
# Plain name -> flattening method of Rhino. "size" is the Squish function.
METHODS = {"size": "Squish", "balanced": "ARAP", "angle": "LSCM"}
MAX_CELLS = 5000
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
    if pattern not in PATTERNS:
        problems.append("pattern must be one of: " + ", ".join(PATTERNS))
    if inputs.get("method", "auto") not in ("auto",) + tuple(METHODS):
        problems.append("method must be auto, size, balanced or angle")
    if pattern in CELL_PATTERNS:
        size, spacing = inputs.get("size"), inputs.get("spacing")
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
            problems.append("apply needs expect_count: the curve count of the preview that the user approved")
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
    size = inputs.get("size") if inputs.get("pattern") in CELL_PATTERNS else None
    edge = max(fine, min(coarse, size / 2.0) if size else coarse)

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
    if pattern in CELL_PATTERNS:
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
        root = doc.Layers.FindByFullPath(LAYER_ROOT, -1)
        if root < 0:
            layer = Rhino.DocObjects.Layer()
            layer.Name = LAYER_ROOT
            root = doc.Layers.Add(layer)
        n = 1
        while doc.Layers.FindByFullPath("%s::%02d %s" % (LAYER_ROOT, n, pattern), -1) >= 0:
            n += 1
        head = "%02d %s" % (n, pattern)

        def add_layer(name, parent, color):
            layer = Rhino.DocObjects.Layer()
            layer.Name = name
            layer.ParentLayerId = doc.Layers[parent].Id
            layer.Color = System.Drawing.Color.FromArgb(*color)
            index = doc.Layers.Add(layer)
            if index < 0:
                raise Stop("Rhino refused to add the layer " + name)
            return index
        top = add_layer(head, root, (0, 0, 0))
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
