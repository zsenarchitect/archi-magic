"""Install an edited file next to its target in a synced folder, with checks.

Steps: check the target (lock file, read-only, recent write, changed since the last
install), copy the new file next to the target under a temp name, verify the copy
(opens, size, hash), keep a dated backup, then replace the target and verify again.
It refuses and changes nothing when a check fails. Stdlib only. Python 3 only.

Exit codes: 0 installed (or dry run passed), 1 refused by a check, 2 bad input or error.
"""

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import time
from datetime import datetime
from zipfile import BadZipFile, ZipFile

OFFICE_KINDS = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def lock_files(target):
    """Return the lock files that exist next to the target (Office and LibreOffice)."""
    folder, name = os.path.split(os.path.abspath(target))
    names = ["~$" + name, "~$" + name[2:], ".~lock." + name + "#"]
    found = []
    for candidate in names:
        path = os.path.join(folder, candidate)
        if os.path.exists(path) and path not in found:
            found.append(path)
    return found


def verify_opens(path):
    """Return an error text, or None when the file looks complete."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if os.path.getsize(path) == 0:
            return "file is empty"
        if ext in OFFICE_KINDS:
            with ZipFile(path) as archive:
                bad = archive.testzip()
                if bad:
                    return "damaged part in the zip: " + bad
                if OFFICE_KINDS[ext] not in archive.namelist():
                    return "missing part " + OFFICE_KINDS[ext]
        elif ext == ".pdf":
            with open(path, "rb") as handle:
                if not handle.read(5).startswith(b"%PDF"):
                    return "not a PDF file"
    except (BadZipFile, OSError) as error:
        return "cannot open: %s" % error
    return None


def check_target(target, last_installed=None, quiet_seconds=60, wait_seconds=5, now=None):
    """Return a list of reasons to refuse. An empty list means the target is free."""
    problems = []
    if not os.path.exists(target):
        return problems
    for lock in lock_files(target):
        problems.append("lock file exists, somebody has the file open: " + os.path.basename(lock))
    if not os.access(target, os.W_OK) or not os.stat(target).st_mode & stat.S_IWUSR:
        problems.append("target is read-only")
    info = os.stat(target)
    clock = time.time() if now is None else now
    if quiet_seconds and clock - info.st_mtime < quiet_seconds:
        problems.append("target was written %d s ago; the sync client may be writing" % (clock - info.st_mtime))
    if wait_seconds:
        time.sleep(wait_seconds)
        again = os.stat(target)
        if (again.st_size, again.st_mtime) != (info.st_size, info.st_mtime):
            problems.append("target size or time changed during the %d s wait" % wait_seconds)
    if last_installed:
        if not os.path.exists(last_installed):
            problems.append("last-installed copy not found: " + last_installed)
        elif sha256(last_installed) != sha256(target):
            problems.append("target differs from the copy you installed last; somebody else edited it. Merge first")
    return problems


def backup_name(target, stamp=None):
    day = (stamp or datetime.now()).strftime("%Y%m%d")
    path = "%s.backup-%s" % (target, day)
    count = 1
    while os.path.exists(path):
        count += 1
        path = "%s.backup-%s-%d" % (target, day, count)
    return path


def install(source, target, last_installed=None, quiet_seconds=60, wait_seconds=5,
            dry_run=False, now=None):
    """Install source over target. Return a result dict with "ok", "problems" and details."""
    result = {"ok": False, "problems": [], "target": target, "backup": None}
    if not os.path.isfile(source):
        result["problems"].append("source not found: " + source)
        return result
    if os.path.splitext(source)[1].lower() != os.path.splitext(target)[1].lower():
        result["problems"].append("source and target have different file types")
        return result
    folder = os.path.dirname(os.path.abspath(target))
    if not os.path.isdir(folder):
        result["problems"].append("target folder not found: " + folder)
        return result
    error = verify_opens(source)
    if error:
        result["problems"].append("source does not open: " + error)
        return result
    problems = check_target(target, last_installed, quiet_seconds, wait_seconds, now)
    if problems:
        result["problems"] = problems
        return result
    source_hash = sha256(source)
    result["sha256"] = source_hash
    result["size"] = os.path.getsize(source)
    if dry_run:
        result["ok"] = True
        result["dry_run"] = True
        return result
    temp = os.path.join(folder, ".%s.tmp-%d" % (os.path.basename(target), os.getpid()))
    try:
        shutil.copyfile(source, temp)
        error = verify_opens(temp)
        if error or os.path.getsize(temp) != result["size"] or sha256(temp) != source_hash:
            result["problems"].append("temp copy failed verification: " + (error or "size or hash differs"))
            return result
        if os.path.exists(target):
            before = os.stat(target)
            # A second look right before the replace: no new lock, no change since the checks.
            recheck = [p for p in check_target(target, last_installed, 0, 0, now)
                       if "differs" in p or "lock" in p]
            if recheck:
                result["problems"] = recheck
                return result
            backup = backup_name(target)
            shutil.copy2(target, backup)
            result["backup"] = backup
            if os.stat(target).st_mtime != before.st_mtime:
                result["problems"].append("target changed while the backup was made; nothing installed")
                return result
        try:
            os.replace(temp, target)
        except OSError as error:
            result["problems"].append("cannot replace the target (locked?): %s" % error)
            return result
        if sha256(target) != source_hash:
            result["problems"].append("installed file differs from the source; restore from the backup")
            return result
        result["ok"] = True
        return result
    finally:
        if os.path.exists(temp):
            os.remove(temp)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("source", help="the edited local copy")
    parser.add_argument("target", help="the file in the synced folder")
    parser.add_argument("--last-installed", help="copy of the file that you installed last time")
    parser.add_argument("--quiet-seconds", type=int, default=60,
                        help="refuse when the target was written less than this many seconds ago (default 60)")
    parser.add_argument("--wait-seconds", type=int, default=5,
                        help="watch the target for this long for changes (default 5)")
    parser.add_argument("--dry-run", action="store_true", help="run the checks and change nothing")
    args = parser.parse_args(argv)
    try:
        result = install(args.source, args.target, args.last_installed, args.quiet_seconds,
                         args.wait_seconds, args.dry_run)
    except OSError as error:
        print(json.dumps({"ok": False, "problems": [str(error)]}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
