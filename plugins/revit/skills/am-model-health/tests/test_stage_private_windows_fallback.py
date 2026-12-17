"""Windows Python 3.10-3.12 fallback for private staging parents (runs on any OS with fakes)."""

import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import stage_family_library as staging

REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT


@pytest.fixture
def fallback(tmp_path, monkeypatch):
    """Pretend to be Windows with Python 3.12. The user folders are two real folders in tmp_path."""
    local = (tmp_path / "local").resolve()
    temp = (tmp_path / "temp").resolve()
    local.mkdir()
    temp.mkdir()
    monkeypatch.setattr(staging, "windows_fallback_in_use", lambda: True)
    monkeypatch.setattr(staging, "private_user_roots", lambda: [local, temp])
    monkeypatch.setattr(sys, "version_info", (3, 12, 0, "final", 0))
    return local, temp, tmp_path.resolve()


def fake_reparse(monkeypatch, *bad):
    real = os.lstat
    names = {os.path.normcase(str(item)) for item in bad}

    def lstat(path, *args, **kwargs):
        info = real(path, *args, **kwargs)
        if os.path.normcase(str(path)) in names:
            # os.stat_result has no st_file_attributes field off Windows, so use a plain object.
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=REPARSE)
        return info

    monkeypatch.setattr(staging.os, "lstat", lstat)


def test_python_313_path_is_unchanged(monkeypatch, tmp_path):
    monkeypatch.setattr(staging, "windows_fallback_in_use", lambda: False)
    monkeypatch.setattr(staging, "private_user_roots", lambda: pytest.fail("roots must not be read"))
    staging.require_private_windows_parent(tmp_path)


def test_fallback_flag_needs_windows_and_old_python(monkeypatch):
    monkeypatch.setattr(staging.os, "name", "posix")
    assert staging.windows_fallback_in_use() is False
    monkeypatch.setattr(staging.os, "name", "nt")
    monkeypatch.setattr(sys, "version_info", (3, 12, 4, "final", 0))
    assert staging.windows_fallback_in_use() is True
    monkeypatch.setattr(sys, "version_info", (3, 13, 0, "final", 0))
    assert staging.windows_fallback_in_use() is False


def test_private_roots_read_localappdata_and_temp(monkeypatch, tmp_path):
    local, temp = tmp_path / "la", tmp_path / "tmpdir"
    local.mkdir()
    temp.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(staging.tempfile, "gettempdir", lambda: str(temp))
    assert staging.private_user_roots() == [Path(os.path.realpath(local)), Path(os.path.realpath(temp))]


def test_private_roots_skip_missing_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(staging.tempfile, "gettempdir", lambda: str(tmp_path))
    assert staging.private_user_roots() == [Path(os.path.realpath(tmp_path))]


@pytest.mark.parametrize("which", [0, 1])
def test_destination_inside_each_private_root_passes(fallback, which):
    roots = fallback[:2]
    deep = roots[which] / "a" / "b"
    deep.mkdir(parents=True)
    staging.require_private_windows_parent(deep)
    staging.require_private_windows_parent(roots[which])


def test_other_parent_is_refused_and_names_both_folders(fallback):
    local, temp, base = fallback
    other = base / "shared"
    other.mkdir()
    with pytest.raises(ValueError) as error:
        staging.require_private_windows_parent(other)
    assert str(local) in str(error.value) and str(temp) in str(error.value)
    assert "3.13" in str(error.value)


def test_sibling_with_same_prefix_is_refused(fallback):
    local, _, base = fallback
    sibling = base / "local-extra"
    sibling.mkdir()
    with pytest.raises(ValueError, match="private folders"):
        staging.require_private_windows_parent(sibling)


def test_reparse_attribute_in_a_component_is_refused(fallback, monkeypatch):
    local = fallback[0]
    middle = local / "mid"
    leaf = middle / "leaf"
    leaf.mkdir(parents=True)
    fake_reparse(monkeypatch, middle)
    with pytest.raises(ValueError, match="reparse"):
        staging.require_private_windows_parent(leaf)


def test_reparse_attribute_on_the_destination_is_refused(fallback, monkeypatch):
    leaf = fallback[0] / "leaf"
    leaf.mkdir()
    fake_reparse(monkeypatch, leaf)
    with pytest.raises(ValueError, match="reparse"):
        staging.require_private_windows_parent(leaf)


@pytest.mark.skipif(os.name != "posix", reason="Symlink creation needs privileges on Windows.")
def test_symlink_out_of_the_private_root_is_refused(fallback):
    local, _, base = fallback
    target = base / "elsewhere"
    target.mkdir()
    link = local / "link"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        staging.require_private_windows_parent(link)


@pytest.mark.skipif(os.name != "posix", reason="Symlink creation needs privileges on Windows.")
def test_symlink_inside_the_private_root_is_refused(fallback):
    local = fallback[0]
    (local / "real").mkdir()
    (local / "link").symlink_to(local / "real")
    with pytest.raises(ValueError, match="link"):
        staging.require_private_windows_parent(local / "link")


def test_missing_destination_gives_a_value_error(fallback):
    with pytest.raises(ValueError, match="Cannot check"):
        staging.require_private_windows_parent(fallback[0] / "missing")


def test_python_below_310_is_refused(fallback, monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 9, 0, "final", 0))
    with pytest.raises(ValueError, match="3.10"):
        staging.require_private_windows_parent(fallback[0])


def test_stage_calls_the_check_before_any_directory_is_made(monkeypatch, tmp_path):
    from family_library_discovery import manifest_digest
    seen = []

    def refuse(destination):
        seen.append(destination)
        raise ValueError("refused")

    monkeypatch.setattr(staging, "require_private_windows_parent", refuse)
    basis = {"kind": "family-library-discovery", "version": 1, "root": str(tmp_path / "lib"),
             "root_identity": [1, 2], "files": [{
                 "path": "A.rfa", "ancestors": [[1, 2]],
                 "rfa": {"basename": "A.rfa", "bytes": 1, "sha256": "0" * 64}, "catalog": None}]}
    manifest = dict(basis, manifest_sha256=manifest_digest(basis))
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(ValueError, match="refused"):
        staging.stage(manifest, ["A.rfa"], str(dest))
    assert seen == [Path(str(dest)).absolute()]
    assert list(dest.iterdir()) == []


def test_every_user_of_the_old_rule_now_calls_the_helper():
    for name in ("batch_family_export", "family_parameter_transfer_export", "prepare_batch_family_derivation",
                 "family_library_index", "read_family_library"):
        text = (SCRIPTS / (name + ".py")).read_text(encoding="utf-8")
        assert "require_private_windows_parent" in text, name
        assert "(3, 13)" not in text, name
