#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check that an extended image keeps the original pixels unchanged.

Python 3. Needs Pillow (the "PIL" module). Runs on the user's computer, never in
Revit. It never changes an image.

Usage:
  extend_check.py ORIGINAL EXTENDED --offset X,Y [--save-diff PATH] [--json]

ORIGINAL is the source image. EXTENDED is the wider image (for example from an outside
image generator, with the original pasted back on top). --offset is the position of the
top-left pixel of the original inside the extended image, in pixels.

It cuts the box of the original out of the extended image and compares it with the
original, pixel by pixel. It reports the largest difference of any colour channel (0 to
255). The result must be 0 inside the original area. It also reports the size of each
generated border (left, top, right, bottom) so you can mark it as generated.

Exit codes: 0 = no difference inside the original area, 1 = a difference was found,
            2 = bad input or Pillow is missing.
"""
import argparse
import json
import sys


class InputError(Exception):
    pass


def parse_offset(text):
    parts = text.replace(" ", "").split(",")
    if len(parts) != 2:
        raise InputError("--offset must look like X,Y (for example 120,0)")
    try:
        x, y = int(parts[0]), int(parts[1])
    except ValueError:
        raise InputError("--offset must be two whole numbers (pixels)")
    return x, y


def compare(original, extended, offset):
    """Compare the original with its box inside the extended image.

    Both arguments are PIL images. Returns a dict with the largest channel difference
    (`max_diff`), the number of different pixels (`diff_pixels`) and the border sizes.
    Raises InputError when the original does not fit at the offset.
    """
    from PIL import ImageChops

    x, y = offset
    ow, oh = original.size
    ew, eh = extended.size
    if x < 0 or y < 0 or x + ow > ew or y + oh > eh:
        raise InputError("the original (%dx%d) does not fit in the extended image (%dx%d) at offset %d,%d"
                         % (ow, oh, ew, eh, x, y))
    inner = extended.convert("RGB").crop((x, y, x + ow, y + oh))
    diff = ImageChops.difference(original.convert("RGB"), inner)
    extrema = diff.getextrema()  # one (min, max) pair per channel
    max_diff = max(hi for _lo, hi in extrema)
    changed = 0
    if max_diff:
        mask = diff.convert("L").point(lambda v: 255 if v else 0)
        changed = mask.histogram()[255]
    return {
        "max_diff": max_diff,
        "diff_pixels": changed,
        "original_px": [ow, oh],
        "extended_px": [ew, eh],
        "offset": [x, y],
        "borders": {"left": x, "top": y, "right": ew - x - ow, "bottom": eh - y - oh},
        "diff_image": diff,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check that an extended image keeps the original pixels.")
    ap.add_argument("original")
    ap.add_argument("extended")
    ap.add_argument("--offset", required=True, help="X,Y of the original inside the extended image (pixels)")
    ap.add_argument("--save-diff", help="write the difference image to this PNG path")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    try:
        try:
            from PIL import Image
        except ImportError:
            raise InputError("Pillow is not installed. Run: python -m pip install --user Pillow")
        offset = parse_offset(args.offset)
        try:
            with Image.open(args.original) as a, Image.open(args.extended) as b:
                a.load()
                b.load()
                result = compare(a, b, offset)
        except OSError as exc:
            raise InputError("cannot read an image: %s" % exc)
    except InputError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    diff = result.pop("diff_image")
    if args.save_diff:
        diff.save(args.save_diff)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        b = result["borders"]
        print("original %dx%d at offset %d,%d in %dx%d" % (
            result["original_px"][0], result["original_px"][1], offset[0], offset[1],
            result["extended_px"][0], result["extended_px"][1]))
        print("generated borders (px): left %d, top %d, right %d, bottom %d" % (
            b["left"], b["top"], b["right"], b["bottom"]))
        print("max difference inside the original area: %d (%d pixels differ)" % (
            result["max_diff"], result["diff_pixels"]))
        print("PASS" if result["max_diff"] == 0 else "FAIL: the original pixels changed")
    return 0 if result["max_diff"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
