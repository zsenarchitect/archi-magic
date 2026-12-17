#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract the text of a PDF that the fetch tool saved. Fallback chain.

Python 3. Runs on the user's computer, never in Revit.

Order: 1. pdftotext -layout (poppler), if it is on PATH.
       2. pypdf, if it is installed.
The first method that gives text wins. The script prints which method it used.

Usage:  py -3 pdf_text.py <file.pdf> [-o <out.txt>] [--pages 1-5]
Exit codes: 0 = text written, 1 = no method gave text (scanned PDF or no tool),
            2 = bad input (file missing).
"""
import argparse
import os
import shutil
import subprocess
import sys


def parse_pages(text):
    """Return (first, last) from '3' or '2-7', 1-based. None gives (None, None)."""
    if not text:
        return None, None
    parts = text.split("-")
    try:
        first = int(parts[0])
        last = int(parts[1]) if len(parts) > 1 and parts[1] else first
    except ValueError:
        raise ValueError("--pages must look like 3 or 2-7 (got %r)" % text)
    if len(parts) > 2 or first < 1 or last < first:
        raise ValueError("--pages must look like 3 or 2-7 (got %r)" % text)
    return first, last


def _with_pdftotext(path, first, last):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    cmd = [exe, "-layout"]
    if first:
        cmd += ["-f", str(first), "-l", str(last)]
    cmd += [path, "-"]
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout.decode("utf-8", "replace")


def _with_pypdf(path, first, last):
    try:
        import pypdf
    except ImportError:
        return None
    try:
        reader = pypdf.PdfReader(path)
        pages = reader.pages
        lo = (first or 1) - 1
        hi = last if last else len(pages)
        return "\n\f".join((pages[i].extract_text() or "") for i in range(lo, min(hi, len(pages))))
    except Exception:
        return None


METHODS = (("pdftotext", _with_pdftotext), ("pypdf", _with_pypdf))


def extract(path, first=None, last=None, methods=METHODS):
    """Return (method_name, text). The first method with non-blank text wins.

    Return (None, "") when no method gives text.
    """
    for name, func in methods:
        text = func(path, first, last)
        if text and text.strip():
            return name, text
    return None, ""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract PDF text with a fallback chain.")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", default=None, help="text file to write (default: print)")
    ap.add_argument("--pages", default=None, help="3 or 2-7 (1-based)")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.pdf):
        print("ERROR: file not found: %s" % args.pdf, file=sys.stderr)
        return 2
    try:
        first, last = parse_pages(args.pages)
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    name, text = extract(args.pdf, first, last)
    if name is None:
        print("No text found. The PDF may be a scan, or pdftotext and pypdf are both missing.",
              file=sys.stderr)
        return 1
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print("Method: %s. Wrote %s" % (name, args.out))
    else:
        sys.stdout.buffer.write(text.encode("utf-8", "replace"))
        print("\nMethod: %s" % name, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
