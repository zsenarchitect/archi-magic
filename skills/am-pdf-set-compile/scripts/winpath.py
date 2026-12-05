"""Git Bash path fix for Windows Python. Every entry script of this skill uses it.

Git Bash writes the C: drive as /c/... . Windows Python cannot open that form.
`windows_path` turns it into a Windows path (drive letter, colon, backslashes). It changes a path only when all three are true:
the OS is Windows, the path has the form /<letter> or /<letter>/..., and no file or
folder with that name exists. A real POSIX path on Linux or macOS stays as it is.
"""
import os
import re

_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(?:/(.*))?$")


def windows_path(path, windows=None, exists=None):
    """Return a Windows path for a Git Bash path, else the same path.
    windows and exists are for tests (default: os.name == "nt" and os.path.exists)."""
    if not isinstance(path, str):
        return path
    if windows is None:
        windows = os.name == "nt"
    if not windows:
        return path
    m = _MSYS_DRIVE.match(path)
    if not m:  # UNC paths (//server/share) and other forms do not match
        return path
    if (exists or os.path.exists)(path):
        return path
    rest = (m.group(2) or "").replace("/", "\\")
    return m.group(1).upper() + ":\\" + rest


def fix_args(ns, names, windows=None, exists=None):
    """Apply windows_path to the argparse attributes in names (a str, a list of str, or None)."""
    for n in names:
        v = getattr(ns, n, None)
        if isinstance(v, list):
            setattr(ns, n, [windows_path(x, windows, exists) for x in v])
        elif isinstance(v, tuple):
            setattr(ns, n, tuple(windows_path(x, windows, exists) for x in v))
        elif v is not None:
            setattr(ns, n, windows_path(v, windows, exists))
    return ns
