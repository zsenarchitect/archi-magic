"""Run the two PowerShell scripts on synthetic ODIS logs. No real log data."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
# CI for Windows users is Windows PowerShell 5.1; Linux has pwsh.
SHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(SHELL is None, reason="PowerShell is not installed")

NOBODY = "am-no-such-process"
MUTEX = "Failed to grab execution mutex. System error 258"
R1618 = "MainEngineThread is returning 1618"
CLOSED = "operation_errors: BS_ERROR_706, process completed with non-zero exit code: 1073807364"
DENIED = ("MsixCoreLib::Protocol::ExecuteForAddRequest m_classesKey.Open(HKEY_LOCAL_MACHINE, "
          "classesKeyPath.c_str(), KEY_READ | KEY_WRITE | WRITE_DAC) error code: -2147024891")
SLOW = "Unable to retrieve package Sample install path from db"
LOCKED = "bootstrap is locked"
OTHER_ODIS = "another ODIS instance running"
RESTART = "Showing popup RestartConfirm"


def line(text, clock="10:00:00", day="2026-03-01"):
    return "%s %s.000 %s" % (day, clock, text)


def write(folder, name, lines, encoding="utf-8"):
    (folder / name).write_bytes(("\r\n".join(lines) + "\r\n").encode(encoding))


def run(script, folder, *args):
    cmd = [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / script),
           "-LogDir", str(folder)] + [str(a) for a in args]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def analyze(folder, *args):
    return run("analyze-odis-logs.ps1", folder, *args)


def result_of(out):
    return [x for x in out.splitlines() if x.startswith("RESULT:")][-1]


@pytest.mark.parametrize("text,code", [
    (MUTEX, "MSI_1618"),
    (R1618, "MSI_1618"),
    (DENIED, "MSIX_CLASSES_DENIED"),
    ("Failed to install Package Sample errorCode: 4000", "MSIX_4000"),
    (LOCKED, "INSTALLER_RUNNING"),
    (OTHER_ODIS, "INSTALLER_RUNNING"),
    (RESTART, "RESTART_CONFIRM"),
    ("Action ended: InstallFinalize. Return value 3.", "OTHER_ERROR"),
    ("MainEngineThread is returning 1603", "OTHER_ERROR"),
    ("Failed to install Package Sample", "OTHER_ERROR"),
    ('{"errorCode": "0x80070002"}', "OTHER_ERROR"),
])
def test_signature(tmp_path, text, code):
    write(tmp_path, "Install.log", [line("start"), line(text, "10:00:05")])
    rc, out = analyze(tmp_path)
    assert rc == 0, out
    assert result_of(out) == "RESULT: ERROR_FOUND " + code
    assert "Cause:" in out and "Fix:" in out


def test_slow_initialize_is_not_an_error(tmp_path):
    write(tmp_path, "Install.log", [line(SLOW)])
    _, out = analyze(tmp_path)
    assert "SLOW_INITIALIZE" in out
    assert result_of(out) == "RESULT: NO_ERROR_FOUND"


def test_first_error_is_by_time_across_files_not_the_last(tmp_path):
    write(tmp_path, "Install.log", [line(DENIED, "11:00:00"), line("MainEngineThread is returning 1603", "11:30:00")])
    write(tmp_path, "Setup.log", [line(MUTEX, "09:00:00"), line(R1618, "09:00:01")])
    _, out = analyze(tmp_path)
    assert result_of(out) == "RESULT: ERROR_FOUND MSI_1618"
    assert "Where: Setup.log line 1" in out
    assert out.index("- MSI_1618 x2") < out.index("- MSIX_CLASSES_DENIED") < out.index("- OTHER_ERROR")


def test_process_closed_is_not_the_first_error(tmp_path):
    write(tmp_path, "Install.log", [line(CLOSED, "09:00:00"), line(MUTEX, "09:10:00")])
    _, out = analyze(tmp_path)
    assert result_of(out) == "RESULT: ERROR_FOUND MSI_1618"


def test_only_process_closed(tmp_path):
    write(tmp_path, "Setup.log", [line(CLOSED)])
    _, out = analyze(tmp_path)
    assert result_of(out) == "RESULT: CLOSED_ONLY"
    assert "not a root cause" in out


def test_window_leaves_out_an_old_attempt(tmp_path):
    write(tmp_path, "Install.log", [line(MUTEX, day="2026-02-01"), line(LOCKED, day="2026-03-01")])
    _, out = analyze(tmp_path)
    assert result_of(out) == "RESULT: ERROR_FOUND INSTALLER_RUNNING"
    _, out = analyze(tmp_path, "-Hours", 0)
    assert result_of(out) == "RESULT: ERROR_FOUND MSI_1618"


def test_clean_log_with_success_codes(tmp_path):
    for name in ("Install.log", "Setup.log", "DDA-UI.log"):
        write(tmp_path, name, [line("errorCode: 0"), line("MainEngineThread is returning 0"),
                               line("MainEngineThread is returning 3010"), line('"errorCode":"0x0"'),
                               line("Return value 1.")])
    rc, out = analyze(tmp_path)
    assert rc == 0
    assert result_of(out) == "RESULT: NO_ERROR_FOUND"
    assert "not a full check" not in out


def test_missing_logs(tmp_path):
    rc, out = analyze(tmp_path / "nothing")
    assert rc == 2
    assert result_of(out) == "RESULT: NOT_CHECKED"


def test_one_log_only_says_partial(tmp_path):
    write(tmp_path, "Setup.log", [line("start")])
    _, out = analyze(tmp_path)
    assert "Missing: Install.log, DDA-UI.log" in out
    assert "not a full check" in out


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-8-sig", "gbk"])
def test_encodings_and_locale(tmp_path, encoding):
    write(tmp_path, "Install.log", [line("安装程序"), line(MUTEX)], encoding)
    _, out = analyze(tmp_path)
    assert result_of(out) == "RESULT: ERROR_FOUND MSI_1618"


def test_output_is_redacted_and_short(tmp_path):
    write(tmp_path, "Install.log", [line(
        "Failed to install Package C:\\Users\\jdoe\\Temp\\a.msi \\\\srv01\\share1\\x jdoe@example.com " + "x" * 600)])
    _, out = analyze(tmp_path)
    for private in ("jdoe", "srv01", "share1", "example.com"):
        assert private not in out
    assert max(len(x) for x in out.splitlines()) < 300


def watch(folder, *args):
    return run("watch-odis.ps1", folder, "-Minutes", "0.05", "-IntervalSeconds", "1", *args)


def age(path, minutes):
    old = time.time() - minutes * 60
    os.utime(path, (old, old))


@pytest.fixture
def child():
    procs = []

    def start(code):
        p = subprocess.Popen([sys.executable, "-c", code])
        procs.append(p)
        return p

    yield start
    for p in procs:
        p.kill()
        p.wait()


def test_watch_stuck_and_does_not_end_the_process(tmp_path, child):
    write(tmp_path, "Install.log", [line("Initializing Package Sample")])
    age(tmp_path / "Install.log", 30)
    p = child("import time; time.sleep(120)")
    rc, out = watch(tmp_path, "-ProcessId", p.pid)
    assert rc == 0, out
    assert result_of(out) == "RESULT: POSSIBLY_STUCK", out
    assert p.poll() is None


def test_watch_quiet_for_a_short_time_is_not_stuck(tmp_path, child):
    write(tmp_path, "Install.log", [line("Initializing Package Sample")])
    age(tmp_path / "Install.log", 6)
    p = child("import time; time.sleep(120)")
    _, out = watch(tmp_path, "-ProcessId", p.pid)
    assert result_of(out) == "RESULT: UNKNOWN", out


def test_watch_slow_with_cpu_heartbeat(tmp_path, child):
    write(tmp_path, "Install.log", [line("Initializing Package Sample")])
    age(tmp_path / "Install.log", 30)
    p = child("while True: pass")
    _, out = watch(tmp_path, "-ProcessId", p.pid)
    assert result_of(out) == "RESULT: WORKING", out
    assert "Last package line" in out and "package lines 1" in out


def test_watch_slow_with_log_growth(tmp_path, child):
    log = tmp_path / "Install.log"
    write(tmp_path, "Install.log", [line("start")])
    p = child("import time\nwhile True:\n    time.sleep(0.3)\n    with open(%r,'a') as f: "
              "f.write('IsPackageInstalled Sample\\n')" % str(log))
    _, out = watch(tmp_path, "-ProcessId", p.pid)
    assert result_of(out) == "RESULT: WORKING", out


def test_watch_not_running(tmp_path):
    write(tmp_path, "Install.log", [line("start")])
    rc, out = watch(tmp_path, "-ProcessName", NOBODY)
    assert rc == 0, out
    assert result_of(out) == "RESULT: NOT_RUNNING"


def test_watch_nothing_at_all(tmp_path):
    rc, out = watch(tmp_path, "-ProcessName", NOBODY)
    assert rc == 2, out


def test_watch_is_time_limited(tmp_path):
    write(tmp_path, "Install.log", [line("start")])
    began = time.time()
    watch(tmp_path, "-ProcessName", NOBODY)
    assert time.time() - began < 60
    assert "[Math]::Min([Math]::Max($Minutes, 0), 60)" in (SCRIPTS / "watch-odis.ps1").read_text()


def test_scripts_are_read_only_ascii():
    banned = ("stop-process", "stop-service", "set-service", ".kill(", "taskkill", "runas",
              "register-scheduledtask", "schtasks", "set-itemproperty", "new-itemproperty",
              "remove-item", "set-content", "out-file", "writealltext")
    for f in SCRIPTS.glob("*.ps1"):
        data = f.read_bytes()
        data.decode("ascii")
        low = data.decode("ascii").lower()
        assert [w for w in banned if w in low] == [], f.name
