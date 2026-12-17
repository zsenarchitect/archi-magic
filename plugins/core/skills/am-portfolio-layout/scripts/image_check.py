#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check images before they enter a portfolio storyboard.

Python 3. Needs Pillow (the "PIL" module) to read images. Runs on the user's
computer, never in Revit. It never changes an image.

Usage:
  image_check.py PATH [PATH ...] --page-size 297x210[mm|in]
                 [--placed-size WxH[mm|in]] [--dpi 150]
                 [--min-band 0.10] [--grey-min 70] [--grey-max 200]
                 [--recursive] [--json]

PATH is an image file or a folder of images.

What it checks, for each image:
  1. UNREADABLE  - the file cannot be opened, or it is cut short (truncated).
  2. GREY BAND   - a block of rows or columns that is one flat mid-grey. This is the
                   look of a half-broken image (the missing part is filled with grey).
                   White and black bands are normal and are not flagged.
  3. LOW DPI     - the image has fewer pixels than the target DPI needs at the placed
                   size. The placed size is the box the image must cover. The default
                   is the whole page. The check uses the "cover" rule: the image is
                   scaled until it fills the box, so the weaker side sets the DPI.

Exit codes: 0 = every image is OK, 1 = at least one finding,
            2 = bad input or Pillow is missing.
