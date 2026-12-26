# -*- coding: utf-8 -*-
"""Tests for scan_private.py and its PowerShell twin scan-private.ps1 (issue #273)."""

import hashlib
import io
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)

import scan_private as sp  # noqa: E402

PS1 = os.path.join(SCRIPTS, "scan-private.ps1")
PY = os.path.join(SCRIPTS, "scan_private.py")
BS = "\\"  # one backslash, built in Python so no shell can change it


@pytest.fixture(autouse=True)
def no_local_list(tmp_path, monkeypatch):
    # Never read the deny list of the computer that runs the tests.
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "no-such-list.txt"))


def write(path, text, encoding="utf-8"):
    with io.open(str(path), "w", encoding=encoding, newline="") as fh:
        fh.write(text)
    return str(path)


def scan(*argv):
    out = io.StringIO()
    code = sp.run(list(argv), out=out)
    return code, out.getvalue()


def test_self_test_passes_on_the_shipped_patterns():
    code, out = scan("--self-test")
    assert code == 0
    assert out.startswith("SELF-TEST OK")


def test_windows_user_profile_path_is_a_hit(tmp_path):
    draft = write(tmp_path / "d.md", "Context\nThe log is in C:" + BS + "Users" + BS + "jdoe" + BS + "x.log\n")
    code, out = scan(draft)
    assert code == 1
    assert draft + ":2: user-profile-path" in out
    assert "SCAN HITS" in out and "SCAN CLEAN" not in out


def test_git_bash_and_mac_home_paths_are_hits(tmp_path):
    draft = write(tmp_path / "d.md", "a /c/Users/jdoe/x\nb /home/jdoe/y\n")
    code, out = scan(draft)
    assert code == 1
    assert draft + ":1: home-path" in out
    assert draft + ":2: home-path" in out


def test_plugin_id_is_the_only_at_sign_and_scans_clean(tmp_path):
    draft = write(tmp_path / "d.md", "Fix: run `claude plugin update archi-magic@archi-magic`.\n"
                                     "See https://github.com/zsenarchitect/archi-magic/issues/273\n")
    code, out = scan(draft)
    assert code == 0, out
    assert out.strip().splitlines()[-1].startswith("SCAN CLEAN: 1 file(s)")


def test_other_at_signs_links_numbers_and_guids_are_hits(tmp_path):
    draft = write(tmp_path / "d.md", "\n".join([
        "mail jdoe@example.com",
        "link https://example.com/page",
        "fake https://github.com/zsenarchitect-evil.example/x",
        "element 12345678",
        "run 0123abcd-4567-89ab-cdef-0123456789ab",
        "plugin id with another domain archi-magic@archi-magic.example",
    ]) + "\n")
    code, out = scan(draft)
    assert code == 1
    for line, name in [(1, "at-sign"), (2, "link"), (3, "link"), (4, "long-number"), (5, "guid"), (6, "at-sign")]:
        assert "%s:%d: %s" % (draft, line, name) in out


def test_fixed_term_ending_with_a_backslash_is_plain_text(tmp_path):
    terms = write(tmp_path / "terms.txt", "# names from the session\nProject Zeta\nD:" + BS + "Jobs" + BS + "\n")
    draft = write(tmp_path / "d.md", "The model of project zeta\nsaved in d:" + BS + "jobs" + BS + "a.rvt\nclean line\n")
    code, out = scan("--terms", terms, draft)
    assert code == 1, out
    assert draft + ":1: term file line 2 (terms.txt)" in out
    assert draft + ":2: term file line 3 (terms.txt)" in out
    assert ":3:" not in out


def test_term_given_on_the_command_line(tmp_path):
    draft = write(tmp_path / "d.md", "Tower B is late\n")
    code, out = scan("--term", "tower b", draft)
    assert code == 1
    assert draft + ":1: term 1" in out


def test_broken_regex_terms_file_is_an_error_not_clean(tmp_path):
    # The failure in issue #273: a pattern that ends with one backslash.
    bad = write(tmp_path / "bad.txt", "C:" + BS + "Users" + BS + "\n")
    draft = write(tmp_path / "d.md", "nothing private here\n")
    code, out = scan("--terms-regex", bad, draft)
    assert code == 2
    assert out.startswith("SCAN ERROR: regex file bad.txt line 1")
    assert "CLEAN" not in out


def test_local_deny_list_is_read_and_a_broken_one_is_an_error(tmp_path, monkeypatch):
    draft = write(tmp_path / "d.md", "Firm Q drawing\n")
    good = write(tmp_path / "local.txt", "# local list\nfirm\\s+q\n")
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", good)
    code, out = scan(draft)
    assert code == 1
    assert draft + ":1: local deny list line 2" in out
    assert "Firm Q" not in out.replace(draft, "")  # the term itself is never printed
    code, out = scan("--no-local-terms", draft)
    assert code == 0
    broken = write(tmp_path / "broken.txt", "(unclosed\n")
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", broken)
    code, out = scan(draft)
    assert code == 2 and out.startswith("SCAN ERROR: local deny list line 1")


@pytest.mark.parametrize("case", ["missing", "empty", "not-utf8", "none"])
def test_unreadable_input_is_an_error(tmp_path, case):
    good = write(tmp_path / "good.md", "plain text\n")
    if case == "missing":
        argv = [good, str(tmp_path / "missing.md")]
    elif case == "empty":
        argv = [good, write(tmp_path / "empty.md", "  \n")]
    elif case == "not-utf8":
        p = tmp_path / "latin.md"
        p.write_bytes(b"caf\xe9\n")
        argv = [good, str(p)]
    else:
        argv = []
    code, out = scan(*argv)
    assert code == 2
    assert out.startswith("SCAN ERROR")
    assert "CLEAN" not in out


def test_missing_terms_file_is_an_error(tmp_path):
    draft = write(tmp_path / "d.md", "plain\n")
    code, out = scan("--terms", str(tmp_path / "nope.txt"), draft)
    assert code == 2 and "SCAN ERROR" in out


