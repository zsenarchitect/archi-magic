# -*- coding: utf-8 -*-
"""Tests for rhino_recovery_files.py (read-only autosave and backup finder)."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import rhino_recovery_files as rrf  # noqa: E402


def make(path, text="x", mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mtime is not None:
        os.utime(str(path), (mtime, mtime))
    return path


def test_classify():
    assert rrf.classify("Model.3dmbak") == "backup"
    assert rrf.classify("Model.3DMBAK") == "backup"
    assert rrf.classify("Model.bak") == "backup"
    assert rrf.classify("Model.3dm.rhl") == "lock"
    assert rrf.classify("Model_autosave.3dm") == "autosave"
    assert rrf.classify("Recovered model.3dm") == "autosave"
    assert rrf.classify("Model.3dm") is None
    assert rrf.classify("notes.txt") is None


def test_newest_first_and_ignores_plain_models(tmp_path):
    make(tmp_path / "a.3dmbak", mtime=1000)
    make(tmp_path / "b.bak", mtime=3000)
    make(tmp_path / "c.rhl", mtime=2000)
    make(tmp_path / "plain.3dm", mtime=4000)
    entries = rrf.collect([str(tmp_path)])
    assert [os.path.basename(e["path"]) for e in entries] == ["b.bak", "c.rhl", "a.3dmbak"]


def test_size_and_kind(tmp_path):
    make(tmp_path / "a.3dmbak", text="12345")
    entries = rrf.collect([str(tmp_path)])
    assert entries[0]["size"] == 5
    assert entries[0]["kind"] == "backup"


def test_depth_limit(tmp_path):
    make(tmp_path / "top.bak")
    make(tmp_path / "one" / "mid.bak")
    make(tmp_path / "one" / "two" / "deep.bak")
    names = lambda d: sorted(os.path.basename(e["path"]) for e in rrf.collect([str(tmp_path)], depth=d))
    assert names(0) == ["top.bak"]
    assert names(1) == ["mid.bak", "top.bak"]
    assert names(2) == ["deep.bak", "mid.bak", "top.bak"]


def test_same_file_from_two_folders_is_listed_once(tmp_path):
    make(tmp_path / "a.bak")
    entries = rrf.collect([str(tmp_path), str(tmp_path)])
    assert len(entries) == 1


def test_days_filter(tmp_path):
    make(tmp_path / "old.bak", mtime=1000)
    make(tmp_path / "new.bak", mtime=1000 + 5 * 86400)
    entries = rrf.collect([str(tmp_path)], now=1000 + 6 * 86400, days=2)
    assert [os.path.basename(e["path"]) for e in entries] == ["new.bak"]


def test_missing_folder_is_skipped(tmp_path):
    assert rrf.collect([str(tmp_path / "nope")]) == []


def test_default_folders_from_environment():
    env = {"TEMP": "T", "TMP": "T", "LOCALAPPDATA": os.path.join("L", "AppData"), "APPDATA": "R"}
    folders = rrf.default_folders(env)
    assert folders.count("T") == 1
    assert os.path.join("L", "AppData", "Temp") in folders
    assert os.path.join("L", "AppData", "McNeel", "Rhinoceros") in folders
    assert os.path.join("R", "McNeel", "Rhinoceros") in folders
    assert rrf.default_folders({}) == []


def test_format_size():
    assert rrf.format_size(512) == "512 B"
    assert rrf.format_size(2048) == "2.0 KB"
    assert rrf.format_size(5 * 1024 * 1024) == "5.0 MB"


def test_main_table_and_exit_codes(tmp_path, capsys):
    make(tmp_path / "a.3dmbak")
    assert rrf.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "a.3dmbak" in out and "changed nothing" in out
    empty = tmp_path / "empty"
    empty.mkdir()
    assert rrf.main([str(empty)]) == 1
    assert rrf.main([]) == 2


def test_main_json_and_limit(tmp_path, capsys):
    make(tmp_path / "a.bak", mtime=1000)
    make(tmp_path / "b.bak", mtime=2000)
    assert rrf.main([str(tmp_path), "--json", "--limit", "1"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["total"] == 2 and data["shown"] == 1
    assert data["files"][0]["path"].endswith("b.bak")


def test_main_defaults_use_environment(tmp_path, capsys, monkeypatch):
    temp = tmp_path / "tmp"
    make(temp / "Doc_autosave.3dm")
    for key in ("TMP", "LOCALAPPDATA", "APPDATA"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TEMP", str(temp))
    assert rrf.main(["--defaults"]) == 0
    assert "Doc_autosave.3dm" in capsys.readouterr().out


def test_script_never_writes():
    source = open(os.path.join(HERE, "..", "scripts", "rhino_recovery_files.py")).read()
    for banned in ("os.remove", "os.unlink", "shutil", "os.rename", "open(path, \"w", "rmtree"):
        assert banned not in source