"""
import argparse
import json
import os
import re
import sys

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp")
MM_PER_INCH = 25.4
SCAN_SIZE = 256  # the grey check looks at a copy with at most this many pixels on the long side
FLAT_TOLERANCE = 6  # max spread of one channel in a flat row (0-255)
NEUTRAL_TOLERANCE = 8  # max difference between the R, G and B levels of a grey row


class InputError(Exception):
    """The input cannot be used (exit code 2)."""


def parse_size(text, label):
    """'297x210', '297x210mm' or '11x8.5in' -> (width_mm, height_mm)."""
    m = re.match(r"^\s*([0-9]*\.?[0-9]+)\s*[xX]\s*([0-9]*\.?[0-9]+)\s*(mm|in)?\s*$", text or "")
    if not m:
        raise InputError("%s must look like 297x210 or 11x8.5in, got %r" % (label, text))
    w, h = float(m.group(1)), float(m.group(2))
    if w <= 0 or h <= 0:
        raise InputError("%s must be larger than zero, got %r" % (label, text))
    if m.group(3) == "in":
        w, h = w * MM_PER_INCH, h * MM_PER_INCH
    return w, h


def effective_dpi(px_w, px_h, box_w_mm, box_h_mm):
    """DPI of an image that is scaled to cover the box (the weaker side sets it)."""
    return min(px_w / (box_w_mm / MM_PER_INCH), px_h / (box_h_mm / MM_PER_INCH))


def find_files(paths, recursive=False):
    """Expand files and folders into a sorted list of image file paths."""
    found = []
    for p in paths:
        if os.path.isdir(p):
            if recursive:
                for root, _dirs, names in os.walk(p):
                    found.extend(os.path.join(root, n) for n in names)
            else:
                found.extend(os.path.join(p, n) for n in os.listdir(p))
        elif os.path.isfile(p):
            found.append(p)
        else:
            raise InputError("not a file or folder: %s" % p)
    images = [f for f in found if f.lower().endswith(IMAGE_EXTENSIONS)]
    return sorted(set(images))


def _row_summary(pixels, width, row, tolerance):
    """(is_flat, mean_level) for one row of an RGB pixel list."""
    chunk = pixels[row * width:(row + 1) * width]
    sums = [0, 0, 0]
    low = [255, 255, 255]
    high = [0, 0, 0]
    for px in chunk:
        for c in range(3):
            v = px[c]
            sums[c] += v
            if v < low[c]:
                low[c] = v
            if v > high[c]:
                high[c] = v
    n = float(len(chunk))
    means = [s / n for s in sums]
    flat = all(high[c] - low[c] <= tolerance for c in range(3))
    neutral = max(means) - min(means) <= NEUTRAL_TOLERANCE
    level = sum(means) / 3.0
    return (flat and neutral), level


def longest_flat_run(pixels, width, height, grey_min, grey_max):
    """Longest run of consecutive flat mid-grey rows -> (length, level)."""
    best_len, best_level = 0, None
    run_len, run_level = 0, None
    for row in range(height):
        flat, level = _row_summary(pixels, width, row, FLAT_TOLERANCE)
        in_range = grey_min <= level <= grey_max
        if flat and in_range and (run_len == 0 or abs(level - run_level) <= FLAT_TOLERANCE):
            if run_len == 0:
                run_level = level
            run_len += 1
        elif flat and in_range:
            run_len, run_level = 1, level
        else:
            run_len, run_level = 0, None
        if run_len > best_len:
            best_len, best_level = run_len, run_level
    return best_len, best_level


def _pixels(img):
    """All pixels of an image as a flat list (works on old and new Pillow)."""
    getter = getattr(img, "get_flattened_data", None) or img.getdata
    return list(getter())


def grey_band(img, grey_min=70, grey_max=200):
    """Find the biggest flat mid-grey band over rows or columns of an RGB image.

    Returns (fraction, direction, level) or (0.0, None, None). The fraction is
    the share of the image height (rows) or width (columns) that the band fills.
    """
    from PIL import Image

    small = img.convert("RGB")
    small.thumbnail((SCAN_SIZE, SCAN_SIZE), Image.BOX)
    width, height = small.size
    pixels = _pixels(small)
    rows_len, rows_level = longest_flat_run(pixels, width, height, grey_min, grey_max)
    flipped = small.transpose(getattr(Image, "Transpose", Image).TRANSPOSE)
    cols_len, cols_level = longest_flat_run(_pixels(flipped), height, width, grey_min, grey_max)
    rows_frac = rows_len / float(height)
    cols_frac = cols_len / float(width)
    if rows_frac >= cols_frac:
        return (rows_frac, "rows", rows_level) if rows_len else (0.0, None, None)
    return cols_frac, "columns", cols_level


def check_image(path, page_mm, placed_mm, target_dpi, min_band, grey_min, grey_max):
    """Check one file. Returns a dict with the findings (empty list = OK)."""
    from PIL import Image

    result = {"file": path, "px": None, "dpi": None, "findings": []}
    try:
        with Image.open(path) as img:
            result["px"] = [img.width, img.height]
            img.load()  # raises OSError when the file is cut short
            dpi = effective_dpi(img.width, img.height, placed_mm[0], placed_mm[1])
            result["dpi"] = round(dpi, 1)
            if dpi < target_dpi:
                result["findings"].append(
                    "LOW DPI: %.0f dpi at the placed size, target is %g" % (dpi, target_dpi))
            fraction, direction, level = grey_band(img, grey_min, grey_max)
            if fraction >= min_band:
                result["findings"].append(
                    "GREY BAND: %d%% of the %s are one flat grey (level %d of 255)"
                    % (round(fraction * 100), direction, round(level)))
    except Exception as exc:  # any reader error means the file is not safe to use
        message = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
        result["findings"].insert(0, "UNREADABLE: %s" % message)
    return result


def format_table(results):
    lines = ["| file | pixels | dpi | result |", "|---|---|---|---|"]
    for r in results:
        px = "%dx%d" % tuple(r["px"]) if r["px"] else "-"
        dpi = "%g" % r["dpi"] if r["dpi"] is not None else "-"
        status = "OK" if not r["findings"] else "; ".join(r["findings"])
        lines.append("| %s | %s | %s | %s |" % (os.path.basename(r["file"]), px, dpi, status))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check images before they enter a storyboard.")
    ap.add_argument("paths", nargs="+", help="image files or folders")
    ap.add_argument("--page-size", required=True, help="page size, for example 297x210 (mm) or 11x8.5in")
    ap.add_argument("--placed-size", help="box the image must cover; default is the whole page")
    ap.add_argument("--dpi", type=float, default=150.0, help="target DPI (default 150)")
    ap.add_argument("--min-band", type=float, default=0.10,
                    help="smallest grey band to report, as a share of the image (default 0.10)")
    ap.add_argument("--grey-min", type=int, default=70)
    ap.add_argument("--grey-max", type=int, default=200)
    ap.add_argument("--recursive", action="store_true", help="also read sub-folders")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    try:
        try:
            import PIL  # noqa: F401
        except ImportError:
            raise InputError("Pillow is not installed. Run: python -m pip install --user Pillow")
        page = parse_size(args.page_size, "--page-size")
        placed = parse_size(args.placed_size, "--placed-size") if args.placed_size else page
        if args.dpi <= 0:
            raise InputError("--dpi must be larger than zero")
        files = find_files(args.paths, args.recursive)
        if not files:
            raise InputError("no image files found")
    except InputError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    results = [check_image(f, page, placed, args.dpi, args.min_band, args.grey_min, args.grey_max)
               for f in files]
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(format_table(results))
        bad = sum(1 for r in results if r["findings"])
        print("\n%d image(s) checked, %d with findings." % (len(results), bad))
    return 1 if any(r["findings"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
