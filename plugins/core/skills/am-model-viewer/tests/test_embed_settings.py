"""embed_settings.py: URL settings and link checks for a public embed page (issue #288)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import embed_settings as es  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "embed_settings.py"


def test_defaults():
    settings, warnings = es.parse_embed_query("")
    assert settings == {"option": 1, "bar": True, "view": "3d", "display": "clay", "spin": True}
    assert warnings == []


def test_issue_example_link():
    settings, warnings = es.parse_embed_query(
        "https://example.com/embed/a1b2.html?option=2&bar=0&view=e&display=clay")
    assert settings == {"option": 2, "bar": False, "view": "e", "display": "clay", "spin": True}
    assert warnings == []


@pytest.mark.parametrize("query,key,value", [
    ("option=0", "option", 1), ("option=abc", "option", 1), ("option=100", "option", 1),
    ("bar=maybe", "bar", True), ("view=top", "view", "3d"), ("display=realistic", "display", "clay"),
    ("spin=2", "spin", True),
])
def test_bad_values_fall_back_with_a_warning(query, key, value):
    settings, warnings = es.parse_embed_query(query)
    assert settings[key] == value
    assert len(warnings) == 1


def test_unknown_and_repeated_settings_warn():
    settings, warnings = es.parse_embed_query("?zoom=3&view=n&view=s&SPIN=off&Display=PEN")
    assert settings["view"] == "n" and settings["spin"] is False and settings["display"] == "pen"
    assert len(warnings) == 2


def test_build_is_short_and_round_trips():
    assert es.build_embed_query(dict(es.DEFAULTS)) == ""
    q = es.build_embed_query({"option": 3, "bar": False, "view": "plan", "display": "pen", "spin": False})
    assert q == "option=3&bar=0&view=plan&display=pen&spin=0"
    assert es.parse_embed_query(q)[0] == {"option": 3, "bar": False, "view": "plan", "display": "pen", "spin": False}
    with pytest.raises(ValueError):
        es.build_embed_query({"view": "top"})


ALLOW = ["/embed/a1b2c3.html", "/embed/a1b2c3.json"]


@pytest.mark.parametrize("path", ["/embed/a1b2c3.html", "/embed/a1b2c3.json"])
def test_exact_files_pass(path):
    assert es.is_allowed_path(path, ALLOW)


@pytest.mark.parametrize("path", [
    "/embed/", "/embed", "/embed/a1b2c3.html/", "/embed/a1b2c3.htm", "/embed/a1b2c3.html.bak",
    "/embed/..%2fprivate/index.html", "/embed/..%2Fa1b2c3.html", "/embed/%2e%2e/a1b2c3.html",
    "/embed/%252e%252e/x", "/embed/../embed/a1b2c3.html", "/embed//a1b2c3.html",
    "/embed/./a1b2c3.html", "/embed\\a1b2c3.html", "/embed/a1b2c3.html?x=1", "embed/a1b2c3.html",
    "/embed/a1b2c3.html%00", "/EMBED/a1b2c3.html",
])
def test_prefix_and_traversal_paths_are_refused(path):
    assert not es.is_allowed_path(path, ALLOW)


def test_missing_headers():
    assert es.missing_headers({}) == ["referrer-policy", "x-robots-tag"]
    ok = {"Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}
    assert es.missing_headers(ok) == []
    assert es.missing_headers({"Referrer-Policy": "origin", "X-Robots-Tag": "noindex"}) == ["referrer-policy"]


def test_cli():
    run = subprocess.run([sys.executable, str(SCRIPT), "build", "--option", "2", "--bar", "0", "--view", "e"],
                         capture_output=True, text=True)
    assert run.returncode == 0 and run.stdout.strip() == "?option=2&bar=0&view=e"
    run = subprocess.run([sys.executable, str(SCRIPT), "check-path", "/embed/..%2fx", "--allow", "/embed/x"],
                         capture_output=True, text=True)
    assert run.returncode == 1 and "REFUSED" in run.stdout


# Folder guard (#288 follow-up): the public folder holds exactly the allowed files, file by file
# inside each asset subfolder. Each case below must go red; the clean case must stay green.
PUBLIC = ["viewer.js", "a1b2.html", "a1b2-1.3dm", "figures/nurse.glb", "figures/patient.glb", "cars/sedan.glb"]


def _public_folder(tmp_path):
    root = tmp_path / "embed"
    for rel in PUBLIC:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    return root


def test_folder_guard_passes_on_exact_files(tmp_path):
    root = _public_folder(tmp_path)
    (root / "empty-asset-folder").mkdir()  # a folder alone is never a stray
    assert es.folder_problems(root, PUBLIC) == []
    assert es.folder_problems(root, [p.replace("/", "\\") for p in PUBLIC]) == []


def test_folder_guard_finds_a_stray_file_in_an_asset_folder(tmp_path):
    root = _public_folder(tmp_path)
    (root / "figures" / "nurse.glb.map").write_text("x")
    assert es.folder_problems(root, PUBLIC) == ["stray file: figures/nurse.glb.map"]


def test_folder_guard_finds_a_name_dropped_from_the_allowlist(tmp_path):
    root = _public_folder(tmp_path)
    assert es.folder_problems(root, [p for p in PUBLIC if p != "cars/sedan.glb"]) == ["stray file: cars/sedan.glb"]


@pytest.mark.parametrize("prefix", ["figures", "figures/", "figures/*", "*.glb", "../embed/viewer.js", "./viewer.js"])
def test_folder_guard_refuses_a_prefix_or_pattern(tmp_path, prefix):
    root = _public_folder(tmp_path)
    allow = [p for p in PUBLIC if not p.startswith("figures/")] + [prefix]
    problems = es.folder_problems(root, allow)
    assert "not a file: allowlist entry '%s' must name exactly one file" % prefix in problems
    assert "stray file: figures/nurse.glb" in problems and "stray file: figures/patient.glb" in problems


def test_folder_guard_finds_a_missing_file(tmp_path):
    root = _public_folder(tmp_path)
    (root / "a1b2-1.3dm").unlink()
    assert es.folder_problems(root, PUBLIC) == ["missing file: a1b2-1.3dm"]


def test_folder_guard_reports_a_link(tmp_path):
    root = _public_folder(tmp_path)
    outside = tmp_path / "private"
    outside.mkdir()
    (outside / "secret.3dm").write_text("x")
    try:
        os.symlink(outside, root / "figures" / "more", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make symbolic links")
    assert es.folder_problems(root, PUBLIC) == ["link: figures/more"]


def test_folder_guard_cli(tmp_path):
    root = _public_folder(tmp_path)
    listing = tmp_path / "public-files.txt"
    listing.write_text("# public files\n" + "\n".join(PUBLIC) + "\n", encoding="utf-8")
    ok = subprocess.run([sys.executable, str(SCRIPT), "check-folder", str(root), "--allow-file", str(listing)],
                        capture_output=True, text=True)
    assert ok.returncode == 0 and ok.stdout.startswith("PASS"), ok.stdout
    (root / "stray.txt").write_text("x")
    bad = subprocess.run([sys.executable, str(SCRIPT), "check-folder", str(root), "--allow-file", str(listing)],
                         capture_output=True, text=True)
    assert bad.returncode == 1 and "stray file: stray.txt" in bad.stdout, bad.stdout
