"""Run the orchestration preference tests through PowerShell in CI."""
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TEST_SCRIPT = os.path.join(HERE, "test-orchestration.ps1")


def _find_powershell():
    for name in ("pwsh", "powershell.exe", "powershell"):
        path = shutil.which(name)
        if path:
            return path
    return None


def test_orchestration_powershell_suite():
    shell = _find_powershell()
    if not shell:
        pytest.skip("no PowerShell on this computer")
    proc = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", TEST_SCRIPT],
        capture_output=True,
        text=True,
        timeout=300,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0, output
    assert "0 failure(s)" in output, output