def test_bom_and_crlf_drafts_keep_line_numbers(tmp_path):
    p = tmp_path / "d.md"
    p.write_bytes(b"\xef\xbb\xbfline one\r\nline two jdoe@example.com\r\n")
    code, out = scan(str(p))
    assert code == 1
    assert str(p) + ":2: at-sign" in out


def test_broken_pattern_file_or_a_dead_pattern_is_an_error(tmp_path, monkeypatch):
    draft = write(tmp_path / "d.md", "plain\n")
    bad = write(tmp_path / "p.txt", "deny\tbroken\t(oops\tx\n")
    monkeypatch.setattr(sp, "PATTERN_FILE", bad)
    code, out = scan(draft)
    assert code == 2 and "does not compile" in out
    # A pattern that cannot find its own test line fails the self-test.
    dead = write(tmp_path / "dead.txt", pin_line("deny", [("at-sign", "@@@@")]) +
                 "\ndeny\tat-sign\t@@@@\tjdoe@example.com\n")
    monkeypatch.setattr(sp, "PATTERN_FILE", dead)
    code, out = scan(draft)
    assert code == 2 and "self-test: pattern 'at-sign' missed its test line" in out


def test_bad_arguments_are_an_error(capsys):
    code = sp.main(["--no-such-flag"])
    out = capsys.readouterr().out
    assert code == 2 and "SCAN ERROR" in out


