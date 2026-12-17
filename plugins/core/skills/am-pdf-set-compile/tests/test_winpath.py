"""Git Bash /c/... paths on Windows Python. The tests set the OS flag, so they pass on Linux CI."""
import argparse
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

from winpath import fix_args, windows_path  # noqa: E402

MISSING = lambda p: False  # noqa: E731


@pytest.mark.parametrize("given, want", [
    ("/c/Users/x", "C:\\Users\\x"),
    ("/C/Users/x", "C:\\Users\\x"),
    ("/d/Work/a b/file.pdf", "D:\\Work\\a b\\file.pdf"),
    ("/c/Users/x/", "C:\\Users\\x\\"),
    ("/c", "C:\\"),
    ("/c/", "C:\\"),
])
def test_windows_conversion(given, want):
    assert windows_path(given, windows=True, exists=MISSING) == want


@pytest.mark.parametrize("given", [
    "/usr/local/bin", "/tmp/x", "/home/u/a.pdf", "//server/share/a.pdf", "//c/x",
    "C:/Users/x", "C:\\Users\\x", "relative/path", "c/Users", "", "/",
])
def test_other_paths_unchanged_on_windows(given):
    assert windows_path(given, windows=True, exists=MISSING) == given


def test_existing_path_unchanged_on_windows():
    assert windows_path("/c/Users/x", windows=True, exists=lambda p: True) == "/c/Users/x"


@pytest.mark.parametrize("given", ["/c/Users/x", "/c", "/d/a/b"])
def test_linux_no_change(given):
    assert windows_path(given, windows=False, exists=MISSING) == given


def test_default_follows_os_name(monkeypatch):
    monkeypatch.setattr(os, "name", "posix")
    assert windows_path("/c/Users/x") == "/c/Users/x"
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(os.path, "exists", MISSING)
    assert windows_path("/c/Users/x") == "C:\\Users\\x"


def test_non_string_is_returned_as_is():
    assert windows_path(None, windows=True) is None


def test_fix_args_handles_str_list_tuple_and_none():
    ns = argparse.Namespace(a="/c/x", b=["/d/y", "/usr/z"], c=("/c/p", "/c/q"), d=None, e=3)
    fix_args(ns, ("a", "b", "c", "d", "e", "missing"), windows=True, exists=MISSING)
    assert ns.a == "C:\\x"
    assert ns.b == ["D:\\y", "/usr/z"]
    assert ns.c == ("C:\\p", "C:\\q")
    assert ns.d is None and ns.e == 3
