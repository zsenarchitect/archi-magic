# -*- coding: utf-8 -*-
r"""am-rhino-model-health: list Rhino autosave and backup files, newest first (read-only).

Use it after a Rhino crash, to find a file that holds your last work. It needs no Rhino.
It only lists files. It never opens, copies, moves or deletes anything.

It lists:
  - backup files:  *.3dmbak, *.bak
  - lock files:    *.rhl  (stale ones stay after a crash; a lock file is not a model)
  - autosave and recovery models: *.3dm whose name has "auto" or "recover" in it

Each line shows the modified time, the size, and the full path. The newest file is first.

Usage (Python 3, standard library only):
  python rhino_recovery_files.py <folder> [<folder> ...]
  python rhino_recovery_files.py --defaults
  python rhino_recovery_files.py --defaults D:\work\models --days 7 --limit 30
  python rhino_recovery_files.py --defaults --json

Options:
  --defaults   also search the standard Windows autosave places (see default_folders)
  --depth N    how many folder levels to go down (default 2; 0 = the folder only)
  --days N     show only files changed in the last N days (default: no limit)
  --limit N    show at most N files (default 50)
  --json       print JSON instead of a table

Exit code: 0 when it listed at least one file, 1 when it found none, 2 for a usage error.

ASSUMED default places (Rhino 8 on Windows; check Options > Files > Autosave in Rhino for
the real folder, because the user can change it):
  %TEMP%                              (the Rhino autosave file and crash-recovery file usually go here)
  %LOCALAPPDATA%\Temp               (the same place when TEMP is not set)
  %LOCALAPPDATA%\McNeel\Rhinoceros   (per-user Rhino data; seen: 8.0\AutoSave\RhinoAutosave.3dm)
  %APPDATA%\McNeel\Rhinoceros        (roaming Rhino data, all versions)
A file in this list is a candidate, not a promise. Open it in Rhino, check it, and use
"Save As" with a new name. Never overwrite the original file.
"""
from __future__ import print_function

import argparse
import json
import os
import sys
import time

BACKUP_EXTENSIONS = (".3dmbak", ".bak")
LOCK_EXTENSIONS = (".rhl",)
MODEL_HINTS = ("auto", "recover")


def default_folders(environ=None):
    """Return the standard Windows places for Rhino autosave and backup files (existing or not)."""
    env = os.environ if environ is None else environ
    folders = []
    for key in ("TEMP", "TMP"):
        value = env.get(key)
        if value:
            folders.append(value)
    local = env.get("LOCALAPPDATA")
    if local:
        folders.append(os.path.join(local, "Temp"))
        folders.append(os.path.join(local, "McNeel", "Rhinoceros"))
    roaming = env.get("APPDATA")
    if roaming:
        folders.append(os.path.join(roaming, "McNeel", "Rhinoceros"))
    unique = []
    seen = set()
    for folder in folders:
        key = os.path.normcase(os.path.normpath(folder))
        if key not in seen:
            seen.add(key)
            unique.append(folder)
    return unique


def classify(filename):
    """Return 'backup', 'lock', 'autosave' or None for a file name."""
    lower = filename.lower()
    if lower.endswith(BACKUP_EXTENSIONS):
        return "backup"
    if lower.endswith(LOCK_EXTENSIONS):
        return "lock"
    if lower.endswith(".3dm"):
        stem = lower[:-4]
        for hint in MODEL_HINTS:
            if hint in stem:
                return "autosave"
    return None


def scan_folder(folder, depth=2):
    """Yield dicts for the matching files under folder, down to depth levels. Skips what it cannot read."""
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        return
    base_level = folder.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(folder, onerror=lambda e: None):
        level = root.rstrip(os.sep).count(os.sep) - base_level
        if level >= depth:
            dirs[:] = []
        for name in files:
            kind = classify(name)
            if kind is None:
                continue
            path = os.path.join(root, name)
            try:
                info = os.stat(path)
            except OSError:
                continue
            yield {"path": path, "kind": kind, "size": info.st_size, "modified": info.st_mtime}


def collect(folders, depth=2, now=None, days=None):
    """Scan all folders. Return a list of unique entries, newest first. Optional age limit in days."""
    entries = {}
    for folder in folders:
        for entry in scan_folder(folder, depth):
            entries[os.path.normcase(entry["path"])] = entry
    result = list(entries.values())
    if days is not None:
        current = time.time() if now is None else now
        cutoff = current - days * 86400.0
        result = [e for e in result if e["modified"] >= cutoff]
    result.sort(key=lambda e: (-e["modified"], e["path"].lower()))
    return result


def format_size(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            if unit == "B":
                return "%d B" % int(value)
            return "%.1f %s" % (value, unit)
        value /= 1024.0
    return "%d B" % size


def format_time(stamp):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp))


def render_table(entries):
    lines = ["modified             size       kind      path"]
    for e in entries:
        lines.append("%s  %-9s  %-8s  %s" % (format_time(e["modified"]), format_size(e["size"]), e["kind"], e["path"]))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="List Rhino autosave and backup files, newest first (read-only).")
    parser.add_argument("folders", nargs="*", help="folders to search")
    parser.add_argument("--defaults", action="store_true", help="also search the standard Windows autosave places")
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--days", type=float, default=None)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.folders and not args.defaults:
        parser.print_usage(sys.stderr)
        print("Give at least one folder, or use --defaults.", file=sys.stderr)
        return 2
    folders = list(args.folders)
    if args.defaults:
        folders.extend(default_folders())
    entries = collect(folders, depth=max(args.depth, 0), days=args.days)
    total = len(entries)
    shown = entries[: max(args.limit, 0)]
    if args.json:
        print(json.dumps({"total": total, "shown": len(shown), "files": [dict(e, modified_text=format_time(e["modified"])) for e in shown]}, indent=2))
    elif shown:
        print(render_table(shown))
        if total > len(shown):
            print("(%d more files not shown; use --limit)" % (total - len(shown)))
        print("This list changed nothing. Open a candidate in Rhino, check it, then use Save As with a new name.")
    else:
        print("No Rhino autosave or backup files found in: " + "; ".join(folders))
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())
