"""screenshot-html.ps1: argument checks only (issue #452). The Edge run itself needs Windows and Edge."""
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "screenshot-html.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

needs_powershell = pytest.mark.skipif(POWERSHELL is None, reason="screenshot-html.ps1 needs PowerShell.")


def run(*args):
    return subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)]
                          + [str(a) for a in args], capture_output=True, text=True)


def test_script_is_ascii():
    SCRIPT.read_bytes().decode("ascii")


@needs_powershell
def test_missing_page_exits_2(tmp_path):
    result = run("-Page", tmp_path / "missing.html", "-Out", tmp_path / "out.png")
    assert result.returncode == 2
    assert "not found" in result.stderr


@needs_powershell
def test_remote_url_exits_2(tmp_path):
    result = run("-Page", "https://example.com/", "-Out", tmp_path / "out.png")
    assert result.returncode == 2
    assert not (tmp_path / "out.png").exists()
