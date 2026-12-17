#!/usr/bin/env python3
"""Turn an elevation grid file into a terrain spec for am-blender-model.

Pure Python, standard library only. Reads two grid formats:

- SRTM ``.hgt``: a square grid of big-endian int16 heights in metres,
  row 0 at the north edge. The void value is -32768.
- ESRI ASCII grid ``.asc``: a text header (ncols, nrows, xllcorner,
  yllcorner, cellsize, NODATA_value) then rows of numbers, row 0 at
  the north edge. Cell size and heights must already be in metres.

The output is one ``terrain`` object for the am-blender-model JSON
spec (origin, cell_size, heights), a full spec that holds only that
terrain, or an OBJ mesh. This script writes NEW files only; it never
overwrites. It only reads the grid file you name.

Usage:
    python site_terrain.py info    --file site.hgt
    python site_terrain.py convert --file site.asc --out terrain.json
    python site_terrain.py convert --file site.hgt --spec-out model.json
                                    --obj-out terrain.obj --max-dim 129
                                    --crop 100:400,200:500

Exit codes: 0 done, 2 bad input or bad arguments, 3 output file exists.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

HGT_NODATA = -32768
MAX_DIM = 257  # must match am-blender-model MAX_TERRAIN_DIM
DEFAULT_MAX_DIM = 129


class InputError(ValueError):
    """A named input problem, for example ``site.asc: ncols``."""


class ExistsError_(Exception):
    """An output file already exists; this skill never overwrites."""


def fail(message):
    raise InputError(message)


# ------------------------------------------------------------------- reading
# A grid is {"heights": rows north to south, each row west to east,
# values float or None for nodata, "cell_size": metres or None,
# "source": short text, "warnings": [text]}.

def read_hgt(path):
    with open(path, "rb") as handle:
        data = handle.read()
    if len(data) % 2:
        fail(path + ": odd byte count; an .hgt file holds int16 values.")
    count = len(data) // 2
    side = int(math.isqrt(count))
    if side * side != count or side < 2:
        fail(path + ": " + str(count) + " values is not a square grid. "
             "An SRTM .hgt tile is square (1201 x 1201 or 3601 x 3601).")
    values = struct.unpack(">" + str(count) + "h", data)
    heights = []
    for r in range(side):
        row = values[r * side:(r + 1) * side]
        heights.append([None if v == HGT_NODATA else float(v) for v in row])
    # 1 arc-second tiles (3601) are about 30 m; 3 arc-second (1201)
    # about 90 m. East-west spacing shrinks with latitude, so this is
    # an approximation until the user gives --cell-size.
    approx = {3601: 30.0, 1201: 90.0}.get(side)
    warnings = []
    if approx is not None:
        warnings.append("cell size " + str(approx) + " m is the nominal "
                        "SRTM spacing; east-west spacing is smaller away "
                        "from the equator. Give --cell-size for an exact "
                        "value.")
    return {"heights": heights, "cell_size": approx,
            "source": "SRTM .hgt " + str(side) + " x " + str(side),
            "warnings": warnings}


def read_asc(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    header = {}
    index = 0
    while index < len(lines):
        parts = lines[index].split()
        if len(parts) == 2 and parts[0].lower() in (
                "ncols", "nrows", "xllcorner", "yllcorner",
                "xllcenter", "yllcenter", "cellsize", "nodata_value"):
            header[parts[0].lower()] = parts[1]
            index += 1
        else:
            break
    for key in ("ncols", "nrows", "cellsize"):
        if key not in header:
            fail(path + ": header has no " + key + ". An ESRI ASCII grid "
                 "starts with ncols, nrows, xllcorner, yllcorner, "
                 "cellsize and NODATA_value lines.")
    try:
        ncols = int(header["ncols"])
        nrows = int(header["nrows"])
        cell = float(header["cellsize"])
        nodata = float(header.get("nodata_value", "-9999"))
    except ValueError:
        fail(path + ": a header value is not a number.")
    if ncols < 2 or nrows < 2:
        fail(path + ": ncols and nrows must both be 2 or more.")
    if not math.isfinite(cell) or cell <= 0:
        fail(path + ": cellsize must be a positive number of metres.")
    if cell < 0.01:
        fail(path + ": cellsize " + str(cell) + " looks like degrees, "
             "not metres. Project the grid to a metre CRS first (for "
             "example in QGIS), or give --cell-size in metres.")
    numbers = []
    for line in lines[index:]:
        for token in line.split():
            try:
                numbers.append(float(token))
            except ValueError:
                fail(path + ": '" + token + "' in the grid body is not "
                     "a number.")
    if len(numbers) != ncols * nrows:
        fail(path + ": header says " + str(ncols) + " x " + str(nrows)
             + " = " + str(ncols * nrows) + " values, but the body "
             "holds " + str(len(numbers)) + ".")
    heights = []
    for r in range(nrows):
        row = numbers[r * ncols:(r + 1) * ncols]
        heights.append([None if v == nodata else v for v in row])
    return {"heights": heights, "cell_size": cell,
            "source": "ESRI ASCII grid " + str(ncols) + " x " + str(nrows),
            "warnings": []}


def read_grid(path):
    lower = path.lower()
    if lower.endswith(".hgt"):
        return read_hgt(path)
    if lower.endswith(".asc"):
        return read_asc(path)
    fail(path + ": give a .hgt (SRTM) or .asc (ESRI ASCII grid) file. "
         "For GeoTIFF, export an ASCII grid from QGIS first; see "
         "references/data-sources.md.")


# --------------------------------------------------------------- grid shaping

def crop(grid, spec):
    """Crop to ``r0:r1,c0:c1`` (Python slice bounds, rows from north)."""
    try:
        rows_part, cols_part = spec.split(",")
        r0, r1 = (int(v) for v in rows_part.split(":"))
        c0, c1 = (int(v) for v in cols_part.split(":"))
    except ValueError:
        fail("--crop: give r0:r1,c0:c1, for example 100:400,200:500.")
    heights = grid["heights"]
    if not (0 <= r0 < r1 <= len(heights)
            and 0 <= c0 < c1 <= len(heights[0])):
        fail("--crop " + spec + " is outside the grid ("
             + str(len(heights)) + " rows x " + str(len(heights[0]))
             + " cols).")
    if r1 - r0 < 2 or c1 - c0 < 2:
        fail("--crop " + spec + " keeps fewer than 2 rows or columns.")
    grid = dict(grid)
    grid["heights"] = [row[c0:c1] for row in heights[r0:r1]]
    return grid


def downsample(grid, max_dim):
    """Stride-sample so each side fits max_dim; keep the last row/col.

    Sampling keeps real measured heights (no invented averages). The
    cell size grows by the stride. Returns (grid, stride).
    """
    heights = grid["heights"]
    rows, cols = len(heights), len(heights[0])
    stride = 1
    while (rows - 1) // stride + 1 > max_dim or \
            (cols - 1) // stride + 1 > max_dim:
        stride += 1
    if stride == 1:
        return grid, 1
    row_idx = list(range(0, rows, stride))
    if row_idx[-1] != rows - 1:
        row_idx.append(rows - 1)
    col_idx = list(range(0, cols, stride))
    if col_idx[-1] != cols - 1:
        col_idx.append(cols - 1)
    grid = dict(grid)
    grid["heights"] = [[heights[r][c] for c in col_idx] for r in row_idx]
    if grid["cell_size"] is not None:
        grid["cell_size"] = grid["cell_size"] * stride
    return grid, stride


def fill_nodata(grid):
    """Fill None cells from the nearest valid neighbour. Return count."""
    heights = [list(row) for row in grid["heights"]]
    rows, cols = len(heights), len(heights[0])
    missing = [(r, c) for r in range(rows) for c in range(cols)
               if heights[r][c] is None]
    if not missing:
        return grid, 0
    if len(missing) == rows * cols:
        fail("every grid value is nodata; there is no terrain to build. "
             "Check the file, or crop to a part that holds data.")
    # Breadth-first spread from valid cells; each missing cell takes
    # the value of the first valid cell that reaches it.
    frontier = [(r, c) for r in range(rows) for c in range(cols)
                if heights[r][c] is not None]
    seen = set(frontier)
    while frontier:
        nxt = []
        for r, c in frontier:
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= nr < rows and 0 <= nc < cols \
                        and (nr, nc) not in seen:
                    seen.add((nr, nc))
                    heights[nr][nc] = heights[r][c]
                    nxt.append((nr, nc))
        frontier = nxt
    grid = dict(grid)
    grid["heights"] = heights
    return grid, len(missing)


def stats(grid):
    heights = grid["heights"]
    values = [v for row in heights for v in row if v is not None]
    nodata = sum(1 for row in heights for v in row if v is None)
    out = {"rows": len(heights), "cols": len(heights[0]),
           "cell_size_m": grid["cell_size"], "nodata_cells": nodata,
           "source": grid["source"], "warnings": list(grid["warnings"])}
    if values:
        out["height_min_m"] = min(values)
        out["height_max_m"] = max(values)
        out["height_mean_m"] = round(sum(values) / len(values), 3)
    if grid["cell_size"] is not None:
        out["extent_m"] = [(len(heights[0]) - 1) * grid["cell_size"],
                           (len(heights) - 1) * grid["cell_size"]]
    return out


# -------------------------------------------------------------------- output

def terrain_object(grid, name, origin, z_offset):
    if grid["cell_size"] is None:
        fail("no cell size is known for this grid. Give --cell-size "
             "in metres.")
    return {"name": name, "kind": "terrain", "origin": origin,
            "cell_size": grid["cell_size"], "z_offset": z_offset,
            "heights": [[round(v, 3) for v in row]
                        for row in grid["heights"]],
            "material": "ground"}


def write_new(path, text):
    if os.path.exists(path):
        raise ExistsError_(path + " already exists. This skill never "
                           "overwrites; give a new file name.")
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def obj_text(obj):
    heights = obj["heights"]
    rows, cols = len(heights), len(heights[0])
    ox, oy = obj["origin"]
    cell = obj["cell_size"]
    lines = ["# am-site-terrain terrain mesh, metres, Z up",
             "# origin (south-west) " + str(ox) + " " + str(oy)
             + ", cell " + str(cell) + " m",
             "o " + obj["name"]]
    for r in range(rows):
        y = oy + (rows - 1 - r) * cell
        for c in range(cols):
            lines.append("v %.3f %.3f %.3f" % (
                ox + c * cell, y, obj["z_offset"] + heights[r][c]))
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = r * cols + c + 1
            lines.append("f %d %d %d %d" % (a + cols, a + cols + 1,
                                            a + 1, a))
    return "\n".join(lines) + "\n"


def parse_origin(text):
    try:
        x, y = (float(v) for v in text.split(","))
    except ValueError:
        fail("--origin: give x,y in metres, for example 0,0 or -150,20.")
    if not (math.isfinite(x) and math.isfinite(y)):
        fail("--origin: give finite x,y in metres.")
    return [x, y]


# ----------------------------------------------------------------------- CLI

def cmd_info(args):
    grid = read_grid(args.file)
    print(json.dumps(stats(grid), indent=2))
    return 0


def cmd_convert(args):
    if not (args.out or args.spec_out or args.obj_out):
        fail("give at least one output: --out, --spec-out or --obj-out.")
    if not 2 <= args.max_dim <= MAX_DIM:
        fail("--max-dim: give 2 to " + str(MAX_DIM) + ".")
    grid = read_grid(args.file)
    if args.cell_size is not None:
        if not math.isfinite(args.cell_size) or args.cell_size <= 0:
            fail("--cell-size: give a positive number of metres.")
        grid["cell_size"] = args.cell_size
        grid["warnings"] = [w for w in grid["warnings"]
                            if "nominal" not in w]
    if args.crop:
        grid = crop(grid, args.crop)
    grid, stride = downsample(grid, args.max_dim)
    before = stats(grid)
    if args.nodata == "fail" and before["nodata_cells"]:
        fail(str(before["nodata_cells"]) + " nodata cells in the kept "
             "grid. Crop them out, or use --nodata fill to fill each "
             "from its nearest valid neighbour.")
    grid, filled = fill_nodata(grid)
    obj = terrain_object(grid, args.name, parse_origin(args.origin),
                         args.z_offset)
    outputs = []
    if args.out:
        write_new(args.out, json.dumps(obj, indent=2) + "\n")
        outputs.append(args.out)
    if args.spec_out:
        spec = {"name": args.name + " terrain",
                "materials": {"ground": {"base_color": [0.45, 0.55, 0.4],
                                         "roughness": 1.0}},
                "objects": [obj]}
        write_new(args.spec_out, json.dumps(spec, indent=2) + "\n")
        outputs.append(args.spec_out)
    if args.obj_out:
        write_new(args.obj_out, obj_text(obj))
        outputs.append(args.obj_out)
    report = stats(grid)
    report["stride"] = stride
    report["nodata_filled"] = filled
    report["outputs"] = outputs
    if args.report:
        write_new(args.report, json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Elevation grid (.hgt/.asc) to am-blender-model "
                    "terrain spec.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_info = sub.add_parser("info", help="print grid statistics as JSON")
    p_info.add_argument("--file", required=True)
    p_info.set_defaults(func=cmd_info)
    p_conv = sub.add_parser("convert", help="write terrain outputs")
    p_conv.add_argument("--file", required=True)
    p_conv.add_argument("--out", help="terrain object JSON for a spec")
    p_conv.add_argument("--spec-out", help="full am-blender-model spec")
    p_conv.add_argument("--obj-out", help="terrain mesh as OBJ")
    p_conv.add_argument("--report", help="write the report JSON here")
    p_conv.add_argument("--crop", help="r0:r1,c0:c1, rows from north")
    p_conv.add_argument("--max-dim", type=int, default=DEFAULT_MAX_DIM,
                        help="max grid points per side (default 129)")
    p_conv.add_argument("--cell-size", type=float,
                        help="grid spacing in metres (overrides the file)")
    p_conv.add_argument("--origin", default="0,0",
                        help="south-west corner x,y in metres")
    p_conv.add_argument("--z-offset", type=float, default=0.0,
                        help="added to every height, in metres")
    p_conv.add_argument("--name", default="Terrain")
    p_conv.add_argument("--nodata", choices=("fill", "fail"),
                        default="fill")
    p_conv.set_defaults(func=cmd_convert)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ExistsError_ as err:
        print("error: " + str(err), file=sys.stderr)
        return 3
    except InputError as err:
        print("error: " + str(err), file=sys.stderr)
        return 2
    except OSError as err:
        print("error: " + str(err), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