def test_cjk_draft_under_isolated_mode_has_no_encoding_error(tmp_path):
    draft = write(tmp_path / "d.md", "中文 テスト jdoe@example.com\n")
    env = dict(os.environ, PYTHONIOENCODING="ascii", ARCHI_MAGIC_PRIVATE_TERMS=str(tmp_path / "none.txt"))
    res = subprocess.run([sys.executable, "-I", PY, "--term", "中文", draft],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert res.returncode == 1, res.stderr
    out = res.stdout.decode("utf-8")
    assert ":1: at-sign" in out and ":1: term 1" in out


# ---- PowerShell twin: same results as the Python scan -------------------------------------

def _powershell():
    for exe in ("powershell", "pwsh"):
        path = shutil.which(exe)
        if path:
            return path
    return None


PWSH = _powershell()


def run_ps(*args):
    cmd = [PWSH, "-NoProfile", "-NonInteractive"]
    if os.name == "nt":
        cmd += ["-ExecutionPolicy", "Bypass"]
    res = subprocess.run(cmd + ["-File", PS1] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return res.returncode, res.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_gives_the_same_results(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    terms = write(tmp_path / "terms.txt", "Project Zeta\nD:" + BS + "Jobs" + BS + "\n")
    hits = write(tmp_path / "hits.md", "\n".join([
        "Context for project zeta",
        "path C:" + BS + "Users" + BS + "jdoe" + BS + "x and /c/Users/jdoe and d:" + BS + "jobs" + BS + "a",
        "mail jdoe@example.com, id 12345678, run 0123abcd-4567-89ab",
        "links https://example.com and https://github.com/zsenarchitect/archi-magic/issues/1",
        "update archi-magic@archi-magic",
    ]) + "\n")
    clean = write(tmp_path / "clean.md", "run `claude plugin update archi-magic@archi-magic`\n")
    bad = write(tmp_path / "bad.txt", "C:" + BS + "Users" + BS + "\n")

    def hit_lines(text):
        return sorted(line for line in text.splitlines() if not line.startswith("SCAN"))

    code_py, out_py = scan("--terms", terms, hits)
    code_ps, out_ps = run_ps("-TermsFile", terms, hits)
    assert code_py == code_ps == 1, out_ps
    assert hit_lines(out_py) == hit_lines(out_ps)

    code_ps, out_ps = run_ps(clean)
    assert code_ps == 0 and "SCAN CLEAN: 1 file(s)" in out_ps, out_ps

    code_ps, out_ps = run_ps("-TermsRegexFile", bad, clean)
    assert code_ps == 2 and out_ps.startswith("SCAN ERROR") and "CLEAN" not in out_ps, out_ps

    code_ps, out_ps = run_ps(str(tmp_path / "missing.md"))
    assert code_ps == 2 and out_ps.startswith("SCAN ERROR"), out_ps

    code_ps, out_ps = run_ps("-SelfTest")
    assert code_ps == 0 and out_ps.startswith("SELF-TEST OK"), out_ps


# ---- An allowed token exempts only itself; credentials fail the scan (PR 344) -----------------

from fake_creds import FAMILIES  # noqa: E402


def hit_names(out, draft):
    """Hit names per line number, from the '<file>:<line>: <name>' output lines."""
    found = {}
    for text in out.splitlines():
        if text.startswith(draft + ":"):
            n, name = text[len(draft) + 1:].split(": ", 1)
            found.setdefault(int(n), []).append(name)
    return found


def test_repo_link_does_not_hide_an_email_and_a_user_path_after_it(tmp_path):
    draft = write(tmp_path / "d.md", "see https://github.com/zsenarchitect/archi-magic/issues/1?r=jdoe@example.com/Users/jdoe/x\n")
    code, out = scan(draft)
    assert code == 1, out
    assert "SCAN CLEAN" not in out
    assert sorted(hit_names(out, draft)[1]) == ["at-sign", "home-path"]


def test_plugin_id_does_not_hide_the_rest_of_its_line(tmp_path):
    draft = write(tmp_path / "d.md", "run archi-magic@archi-magic then mail jdoe@example.com\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["at-sign"]}


@pytest.mark.parametrize("text", [
    "jdoe@archi-magic",
    "x-archi-magic@archi-magic",
    "jdoe@archi-magic@archi-magic",
    "archi-magic@archi-magic@evil.example",
    "archi-magic@archi-magic.example",
    "xarchi-magic@archi-magic",
])
def test_an_address_that_is_not_exactly_the_plugin_id_is_flagged(tmp_path, text):
    draft = write(tmp_path / "d.md", "run " + text + "\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["at-sign"]}


def test_only_the_allowed_repo_link_and_plugin_id_stay_clean(tmp_path):
    draft = write(tmp_path / "d.md", "Report: https://github.com/zsenarchitect/archi-magic/issues/new\n"
                                     "Fix: `claude plugin update archi-magic@archi-magic`\n"
                                     "Both: https://github.com/zsenarchitect/archi-magic and archi-magic@archi-magic.\n")
    code, out = scan(draft)
    assert code == 0, out
    assert out.strip().splitlines()[-1].startswith("SCAN CLEAN: 1 file(s)")


def test_missing_or_unusable_pattern_file_is_an_error_not_clean(tmp_path, monkeypatch):
    draft = write(tmp_path / "d.md", "plain text\n")
    bad_utf8 = tmp_path / "p.txt"
    bad_utf8.write_bytes(b"deny\tat-sign\t@\tjdoe@example.com\xe9\n")
    for target in (str(tmp_path / "no-such-patterns.txt"), str(tmp_path), str(bad_utf8)):
        monkeypatch.setattr(sp, "PATTERN_FILE", target)
        code, out = scan(draft)
        assert code == 2, out
        assert out.startswith("SCAN ERROR")
        assert "CLEAN" not in out


def test_an_internal_failure_is_scan_error_and_never_prints_the_draft(tmp_path, monkeypatch):
    secret = "ghp_" + "A" * 36
    draft = write(tmp_path / "d.md", "token " + secret + "\n")

    def boom(*_a, **_k):
        raise RuntimeError("failed on " + secret)

    monkeypatch.setattr(sp, "scan_line", boom)
    code, out = scan(draft)
    assert code == 2
    assert out.startswith("SCAN ERROR")
    assert "CLEAN" not in out
    assert secret not in out


@pytest.mark.parametrize("name", sorted(FAMILIES))
def test_a_draft_holding_a_credential_is_not_clean(tmp_path, name):
    text, part, expected = FAMILIES[name]
    draft = write(tmp_path / "d.md", "Context line\nThe session used " + text + " here\nEnd\n")
    code, out = scan(draft)
    assert code == 1, out
    assert "SCAN CLEAN" not in out
    assert expected in [n for names in hit_names(out, draft).values() for n in names], out
    assert part not in out  # the scan never prints the credential


def test_ordinary_text_with_the_words_token_and_key_stays_clean(tmp_path):
    draft = write(tmp_path / "d.md", "The key idea: a token budget limits the password rules page.\n"
                                     "Value shown as password=[REDACTED] and token: <name>.\n")
    code, out = scan(draft)
    assert code == 0, out


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_the_bypass_and_credential_drafts(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    lines = ["see https://github.com/zsenarchitect/archi-magic/issues/1?r=jdoe@example.com/Users/jdoe/x",
             "run jdoe@archi-magic", "run archi-magic@archi-magic.example"]
    lines += ["used " + FAMILIES[name][0].replace("\n", " ") for name in sorted(FAMILIES)]
    hits = write(tmp_path / "hits.md", "\n".join(lines) + "\n")
    code_py, out_py = scan(hits)
    code_ps, out_ps = run_ps(hits)
    assert code_py == code_ps == 1, out_ps

    def hit_lines(text):
        return sorted(line for line in text.splitlines() if not line.startswith("SCAN"))

    assert hit_lines(out_py) == hit_lines(out_ps)
    assert len(hit_lines(out_py)) >= len(lines)
    ok = write(tmp_path / "ok.md", "Fix: archi-magic@archi-magic at https://github.com/zsenarchitect/archi-magic\n")
    code_ps, out_ps = run_ps(ok)
    assert code_ps == 0 and "SCAN CLEAN" in out_ps, out_ps
    code_ps, out_ps = run_ps(str(tmp_path / "missing.md"))
    assert code_ps == 2 and "CLEAN" not in out_ps


# ---- Fix 1: text that is not scannable is an error, never clean (decoder bypass) ------------------

NOT_TEXT = ("control or invisible characters (not plain text) in %s")


def error_line(draft):
    return "SCAN ERROR: " + NOT_TEXT % draft + ". This is not a clean scan."


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_wide_text_without_a_bom_is_an_error_not_clean(tmp_path, codec):
    draft = tmp_path / "d.md"
    draft.write_bytes("/Users/jdoe/project\n".encode(codec))
    code, out = scan(str(draft))
    assert (code, out.strip()) == (2, error_line(str(draft)))
    assert "jdoe" not in out


def test_utf16_with_a_bom_stays_an_error(tmp_path):
    draft = tmp_path / "d.md"
    draft.write_bytes("/Users/jdoe/project\n".encode("utf-16"))
    code, out = scan(str(draft))
    assert (code, out.strip()) == (2, "SCAN ERROR: not UTF-8 text: %s. This is not a clean scan." % draft)


# Invisible characters, written as code points so this file holds none of them.
SPLITTERS = [chr(c) for c in (
    0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x180E, 0x200B, 0x200C, 0x200D, 0x200E, 0x200F,
    0x2028, 0x2029, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2060, 0x2064, 0x2066, 0x2069,
    0x3164, 0xFE00, 0xFE0F, 0xFEFF, 0xFFA0, 0xE000, 0xF0000, 0xE0001, 0xE0020, 0xE007F, 0xE0100,
    0x0085, 0x009F, 0x00, 0x01, 0x0B, 0x0C, 0x1B, 0x7F)]
BOM = chr(0xFEFF)


@pytest.mark.parametrize("ch", SPLITTERS, ids=lambda c: "U+%04X" % ord(c))
@pytest.mark.parametrize("shape", ["/Us%sers/jdoe/x", "C:" + BS + "Us%sers" + BS + "jdoe", "jdoe@exa%smple.com"])
def test_a_control_or_invisible_character_inside_text_is_an_error(tmp_path, ch, shape):
    draft = write(tmp_path / "d.md", "Context\n" + shape % ch + "\n")
    code, out = scan(draft)
    assert (code, out.strip()) == (2, error_line(draft))


def test_a_bom_at_the_start_and_ordinary_whitespace_stay_scannable(tmp_path):
    plain = write(tmp_path / "plain.md", "Fix the door.\nSecond line.\n")
    bom = write(tmp_path / "bom.md", BOM + "Fix the door.\n")
    ws = write(tmp_path / "ws.md", "col1\tcol2\r\nrow\tdata\r\n\r\nlast\n")
    long300 = write(tmp_path / "long.md", ("word " * 60).strip() + "\n")
    for draft in (plain, bom, ws, long300):
        code, out = scan(draft)
        assert code == 0, out
        assert out.startswith("SCAN CLEAN: 1 file(s)")


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_text_that_is_not_scannable(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    cases = {}
    for codec in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be", "utf-16"):
        p = tmp_path / ("w-" + codec + ".md")
        p.write_bytes("/Users/jdoe/project\n".encode(codec))
        cases[codec] = str(p)
    for ch in SPLITTERS:
        cases["U+%04X" % ord(ch)] = write(tmp_path / ("c-%04X.md" % ord(ch)), "a /Us" + ch + "ers/jdoe\n")
    for name, path in sorted(cases.items()):
        code_py, out_py = scan(path)
        code_ps, out_ps = run_ps(path)
        assert code_py == code_ps == 2, (name, out_ps)
        assert out_py == out_ps, name
    for ok in (tmp_path / "ws.md", ):
        write(ok, "col1\tcol2\r\nrow\tdata\r\n")
        code_ps, out_ps = run_ps(str(ok))
        assert code_ps == 0 and "SCAN CLEAN" in out_ps, out_ps
    write(tmp_path / "bom.md", BOM + "Fix the door.\n")
    code_ps, out_ps = run_ps(str(tmp_path / "bom.md"))
    assert code_ps == 0 and "SCAN CLEAN" in out_ps, out_ps


# ---- Fix 2: a pattern file that lost a rule is an error (the pin) ------------------------------

PATTERN_TEXT = io.open(os.path.join(SCRIPTS, "private-patterns.txt"), encoding="utf-8").read()


def pin_fields(text):
    for line in text.splitlines():
        if line.startswith("pin\t"):
            return line.split("\t")
    return None


def without_rule(text, name):
    kept = [ln for ln in text.splitlines(True) if not ln.startswith("deny\t" + name + "\t")]
    assert len(kept) == len(text.splitlines(True)) - 1, name
    return "".join(kept)


def pin_line(kind, rules):
    """A pin line for rules [(name, regex)] with the hashes both scanners expect."""
    return "pin\t%s\t%d\t%s" % (kind, len(rules), ",".join(
        "%s=%s" % (n, hashlib.sha256(r.encode("utf-8")).hexdigest()[:16]) for n, r in rules))


def shipped_rules():
    """The shipped pattern file as {kind: [(name, regex)]}."""
    rules = {}
    for ln in PATTERN_TEXT.splitlines():
        if not ln.strip() or ln.startswith("#") or ln.startswith("pin\t"):
            continue
        kind, name, rx, _canary = ln.split("\t")
        rules.setdefault(kind, []).append((name, rx))
    return rules


def test_the_shipped_pin_names_every_rule_with_its_hash():
    rules = shipped_rules()
    pins = [ln.split("\t") for ln in PATTERN_TEXT.splitlines() if ln.startswith("pin\t")]
    assert [p[1] for p in pins] == ["deny", "allow", "multiline"]
    for _pin, kind, count, joined in pins:
        assert int(count) == len(rules[kind])
        assert joined.split(",") == [
            "%s=%s" % (n, hashlib.sha256(r.encode("utf-8")).hexdigest()[:16]) for n, r in rules[kind]]


@pytest.mark.parametrize("name", ["at-sign", "cred-bearer", "home-path", "cred-key-value"])
def test_a_pattern_file_without_a_pinned_rule_is_an_error(tmp_path, monkeypatch, name):
    cut = write(tmp_path / "p.txt", without_rule(PATTERN_TEXT, name))
    draft = write(tmp_path / "d.md", "jdoe@example.com and /Users/jdoe\n")
    monkeypatch.setattr(sp, "PATTERN_FILE", cut)
    code, out = scan(draft)
    assert (code, out.strip()) == (
        2, "SCAN ERROR: pattern file lost rule(s) named in its pin: %s. This is not a clean scan." % name)


def test_a_pattern_file_with_two_lost_rules_names_both(tmp_path, monkeypatch):
    cut = write(tmp_path / "p.txt", without_rule(without_rule(PATTERN_TEXT, "guid"), "link"))
    monkeypatch.setattr(sp, "PATTERN_FILE", cut)
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert (code, out.strip()) == (
        2, "SCAN ERROR: pattern file lost rule(s) named in its pin: guid, link. This is not a clean scan.")


def test_a_rule_that_is_not_in_the_pin_and_a_missing_pin_are_errors(tmp_path, monkeypatch):
    extra = PATTERN_TEXT.rstrip("\n") + "\ndeny\tnew-rule\tzzz\tzzz\n"
    nopin = "".join(ln for ln in PATTERN_TEXT.splitlines(True) if not ln.startswith("pin\t"))
    draft = write(tmp_path / "d.md", "plain\n")
    expected = {
        "extra": "SCAN ERROR: pattern file has rule(s) that its pin does not name: new-rule. This is not a clean scan.",
        "nopin": "SCAN ERROR: pattern file has no pin line. This is not a clean scan.",
    }
    for key, text in (("extra", extra), ("nopin", nopin)):
        monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / (key + ".txt"), text))
        code, out = scan(draft)
        assert (code, out.strip()) == (2, expected[key]), key


def test_a_wrong_pin_count_is_an_error(tmp_path, monkeypatch):
    fields = pin_fields(PATTERN_TEXT)
    bad = PATTERN_TEXT.replace("\t".join(fields), "\t".join(fields[:2] + [str(int(fields[2]) + 1)] + fields[3:]))
    monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / "p.txt", bad))
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert (code, out.strip()) == (2, "SCAN ERROR: pin count does not match its rule list. This is not a clean scan.")


def test_a_pin_line_with_a_rule_named_twice_is_an_error(tmp_path, monkeypatch):
    fields = pin_fields(PATTERN_TEXT)
    doubled = fields[3].split(",")[0] + "," + fields[3]
    bad = PATTERN_TEXT.replace("\t".join(fields), "\t".join(fields[:2] + ["22"] + [doubled]))
    monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / "p.txt", bad))
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert (code, out.strip()) == (2, "SCAN ERROR: pin count does not match its rule list. This is not a clean scan.")


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_a_pattern_file_that_lost_a_rule(tmp_path):
    shutil.copy(PS1, str(tmp_path / "scan-private.ps1"))
    draft = write(tmp_path / "d.md", "plain\n")
    ps1 = str(tmp_path / "scan-private.ps1")

    def run_copy(text):
        write(tmp_path / "private-patterns.txt", text)
        cmd = [PWSH, "-NoProfile", "-NonInteractive"] + (["-ExecutionPolicy", "Bypass"] if os.name == "nt" else [])
        res = subprocess.run(cmd + ["-File", ps1, draft], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return res.returncode, res.stdout.decode("utf-8", "replace").replace("\r\n", "\n").strip()

    nopin = "".join(ln for ln in PATTERN_TEXT.splitlines(True) if not ln.startswith("pin\t"))
    extra = PATTERN_TEXT.rstrip("\n") + "\ndeny\tnew-rule\tzzz\tzzz\n"
    fields = pin_fields(PATTERN_TEXT)
    badcount = PATTERN_TEXT.replace("\t".join(fields), "\t".join(fields[:2] + [str(int(fields[2]) + 1)] + fields[3:]))
    for text in (without_rule(PATTERN_TEXT, "at-sign"), without_rule(without_rule(PATTERN_TEXT, "guid"), "link"),
                 extra, nopin, badcount):
        cut_file = write(tmp_path / "p-py.txt", text)
        old = sp.PATTERN_FILE
        sp.PATTERN_FILE = cut_file
        try:
            code_py, out_py = scan(draft)
        finally:
            sp.PATTERN_FILE = old
        code_ps, out_ps = run_copy(text)
        assert code_py == code_ps == 2, out_ps
        assert out_py.strip() == out_ps
    code_ps, out_ps = run_copy(PATTERN_TEXT)
    assert code_ps == 0 and out_ps.startswith("SCAN CLEAN"), out_ps


def test_ordinary_non_ascii_text_stays_scannable(tmp_path):
    # emoji without a joiner, CJK, accented letters, smart quotes, dashes, no-break space
    text = "".join(chr(c) for c in (0x1F389, 0x20, 0x4E2D, 0x6587, 0x20, 0xE9, 0xE8, 0x20, 0x201C, 0x201D, 0x2019,
                                    0x2013, 0x2014, 0x00A0, 0x2026, 0x30C6)) + "\n"
    draft = write(tmp_path / "d.md", BOM + text)
    code, out = scan(draft)
    assert code == 0, out
    assert out.startswith("SCAN CLEAN: 1 file(s)")


def test_sources_hold_no_raw_invisible_or_non_ascii_character_in_the_scan_code():
    for name in ("scan_private.py", "scan-private.ps1"):
        with io.open(os.path.join(SCRIPTS, name), "rb") as fh:
            assert all(b < 128 for b in fh.read()), name


# ---- Fix 3: bounded work per line (regex cost) ----------------------------------------------------

import time  # noqa: E402

MAX_LINE = 5000


def run_cli(*args, timeout=10):
    env = dict(os.environ)
    start = time.perf_counter()
    res = subprocess.run([sys.executable, "-I", PY] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=env, timeout=timeout)
    return res.returncode, res.stdout.decode("utf-8", "replace"), time.perf_counter() - start


@pytest.mark.parametrize("unit", ["-", "a.", "token=", "://a:", "mysql "])
def test_a_200000_character_line_is_an_error_within_two_seconds(tmp_path, unit):
    draft = write(tmp_path / "d.md", "ok line\n" + (unit * (200000 // len(unit))) + "\n")
    # timeout=5 turns a run that does not finish into a failure instead of a hung test run
    code, out, took = run_cli(draft, timeout=5)
    assert took < 2.0
    assert (code, out.strip()) == (
        2, "SCAN ERROR: line 2 of %s is longer than %d characters. This is not a clean scan." % (draft, MAX_LINE))


def test_the_line_limit_is_exact_and_a_normal_line_is_fine(tmp_path):
    at_limit = write(tmp_path / "at.md", "-" * MAX_LINE + "\n")
    over = write(tmp_path / "over.md", "x" * (MAX_LINE + 1) + "\n")
    normal = write(tmp_path / "normal.md", ("word " * 60).strip() + "\n")
    assert scan(at_limit)[0] == 0
    assert scan(normal)[0] == 0
    code, out = scan(over)
    assert (code, out.strip()) == (
        2, "SCAN ERROR: line 1 of %s is longer than %d characters. This is not a clean scan." % (over, MAX_LINE))


def test_a_line_at_the_limit_is_scanned_in_linear_time(tmp_path):
    for unit in ("-", "a.", "mysql ", "token "):
        draft = write(tmp_path / "d.md", (unit * MAX_LINE)[:MAX_LINE] + "\n")
        _code, _out, took = run_cli(draft, timeout=20)
        assert took < 1.0, (unit, took)


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_the_line_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    at_limit = write(tmp_path / "at.md", "ab" * (MAX_LINE // 2) + "\n")
    over = write(tmp_path / "over.md", "ok\n" + "x" * (MAX_LINE + 1) + "\n")
    emoji = write(tmp_path / "emoji.md", chr(0x1F389) * MAX_LINE + "\n")  # 5000 characters, 10000 UTF-16 units
    for draft in (at_limit, over, emoji):
        code_py, out_py = scan(draft)
        code_ps, out_ps = run_ps(draft)
        assert code_py == code_ps, (draft, out_ps)
        assert out_py == out_ps, draft
    assert scan(over)[0] == 2 and scan(at_limit)[0] == 0 and scan(emoji)[0] == 0


# ---- Fix 4: second-layer credential shapes --------------------------------------------------------

from fake_creds import SECOND_LAYER, YAML_BLOCK, CONTINUATION, PW  # noqa: E402


@pytest.mark.parametrize("name", sorted(SECOND_LAYER))
def test_a_second_layer_credential_shape_is_a_named_hit(tmp_path, name):
    shape = SECOND_LAYER[name]
    draft = write(tmp_path / "d.md", "Context line\n" + shape["text"] + "\nEnd\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {2: [shape["rule"]]}, out
    assert shape["part"] not in out


def test_a_yaml_block_value_and_a_continuation_are_hits_on_their_key_line(tmp_path):
    for name, text in (("yaml", YAML_BLOCK), ("continuation", CONTINUATION)):
        draft = write(tmp_path / (name + ".md"), "Context\n" + text + "\n")
        code, out = scan(draft)
        assert code == 1, out
        assert hit_names(out, draft) == {2: ["cred-key-value"]}, out
        assert PW not in out


def test_ordinary_commands_and_words_near_the_new_rules_stay_clean(tmp_path):
    lines = ["Basic configuration steps and basic usage notes", "mysql -u root -p db", "mysql --protocol=tcp -h localhost",
             "cp -pr a b", "curl -s -H 'Accept: application/json' --url-ish thing", "the cookie banner shows Cookie: none",
             "curl --user-agent test host", "Set the Basic tier plan"]
    draft = write(tmp_path / "d.md", "\n".join(lines) + "\n")
    code, out = scan(draft)
    assert code == 0, out


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_second_layer_shapes(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    text = "\n".join(SECOND_LAYER[n]["text"] for n in sorted(SECOND_LAYER)) + "\n" + YAML_BLOCK + CONTINUATION + "\n"
    hits = write(tmp_path / "hits.md", text)
    code_py, out_py = scan(hits)
    code_ps, out_ps = run_ps(hits)
    assert code_py == code_ps == 1, out_ps
    assert out_py == out_ps
    ok = write(tmp_path / "ok.md", "mysql -u root -p db\nBasic configuration steps\nCookie: none\n")
    code_ps, out_ps = run_ps(ok)
    assert code_ps == 0 and "SCAN CLEAN" in out_ps, out_ps


@pytest.mark.parametrize("dashes", [3, 4, 5, 12, 40])
@pytest.mark.parametrize("before", ["", "x", "a b ", "-", "--"])
def test_the_private_key_rule_still_flags_every_run_of_dashes(tmp_path, dashes, before):
    draft = write(tmp_path / "d.md", "k " + before + "-" * dashes + "BEGIN " + "RSA " + "PRIVATE KEY" + "\n")
    code, out = scan(draft)
    assert (code, hit_names(out, draft)) == (1, {1: ["cred-private-key-block"]})


# ---- TODO-9969: old SCAN CLEAN gaps from the PR #346 review -------------------------------------

def test_unc_and_drive_less_windows_paths_are_hits(tmp_path):
    draft = write(tmp_path / "d.md", "see " + BS + BS + "srv" + BS + "Users" + BS + "jdoe" + BS + "x\n"
                                     "see " + BS + "Users" + BS + "jdoe" + BS + "y\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["user-profile-path"], 2: ["user-profile-path"]}


def test_a_bare_user_path_and_a_path_split_across_two_lines_are_hits(tmp_path):
    draft = write(tmp_path / "d.md", "see Users/jdoe/Documents/x\nsee /\nUsers/jdoe/x\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["home-path"], 2: ["home-path"], 3: ["home-path"]}


def test_a_phone_number_is_a_hit_and_ordinary_digit_shapes_stay_clean(tmp_path):
    draft = write(tmp_path / "d.md", "call 212-555-0147\ncall +1 (212) 555-0147\non 2026-12-07\nid 1234567\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["phone"], 2: ["phone"], 4: ["long-number"]}


def test_secret_key_passphrase_and_bracketed_values_are_hits(tmp_path):
    draft = write(tmp_path / "d.md", "\n".join([
        "SECRET_KEY=abcdef123",
        "passphrase: " + PW,
        "password=[" + PW + "]",
        "MY_SECRET=" + PW,
    ]) + "\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["cred-key-value"], 2: ["cred-key-value"],
                                     3: ["cred-key-value"], 4: ["cred-key-value"]}
    assert PW not in out


def test_a_key_with_its_value_on_the_next_line_is_a_hit_on_the_key_line(tmp_path):
    draft = write(tmp_path / "d.md", "password:\n  " + PW + "\n token:\n\t\"" + PW + "\"\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["cred-key-next-line"], 3: ["cred-key-next-line"]}
    assert PW not in out


def test_a_key_followed_by_a_plain_sentence_on_the_next_line_stays_clean(tmp_path):
    draft = write(tmp_path / "d.md", "Set a password:\nUse a strong one.\n")
    code, out = scan(draft)
    assert code == 0, out


def test_a_count_shaped_key_is_flagged_like_the_digest(tmp_path):
    # Fail closed, as the digest does: a numeric PIN under max_password is a real secret.
    draft = write(tmp_path / "d.md", "run --max_tokens=100\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["cred-key-value"]}


def test_placeholders_stay_clean(tmp_path):
    draft = write(tmp_path / "d.md", "Value shown as password=[REDACTED] and token: <name>.\n")
    code, out = scan(draft)
    assert code == 0, out


# Fullwidth and lookalike characters are written as code points, as in the SPLITTERS tests.
def test_a_fullwidth_address_or_path_is_an_error_not_clean(tmp_path):
    for text in ("mail jdoe" + chr(0xFF20) + "example.com\n",
                 "see " + chr(0xFF0F) + "Users" + chr(0xFF0F) + "jdoe\n"):
        draft = write(tmp_path / "d.md", text)
        code, out = scan(draft)
        assert code == 2, out
        assert out.startswith("SCAN ERROR: line 1 of %s holds encoded, fullwidth or lookalike characters" % draft)
        assert "jdoe" not in out


def test_a_percent_encoded_path_is_an_error_not_clean(tmp_path):
    for text in ("see %2FUsers%2Fjdoe%2Fx\n", "see %252FUsers%252Fjdoe\n", "mail jdoe%40example.com\n"):
        draft = write(tmp_path / "d.md", text)
        code, out = scan(draft)
        assert code == 2, out
        assert out.startswith("SCAN ERROR: line 1 of %s holds encoded, fullwidth or lookalike characters" % draft)
        assert "jdoe" not in out


def test_a_cyrillic_homoglyph_path_is_an_error_not_clean(tmp_path):
    # Cyrillic e and s look exactly like Latin e and s. A Cyrillic U looks like Y, not U,
    # so "/Ysers" is not a user path and stays clean.
    for text in ("see /Us" + chr(0x0435) + "rs/jdoe/x\n",
                 "see /U" + chr(0x0455) + "ers/jdoe/x\n"):
        draft = write(tmp_path / "d.md", text)
        code, out = scan(draft)
        assert code == 2, out
        assert "holds encoded, fullwidth or lookalike characters" in out
    draft = write(tmp_path / "d.md", "see /" + chr(0x0423) + "sers/jdoe/x\n")
    code, out = scan(draft)
    assert code == 0, out


def test_ordinary_compatibility_text_stays_clean(tmp_path):
    # A fullwidth comma, a ligature, a circled digit and halfwidth katakana: the fold changes
    # them, but nothing they spell is a match, so the draft stays clean.
    text = ("word " + chr(0xFF0C) + " word " + chr(0xFB01) + "le " + chr(0x2460) + " "
            + chr(0xFF71) + chr(0xFF72) + "\n")
    draft = write(tmp_path / "d.md", text)
    code, out = scan(draft)
    assert code == 0, out


def test_a_folded_match_on_a_line_that_already_hits_is_a_hit_not_an_error(tmp_path):
    draft = write(tmp_path / "d.md", "mail jdoe@example.com and jdoe" + chr(0xFF20) + "example.com\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["at-sign"]}


def test_a_long_s_path_is_a_hit(tmp_path):
    # Python's case-insensitive match reads the long s as an s. The PowerShell twin does not, so
    # it refuses the draft instead (SCAN ERROR); both are non-clean, the exit code differs.
    draft = write(tmp_path / "d.md", "see /u" + chr(0x017F) + "ers/jdoe/x\n")
    code, out = scan(draft)
    assert code == 1, out
    assert hit_names(out, draft) == {1: ["home-path"]}


def test_a_weakened_deny_regex_is_an_error(tmp_path, monkeypatch):
    bad = PATTERN_TEXT.replace("/(users|home)/|\\busers/[^\\s/]+/", "zzz")
    monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / "p.txt", bad))
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert code == 2
    assert out.strip() == ("SCAN ERROR: pattern file rule(s) do not match their pin: home-path. "
                           "This is not a clean scan.")


def test_an_appended_allow_rule_is_an_error(tmp_path, monkeypatch):
    wide = PATTERN_TEXT.rstrip("\n") + "\nallow\twide\t.*\tx\n"
    monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / "p.txt", wide))
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert code == 2
    assert out.strip() == ("SCAN ERROR: pattern file has rule(s) that its pin does not name: wide. "
                           "This is not a clean scan.")


def test_an_allow_rule_with_a_weakened_regex_is_an_error(tmp_path, monkeypatch):
    bad = PATTERN_TEXT.replace("(?<![\\w.+-])archi-magic@archi-magic(?![\\w-]|\\.\\w)", "archi-magic")
    monkeypatch.setattr(sp, "PATTERN_FILE", write(tmp_path / "p.txt", bad))
    code, out = scan(write(tmp_path / "d.md", "plain\n"))
    assert code == 2
    assert out.strip() == ("SCAN ERROR: pattern file rule(s) do not match their pin: plugin-id. "
                           "This is not a clean scan.")


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_the_new_gap_drafts(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    lines = [
        "see " + BS + BS + "srv" + BS + "Users" + BS + "jdoe" + BS + "x",
        "see " + BS + "Users" + BS + "jdoe" + BS + "y",
        "see Users/jdoe/Documents/x",
        "see /",
        "Users/jdoe/x",
        "call 212-555-0147",
        "SECRET_KEY=abcdef123",
        "passphrase: " + PW,
        "password=[" + PW + "]",
        "password:",
        "  " + PW,
        "Set a password:",
        "Use a strong one.",
        "run --max_tokens=100",
    ]
    hits = write(tmp_path / "hits.md", "\n".join(lines) + "\n")
    code_py, out_py = scan(hits)
    code_ps, out_ps = run_ps(hits)
    assert code_py == code_ps == 1, out_ps
    assert out_py == out_ps
    assert PW not in out_py and PW not in out_ps


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_the_fold_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    cases = {
        "fullwidth-at": "mail jdoe" + chr(0xFF20) + "example.com\n",
        "fullwidth-slash": "see " + chr(0xFF0F) + "Users" + chr(0xFF0F) + "jdoe\n",
        "percent": "see %2FUsers%2Fjdoe%2Fx\n",
        "percent-double": "see %252FUsers%252Fjdoe\n",
        "cyrillic-e": "see /Us" + chr(0x0435) + "rs/jdoe/x\n",
        "cyrillic-s": "see /U" + chr(0x0455) + "ers/jdoe/x\n",
    }
    for name, text in sorted(cases.items()):
        draft = write(tmp_path / (name + ".md"), text)
        code_py, out_py = scan(draft)
        code_ps, out_ps = run_ps(draft)
        assert code_py == code_ps == 2, (name, out_ps)
        assert out_py == out_ps, name


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_a_term_and_on_the_sharp_s(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHI_MAGIC_PRIVATE_TERMS", str(tmp_path / "none.txt"))
    draft = write(tmp_path / "d.md", "the straße is closed\nTower B is late\n")
    # -Term cannot be repeated: PowerShell refuses a named parameter given twice, even for
    # an array parameter, and -File mode binds no comma syntax either. One term goes on
    # -Term (the sharp-s case), the other in a terms file, as the skill itself does.
    terms = write(tmp_path / "t.txt", "tower b\n")
    code_py, out_py = scan("--term", "strasse", "--terms", terms, draft)
    code_ps, out_ps = run_ps("-Term", "strasse", "-TermsFile", terms, draft)
    assert code_py == code_ps == 1, out_ps
    assert out_py == out_ps


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_a_tampered_pattern_file(tmp_path):
    shutil.copy(PS1, str(tmp_path / "scan-private.ps1"))
    draft = write(tmp_path / "d.md", "plain\n")
    ps1 = str(tmp_path / "scan-private.ps1")

    def run_copy(text):
        write(tmp_path / "private-patterns.txt", text)
        cmd = [PWSH, "-NoProfile", "-NonInteractive"] + (["-ExecutionPolicy", "Bypass"] if os.name == "nt" else [])
        res = subprocess.run(cmd + ["-File", ps1, draft], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return res.returncode, res.stdout.decode("utf-8", "replace").replace("\r\n", "\n").strip()

    weakened = PATTERN_TEXT.replace("/(users|home)/|\\busers/[^\\s/]+/", "zzz")
    wide = PATTERN_TEXT.rstrip("\n") + "\nallow\twide\t.*\tx\n"
    for text in (weakened, wide):
        cut_file = write(tmp_path / "p-py.txt", text)
        old = sp.PATTERN_FILE
        sp.PATTERN_FILE = cut_file
        try:
            code_py, out_py = scan(draft)
        finally:
            sp.PATTERN_FILE = old
        code_ps, out_ps = run_copy(text)
        assert code_py == code_ps == 2, out_ps
        assert out_py.strip() == out_ps


# ---- Method drafts (issue #661) ----------------------------------------------------------------

METHOD_DRAFT = """## Context
A method from one session.
## The method
Task type: draft a specification section
Steps (abstract):
1. Ask for the section number. 2. Write the three parts. 3. Check the number form.
Inputs and outputs: a section number; a document.
Prompt template (placeholders only):
%s
## Evidence that it worked
The user accepted the result.
## Proposed target
recipe in am-masterformat
## Acceptance ideas
The draft has the three parts.
"""


@pytest.mark.parametrize("pasted", [
    "Subject: Re: lobby glazing schedule",
    "> From: Jane Doe",
    "Sent: Monday, November 16",
    "On Mon, Nov 16, 2026 Jane Doe wrote:",
    "please reply to jdoe@example.com",
])
def test_a_method_draft_with_a_pasted_email_line_fails_the_scan(tmp_path, pasted):
    draft = write(tmp_path / "method.md", METHOD_DRAFT % pasted)
    code, out = scan(draft)
    assert code == 1, out
    assert "SCAN HITS" in out


def test_a_rewritten_method_template_scans_clean(tmp_path):
    draft = write(tmp_path / "method.md", METHOD_DRAFT % "Write section <section number> about <product type>.")
    code, out = scan(draft)
    assert code == 0, out


@pytest.mark.skipif(PWSH is None, reason="no PowerShell on this computer")
def test_powershell_twin_agrees_on_method_drafts(tmp_path):
    bad = write(tmp_path / "bad.md", METHOD_DRAFT % "Subject: Re: lobby glazing schedule")
    good = write(tmp_path / "good.md", METHOD_DRAFT % "Write section <section number>.")
    code, out = run_ps(bad)
    assert code == 1 and "email-line" in out, out
    code, out = run_ps(good)
    assert code == 0, out


SHORT_CASES = [
    ("Lee", "a sleeve is present", ""), ("Lee", "leeplan", ""), ("Lee", "LEEPLAN", ""),
    ("Lee", "Lee", "hit"), ("Lee", "see Lee's plan", "hit"), ("Lee", "the Lees", "hit"),
    ("Lee", "a.lee", "hit"), ("Lee", "lee_plan", "hit"), ("Lee", "x-LEE-2", "hit"),
    ("Lee", "LeePlan", "hit"), ("Lee", "planLee", "hit"), ("Lee", "Lee2", "hit"),
    ("Lee", "sleeve, then Lee", "hit"), ("Lee", "\u8bf7Lee\u770b", "hit"),
    ("Leeds", "xleedsx", "hit"), ("\u5f20\u4e09", "\u8bf7\u5f20\u4e09\u770b", "hit"),
    ("A 12", "PA 123", ""), ("A 12", "room A 12.", "hit"), ("Ross", "Ro\u00df", "hit"),
]


def test_short_term_is_a_hit_only_as_its_own_word():
    for term, line, want in SHORT_CASES:
        got = sp.match_term(term, line)
        assert (got if got == "hit" else "") == want, (term, line, got)


def test_short_term_inside_a_word_is_a_note_and_the_scan_is_clean(tmp_path):
    draft = write(tmp_path / "d.md", "The sleeve\nis present\n")
    terms = write(tmp_path / "t.txt", "Lee\n")
    code, out = scan("--terms", terms, draft)
    assert code == 0 and "SCAN CLEAN" in out
    assert "NOTE %s:1: term file line 1 (t.txt)" % draft in out
    assert "Lee" not in out  # the output never repeats the term


@pytest.mark.skipif(PWSH is None, reason="no PowerShell")
def test_powershell_twin_agrees_on_short_terms(tmp_path):
    for i, (term, line, want) in enumerate(SHORT_CASES):
        if i % 2 and i < 12:  # each run starts one PowerShell: a sample is enough
            continue
        draft = write(tmp_path / ("d%d.md" % i), line + "\n")
        terms = write(tmp_path / ("t%d.txt" % i), term + "\n")
        run = subprocess.run([PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1,
                              "-NoLocalTerms", "-TermsFile", terms, draft],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        code, out = scan("--no-local-terms", "--terms", terms, draft)
        assert run.returncode == code == (1 if want else 0), (term, line, run.stdout)
        assert ("NOTE " in run.stdout) == ("NOTE " in out), (term, line)
