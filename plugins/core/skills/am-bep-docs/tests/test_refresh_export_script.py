"""Static checks for refresh-export-word.ps1. Word itself is not run here."""

from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "refresh-export-word.ps1"


def test_script_is_ascii_only():
    data = SCRIPT.read_bytes()
    assert all(b < 128 for b in data)


def test_script_names_word_not_found_exit():
    text = SCRIPT.read_text(encoding="ascii")
    assert "Word not found" in text and "exit 3" in text


@pytest.mark.skipif(not (shutil.which("powershell") or shutil.which("pwsh")), reason="no PowerShell")
def test_script_parses():
    exe = shutil.which("powershell") or shutil.which("pwsh")
    command = ("$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile("
               "'%s',[ref]$null,[ref]$e);if($e){$e|ForEach-Object{$_.Message};exit 1}" % str(SCRIPT).replace("'", "''"))
    done = subprocess.run([exe, "-NoProfile", "-Command", command], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
