"""Issue #254: `python -I` (and -s) hide the per-user packages folder, where
`pip install --user` puts pypdf and openpyxl. Each script must then name isolated mode
as the cause, not only say that the package is missing.

This file has no module-level importorskip, so it runs also where pypdf is not installed.
The tests use -s, not -I: -I also ignores PYTHONUSERBASE, so the test could not point
Python at a test per-user folder. Both flags set sys.flags.no_user_site.
"""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
BLOCKED = ("pypdf", "openpyxl", "pdfplumber")


def user_site_for(base):
    env = dict(os.environ, PYTHONUSERBASE=str(base))
    q = subprocess.run([sys.executable, "-s", "-c", "import site;print(site.getusersitepackages())"],
                       stdout=subprocess.PIPE, env=env, universal_newlines=True)
    return q.stdout.strip(), env


def run_script(name, args, env, flag):
    """Run a script with the libraries blocked, so the result is the same on every test host."""
    blocks = "".join("sys.modules[%r]=None;" % m for m in BLOCKED)
    code = ("import sys,runpy;%ssys.argv=[%r]+%r;runpy.run_path(%r,run_name='__main__')"
            % (blocks, name, list(args), os.path.join(SCRIPTS, name)))
    cmd = [sys.executable] + ([flag] if flag else []) + ["-c", code]
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                          universal_newlines=True, encoding="utf-8", errors="replace")


CASES = [
    ("compile_set.py", ["--check"], "pypdf"),
    ("find_sources.py", ["--check"], "pypdf"),
    ("read_sheet_list.py", ["--check"], "openpyxl"),
    ("source_chart.py", ["plan.json", "chart.xlsx"], "openpyxl"),
]


@pytest.mark.parametrize("name,args,package", CASES)
def test_missing_package_names_isolated_mode(tmp_path, name, args, package):
    user_site, env = user_site_for(tmp_path)
    os.makedirs(os.path.join(user_site, package))
    p = run_script(name, args, env, "-s")
    assert p.returncode == 3, p.stdout
    assert "%s is missing" % package in p.stdout, p.stdout
    assert "ISOLATED-MODE: %s is installed for this user" % package in p.stdout, p.stdout
    assert "without -I and -s" in p.stdout, p.stdout


@pytest.mark.parametrize("name,args,package", CASES)
def test_no_hint_in_a_normal_run(tmp_path, name, args, package):
    user_site, env = user_site_for(tmp_path)
    os.makedirs(os.path.join(user_site, package))
    p = run_script(name, args, env, None)
    assert p.returncode == 3, p.stdout
    assert "%s is missing" % package in p.stdout, p.stdout
    assert "ISOLATED-MODE" not in p.stdout, p.stdout


@pytest.mark.parametrize("name,args,package", CASES)
def test_no_hint_when_the_package_is_not_in_the_user_folder(tmp_path, name, args, package):
    _, env = user_site_for(tmp_path)
    p = run_script(name, args, env, "-s")
    assert p.returncode == 3, p.stdout
    assert "ISOLATED-MODE" not in p.stdout, p.stdout


def test_find_sources_check_names_isolated_mode_for_pdfplumber(tmp_path):
    """pdfplumber is optional. When only it is hidden by -s, --check still says why."""
    user_site, env = user_site_for(tmp_path)
    os.makedirs(os.path.join(user_site, "pdfplumber"))
    fake = os.path.join(str(tmp_path), "fake")
    os.makedirs(os.path.join(fake, "pypdf"))
    with open(os.path.join(fake, "pypdf", "__init__.py"), "w") as fh:
        fh.write("__version__ = 'test'\n")
    code = ("import sys,runpy;sys.path.insert(0,%r);sys.modules['pdfplumber']=None;"
            "sys.argv=['find_sources.py','--check'];runpy.run_path(%r,run_name='__main__')"
            % (fake, os.path.join(SCRIPTS, "find_sources.py")))
    p = subprocess.run([sys.executable, "-s", "-c", code], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env=env, universal_newlines=True)
    assert p.returncode == 0, p.stdout
    assert "pdfplumber missing" in p.stdout, p.stdout
    assert "ISOLATED-MODE: pdfplumber is installed for this user" in p.stdout, p.stdout
