"""Tests for safe_install.py on synthetic files in tmp_path."""

import os
from pathlib import Path
import sys
import time
from zipfile import ZipFile

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import safe_install as si  # noqa: E402


def make_docx(path, text):
    with ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "<document>%s</document>" % text)
    return str(path)


def old_file(path, text, age=3600):
    make_docx(path, text)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return str(path)


def run(source, target, **kw):
    kw.setdefault("wait_seconds", 0)
    return si.install(source, target, **kw)


def test_installs_with_backup_and_hash(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    source = make_docx(tmp_path / "new.docx", "new")
    r = run(source, target)
    assert r["ok"] is True
    assert si.sha256(target) == si.sha256(source)
    assert Path(r["backup"]).name.startswith("BEP.docx.backup-")
    with ZipFile(r["backup"]) as z:
        assert b"old" in z.read("word/document.xml")
    assert not [p for p in tmp_path.iterdir() if ".tmp-" in p.name]


def test_new_target_needs_no_backup(tmp_path):
    source = make_docx(tmp_path / "new.docx", "new")
    r = run(source, str(tmp_path / "BEP.docx"))
    assert r["ok"] is True and r["backup"] is None


def test_refuses_when_lock_file_exists(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    (tmp_path / "~$BEP.docx").write_bytes(b"lock")
    source = make_docx(tmp_path / "new.docx", "new")
    r = run(source, target)
    assert r["ok"] is False and "lock file" in r["problems"][0]
    assert si.sha256(target) != si.sha256(source)


def test_refuses_office_short_lock_name(tmp_path):
    target = old_file(tmp_path / "LongerName.docx", "old")
    (tmp_path / "~$ngerName.docx").write_bytes(b"lock")
    r = run(make_docx(tmp_path / "new.docx", "new"), target)
    assert r["ok"] is False


def test_refuses_recent_write(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old", age=2)
    r = run(make_docx(tmp_path / "new.docx", "new"), target)
    assert r["ok"] is False and "may be writing" in r["problems"][0]


def test_refuses_read_only_target(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    os.chmod(target, 0o444)
    try:
        if os.access(target, os.W_OK):
            return  # running as a user who ignores the flag
        r = run(make_docx(tmp_path / "new.docx", "new"), target)
        assert r["ok"] is False and "read-only" in r["problems"][0]
    finally:
        os.chmod(target, 0o644)


def test_refuses_when_target_changed_since_last_install(tmp_path):
    last = old_file(tmp_path / "last.docx", "mine")
    target = old_file(tmp_path / "BEP.docx", "edited by someone else")
    r = run(make_docx(tmp_path / "new.docx", "new"), target, last_installed=last)
    assert r["ok"] is False and "somebody else" in r["problems"][0]


def test_passes_when_target_equals_last_install(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "same")
    last = tmp_path / "last.docx"
    last.write_bytes(Path(target).read_bytes())
    r = run(make_docx(tmp_path / "new.docx", "new"), target, last_installed=str(last))
    assert r["ok"] is True


def test_refuses_damaged_source(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    r = run(str(bad), target)
    assert r["ok"] is False and "does not open" in r["problems"][0]
    assert Path(target).stat().st_size > 0 and not list(tmp_path.glob("*.backup-*"))


def test_refuses_different_file_type(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    other = tmp_path / "new.txt"
    other.write_text("x")
    assert run(str(other), target)["ok"] is False


def test_dry_run_changes_nothing(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    before = si.sha256(target)
    r = run(make_docx(tmp_path / "new.docx", "new"), target, dry_run=True)
    assert r["ok"] is True and si.sha256(target) == before
    assert not list(tmp_path.glob("*.backup-*"))


def test_second_backup_gets_new_name(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "v1")
    r1 = run(make_docx(tmp_path / "n1.docx", "v2"), target)
    stamp = time.time() - 3600
    os.utime(target, (stamp, stamp))
    r2 = run(make_docx(tmp_path / "n2.docx", "v3"), target)
    assert r1["backup"] != r2["backup"]


def test_cli_exit_codes(tmp_path):
    target = old_file(tmp_path / "BEP.docx", "old")
    source = make_docx(tmp_path / "new.docx", "new")
    assert si.main([source, target, "--wait-seconds", "0", "--dry-run"]) == 0
    (tmp_path / "~$BEP.docx").write_bytes(b"x")
    assert si.main([source, target, "--wait-seconds", "0"]) == 1
