# -*- coding: utf-8 -*-
"""Tests for transcript_digest.py (issue #274). Fixture transcripts are built here."""

import io
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)

import transcript_digest as td  # noqa: E402

PY = os.path.join(SCRIPTS, "transcript_digest.py")
PLUGIN = "archi-magic:"  # joined at run time: skill files must not spell the namespaced name
SINCE = "2026-11-18T10:00:00.0000000Z"  # the 7-digit form that the nudge hook writes
BEFORE = "2026-11-18T09:00:00.000Z"
AFTER = "2026-11-18T10:30:00.000Z"
LATER = "2026-11-18T10:31:00.000Z"
TOOL_LIST = "Available tools: mcp__pyrevit__get_context, mcp__pyrevit__run_query, mcp__pyrevit__run_modify"


def rec(kind, content, ts=AFTER, **extra):
    r = {"type": kind, "timestamp": ts, "message": {"role": kind, "content": content}}
    r.update(extra)
    return r


def tool_use(name, inp, tid="t1"):
    return rec("assistant", [{"type": "tool_use", "id": tid, "name": name, "input": inp}])


def tool_result(text, tid="t1", is_error=False, ts=LATER):
    return rec("user", [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}], ts=ts)


def write_jsonl(path, records, meta=None):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with io.open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            # Compact JSON, as Claude Code writes it: "skill":"..." with no space.
            fh.write(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n")
    if meta is not None:
        with io.open(str(path)[: -len(".jsonl")] + ".meta.json", "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
    return str(path)


def make_projects(root):
    proj = root / "projects" / "proj-a"
    # 1. Tool list names pyRevit, but no pyRevit call: not selected.
    write_jsonl(proj / "toollist.jsonl", [
        {"type": "attachment", "timestamp": AFTER, "content": TOOL_LIST},
        rec("user", "please list the open issues"),
        tool_use("Bash", {"command": "gh issue list"}),
    ])
    # 2. Compact skill launch with a plugin prefix: selected.
    write_jsonl(proj / "skill.jsonl", [
        rec("user", "renumber the sheets", ts=BEFORE),
        tool_use("Skill", {"skill": PLUGIN + "am-safe-change"}),
        rec("user", "no, that is the wrong sheet 中文", ts=LATER),
    ])
    # 3. Only am-feedback itself: not archi-magic use.
    write_jsonl(proj / "feedback.jsonl", [
        rec("user", "<command-name>/" + PLUGIN + "am-feedback</command-name>"),
        tool_use("Skill", {"skill": PLUGIN + "am-feedback"}),
    ])
    # 4. Parent without archi-magic use; its subagent makes a failing pyRevit call: selected.
    write_jsonl(proj / "parent.jsonl", [rec("user", "fix the doors in a subagent")])
    write_jsonl(proj / "parent" / "subagents" / "agent-a1.jsonl", [
        rec("user", "Check the door marks.", isSidechain=True),
        tool_use("mcp__pyrevit__run_query", {"script": "print(1)"}, tid="q1"),
        tool_result("Exit code 1\n{\"error\":\"revit_busy\",\"message\":\"a dialog is open\"}", tid="q1", is_error=True),
    ], meta={"agentType": "general-purpose"})
    # 5. An earlier scout run: skipped, even though it is full of signals.
    write_jsonl(proj / "parent" / "subagents" / "agent-s1.jsonl", [
        rec("user", "since=2026-11-18T08:00:00Z", isSidechain=True),
        tool_use("mcp__pyrevit__get_context", {}, tid="s1"),
        tool_use("Skill", {"skill": PLUGIN + "am-model-health"}, tid="s2"),
    ], meta={"agentType": PLUGIN + "am-feedback-scout"})
    # 6. Old session: changed before `since`, never read.
    old = write_jsonl(proj / "old.jsonl", [tool_use("mcp__pyrevit__run_modify", {}, tid="o1")])
    t_old = td.parse_utc("2026-11-18T09:00:00Z").timestamp()
    os.utime(old, (t_old, t_old))
    return str(root / "projects")


def test_parse_utc_accepts_the_hook_format_and_offsets():
    assert td.parse_utc(SINCE).isoformat() == "2026-11-18T10:00:00+00:00"
    assert td.parse_utc("2026-11-18T12:00:00+02:00").isoformat() == "2026-11-18T10:00:00+00:00"
    assert td.parse_utc("2026-11-18").isoformat() == "2026-11-18T00:00:00+00:00"


def test_skill_name_accepts_any_prefix_and_slash():
    assert td.skill_name(PLUGIN + "am-safe-change") == "am-safe-change"
    assert td.skill_name("/am-corner-guard") == "am-corner-guard"
    assert td.skill_name("superpowers:brainstorming") is None


def test_selects_only_sessions_that_really_used_archi_magic(tmp_path):
    projects = make_projects(tmp_path)
    out = td.build_digest(projects, td.parse_utc(SINCE))
    first = out.splitlines()[0]
    assert first.startswith("DIGEST since 2026-11-18T10:00:00Z: 2 of 4 changed session(s) used archi-magic")
    assert "1 scout transcript(s) skipped" in first
    assert "2 without archi-magic use" in first
    assert "toollist.jsonl" not in out
    assert "feedback.jsonl" not in out
    assert "old.jsonl" not in out
    assert "agent-s1" not in out and "am-model-health" not in out


def test_compact_skill_launch_is_found_and_events_before_since_are_not_shown(tmp_path):
    out = td.build_digest(make_projects(tmp_path), td.parse_utc(SINCE))
    assert "use: pyRevit calls 0; skills am-safe-change" in out
    assert "tool Skill " + PLUGIN + "am-safe-change" in out
    assert "renumber the sheets" not in out  # before since
    assert "user [correction?] no, that is the wrong sheet" in out


def test_pyrevit_call_in_a_subagent_is_found_with_its_error(tmp_path):
    out = td.build_digest(make_projects(tmp_path), td.parse_utc(SINCE))
    assert "1 subagent(s)  use: pyRevit calls 1; skills none" in out
    assert "sub1: " in out and "agent-a1.jsonl" in out
    assert "sub1 tool mcp__pyrevit__run_query print(1)" in out
    assert 'sub1 ERROR mcp__pyrevit__run_query Exit code 1 | {"error":"revit_busy"' in out


def test_no_archi_magic_use_says_nothing_to_read(tmp_path):
    proj = tmp_path / "projects" / "p"
    write_jsonl(proj / "a.jsonl", [{"type": "attachment", "timestamp": AFTER, "content": TOOL_LIST},
                                   tool_use("Skill", {"skill": PLUGIN + "am-feedback"})])
    out = td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE))
    assert out.startswith("DIGEST since 2026-11-18T10:00:00Z: no session used archi-magic")
    assert "Nothing to read." in out
    out_all = td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE), include_all=True)
    assert "1 of 1 changed session(s) listed (--all)" in out_all


def test_long_lines_are_cut_and_limits_apply(tmp_path):
    proj = tmp_path / "projects" / "p"
    write_jsonl(proj / "a.jsonl", [tool_use("mcp__pyrevit__run_query", {"script": "x" * 5000}, tid="t%d" % i)
                                   for i in range(5)])
    out = td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE), max_events=3, text_chars=40)
    lines = out.splitlines()
    assert max(len(line) for line in lines if "tool mcp__pyrevit" in line) < 120
    assert "... 2 more event(s) not shown" in out


def test_scout_without_meta_file_is_found_by_its_prompt(tmp_path):
    p = write_jsonl(tmp_path / "s" / "subagents" / "agent-x.jsonl",
                    [rec("user", "You are the am-feedback-scout. since=...", isSidechain=True)])
    assert td.is_scout_transcript(p)
    q = write_jsonl(tmp_path / "s" / "subagents" / "agent-y.jsonl",
                    [rec("user", "Check the door marks.", isSidechain=True)])
    assert not td.is_scout_transcript(q)


def test_cjk_text_under_isolated_mode_has_no_encoding_error(tmp_path):
    projects = make_projects(tmp_path)
    out_file = tmp_path / "digest.txt"
    # -I ignores PYTHONIOENCODING; without -I it would force ASCII. The script must work in both.
    for flags in (["-I"], []):
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        res = subprocess.run([sys.executable] + flags + [PY, "--since", SINCE, "--projects", projects,
                                                        "--out", str(out_file)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
        assert "中文" in res.stdout.decode("utf-8")
        with io.open(str(out_file), "r", encoding="utf-8") as fh:
            assert "中文" in fh.read()


def test_bad_since_or_missing_folder_is_an_error(tmp_path, capsys):
    assert td.main(["--since", "yesterday", "--projects", str(tmp_path)]) == 2
    assert "DIGEST ERROR" in capsys.readouterr().out
    assert td.main(["--since", SINCE, "--projects", str(tmp_path / "missing")]) == 2


def test_default_since_is_two_hours(tmp_path, capsys):
    proj = tmp_path / "projects" / "p"
    write_jsonl(proj / "a.jsonl", [tool_use("mcp__pyrevit__get_context", {},)])
    assert td.main(["--projects", str(tmp_path / "projects")]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    since = td.parse_utc(first.split()[2].rstrip(":"))
    assert abs((time.time() - 7200) - since.timestamp()) < 120


# ---- Secrets never reach the digest (PR 344) --------------------------------------------------

import datetime as _dt  # noqa: E402

import pytest  # noqa: E402

from fake_creds import FAMILIES  # noqa: E402

MARK = "[REDACTED]"


def _events_for(tmp_path, records):
    path = write_jsonl(tmp_path / "s.jsonl", [tool_use("Skill", {"skill": PLUGIN + "am-safe-change"}, tid="s0")] + records)
    return td.read_events(path, td.parse_utc(SINCE), 4000)["events"]


def _digest(tmp_path, records, text_chars=160):
    write_jsonl(tmp_path / "projects" / "p" / "s.jsonl",
                [tool_use("Skill", {"skill": PLUGIN + "am-safe-change"}, tid="s0")] + records)
    return td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE), text_chars=text_chars)


@pytest.mark.parametrize("name", sorted(FAMILIES))
@pytest.mark.parametrize("field", ["command", "url", "result"])
def test_digest_redacts_each_credential_family(tmp_path, name, field):
    text, part, _expected = FAMILIES[name]
    if field == "command":
        records = [tool_use("Bash", {"command": "run it " + text})]
    elif field == "url":
        records = [tool_use("WebFetch", {"url": "https://api.example/x?" + text})]
    else:
        records = [tool_use("Bash", {"command": "ls"}, tid="t9"),
                   tool_result("Exit code 1\n" + text, tid="t9", is_error=True)]
    out = _digest(tmp_path, records)
    assert part not in out
    assert text not in out
    assert MARK in out


def test_digest_keeps_the_key_name_and_marks_only_the_value(tmp_path):
    secret = FAMILIES["kv-password"][1]
    events = _events_for(tmp_path, [
        tool_use("Bash", {"command": "export password=" + secret + " && run"}, tid="a"),
        tool_use("Bash", {"command": 'curl -H "Authorization: Bearer ' + "abc123" * 4 + '" https://api.example/x'}, tid="b"),
        tool_use("Bash", {"command": "git clone https://jdoe:" + secret + "@host.example/r.git"}, tid="c"),
    ])
    assert [e["text"] for e in events if e["kind"] == "tool"][1:] == [
        "export password=[REDACTED] && run",
        'curl -H "Authorization: [REDACTED]" https://api.example/x',
        "git clone https://jdoe:[REDACTED]@host.example/r.git",
    ]


def test_digest_redacts_a_multi_line_key_block_before_it_is_cut(tmp_path):
    text, part, _ = FAMILIES["pem"]
    events = _events_for(tmp_path, [tool_use("Bash", {"command": "echo '" + text + "' > k.pem"})])
    tool = [e["text"] for e in events if e["kind"] == "tool"][1]
    assert tool == "echo '[REDACTED]' > k.pem"


def test_digest_redacts_before_cutting_a_long_line(tmp_path):
    text = FAMILIES["github-ghp"][0]
    out = _digest(tmp_path, [tool_use("Bash", {"command": "x" * 20 + " " + text})], text_chars=30)
    assert "ghp_" not in out


def test_digest_leaves_an_ordinary_command_unchanged(tmp_path):
    cmds = ["git status --short", "gh issue list --repo zsenarchitect/archi-magic --limit 5",
            "python -m pytest plugins/core/skills/am-feedback -q -k key_idea"]
    events = _events_for(tmp_path, [tool_use("Bash", {"command": c}, tid="c%d" % i) for i, c in enumerate(cmds)])
    assert [e["text"] for e in events if e["kind"] == "tool"][1:] == cmds
    assert MARK not in "\n".join(e["text"] for e in events)


# ---- Fix 3: bounded work per field (regex cost) ---------------------------------------------------

import time  # noqa: E402

FIELD_MAX = 10000


def run_cli(projects, timeout=5):
    start = time.perf_counter()
    res = subprocess.run([sys.executable, "-I", PY, "--projects", projects, "--since", SINCE],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return res.returncode, res.stdout.decode("utf-8", "replace"), time.perf_counter() - start


@pytest.mark.parametrize("unit", ["-", "a.", "<system-reminder>", "token=\"", "bearer "])
@pytest.mark.parametrize("where", ["command", "user", "result"])
def test_a_200000_character_field_becomes_a_marker_within_two_seconds(tmp_path, unit, where):
    big = unit * (200000 // len(unit))
    if where == "command":
        records = [tool_use("Bash", {"command": big})]
    elif where == "user":
        records = [rec("user", big)]
    else:
        records = [tool_use("Bash", {"command": "ls"}, tid="t9"), tool_result(big, tid="t9", is_error=True)]
    write_jsonl(tmp_path / "projects" / "p" / "s.jsonl",
                [tool_use("Skill", {"skill": PLUGIN + "am-safe-change"}, tid="s0")] + records)
    code, out, took = run_cli(str(tmp_path / "projects"))
    assert code == 0 and took < 2.0, (code, took)
    assert "[TRUNCATED %d chars]" % len(big) in out
    assert big[:50] not in out


def test_an_over_long_field_never_leaks_a_secret_that_sits_before_the_cut(tmp_path):
    secret = FAMILIES["kv-password"][1]
    field = "export password=" + secret + " " + "x" * (FIELD_MAX + 5)
    out = _digest(tmp_path, [tool_use("Bash", {"command": field})], text_chars=4000)
    assert secret not in out and "export" not in out
    assert "[TRUNCATED %d chars]" % len(field) in out


def test_the_field_limit_is_exact(tmp_path):
    at = "echo " + "y" * (FIELD_MAX - 5)
    over = "echo " + "y" * (FIELD_MAX - 4)
    assert len(at) == FIELD_MAX
    out = _digest(tmp_path, [tool_use("Bash", {"command": at}, tid="a"), tool_use("Bash", {"command": over}, tid="b")],
                  text_chars=20000)
    assert "tool Bash " + at in out
    assert "tool Bash [TRUNCATED %d chars]" % len(over) in out


def test_redact_is_linear_on_the_two_worst_shapes():
    for text in ("-" * 9000, "a." * 4500, "token" * 1800):
        start = time.perf_counter()
        td.redact(text)
        assert time.perf_counter() - start < 0.3, text[:6]


# ---- Fix 4: second-layer credential shapes --------------------------------------------------------

from fake_creds import SECOND_LAYER, YAML_BLOCK, CONTINUATION, PW  # noqa: E402


def _tool_texts(tmp_path, commands):
    events = _events_for(tmp_path, [tool_use("Bash", {"command": c}, tid="c%d" % i) for i, c in enumerate(commands)])
    return [e["text"] for e in events if e["kind"] == "tool"][1:]


@pytest.mark.parametrize("name", sorted(SECOND_LAYER))
def test_digest_redacts_a_second_layer_shape_and_keeps_the_rest(tmp_path, name):
    shape = SECOND_LAYER[name]
    assert _tool_texts(tmp_path, [shape["text"]]) == [shape["digest"]]


def test_digest_redacts_a_yaml_block_value_and_a_continuation_tail(tmp_path):
    got = _tool_texts(tmp_path, ["cat > c.yml <<EOF\n" + YAML_BLOCK + "name: x\nEOF", "run " + CONTINUATION])
    assert got == ["cat > c.yml <<EOF password: [REDACTED] name: x EOF", "run token=[REDACTED] && run"]
    assert PW[5:] not in "".join(got)


def test_a_number_under_a_secret_word_key_is_always_redacted_even_max_tokens(tmp_path):
    # Fail closed: no exemption for count-shaped keys. max_tokens=100 is over-redacted on purpose,
    # because a numeric PIN or code under max_password / min_secret / api_tokens is a real secret.
    cmds = ["run --max_tokens=100", 'echo {"max_tokens": 4096}', "num_tokens: 2048", "max_password=123456",
            "min_secret=4821", "api_tokens=90210", "export max_password_length=64", "export token=123456"]
    assert _tool_texts(tmp_path, cmds) == [
        "run --max_tokens=[REDACTED]", 'echo {"max_tokens": [REDACTED]', "num_tokens: [REDACTED]",
        "max_password=[REDACTED]", "min_secret=[REDACTED]", "api_tokens=[REDACTED]",
        "export max_password_length=[REDACTED]", "export token=[REDACTED]"]


def test_ten_ordinary_commands_are_unchanged(tmp_path):
    cmds = ["git status --short", "mysql -u root -p db", "mysql --protocol=tcp -h localhost", "cp -pr a b",
            "curl -s -H 'Accept: application/json' https://api.example/v1", "curl --user-agent test host",
            "git commit -m 'fix basic usage docs'", "echo Basic configuration steps", "echo Cookie: none",
            "python -m pytest -k basic_auth_ok --maxfail=1"]
    assert len(cmds) == 10
    assert _tool_texts(tmp_path, cmds) == cmds


# ---- A cost fix must not shrink what is redacted --------------------------------------------------

def _key_corpus():
    secret = PW
    word = "w" * 400
    cases = []
    for n in (0, 1, 39, 40, 41, 45, 200):
        cases.append(("password_" + "x" * n + "=" + secret, secret))
        cases.append(("my.token." + "p" * n + ": " + secret, secret))
    cases += [("auth.token." + "seg." * 50 + "leaf=" + secret, secret),
              ("X_api-key_" + word + '="' + secret + '"', secret),
              ("pre-" + word + "-secret=" + secret, secret),
              ("{\"" + "a" * 100 + "_password\": \"" + secret + "\"}", secret),
              ("api key=" + secret, secret), ("access key: " + secret, secret), ("API_KEY=" + secret, secret)]
    return cases


@pytest.mark.parametrize("text,part", _key_corpus(), ids=lambda v: str(v)[:16] + "..%d" % len(str(v)))
def test_every_key_shape_that_main_redacted_is_still_redacted(text, part):
    out = td.redact(text)
    assert part not in out
    assert MARK in out


def test_redaction_of_the_key_corpus_is_linear_at_the_field_limit():
    start = time.perf_counter()
    td.redact("a" * 4000 + "=" + "password_" * 600)
    td.redact("token" * 1999 + "=x")
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize("dashes", [3, 4, 5, 12])
@pytest.mark.parametrize("before", ["", "x", "a b ", "-"])
def test_the_private_key_header_is_redacted_after_any_run_of_dashes(dashes, before):
    head = before + "-" * dashes + "BEGIN " + "RSA " + "PRIVATE KEY" + "-" * dashes
    text = "k " + head + "\nMIIEvQ\n" + "-" * dashes + "END " + "RSA " + "PRIVATE KEY" + "-" * dashes
    out = td.redact(text)
    assert "MIIEvQ" not in out


# ---- false signals and false corrections (synthetic entries only) ----

def _kinds(tmp_path, records):
    return [(e["kind"], e["tool"], e["correction"], e["text"]) for e in _events_for(tmp_path, records)]


def _result_events(tmp_path, tool, body, is_error=False):
    recs = [tool_use(tool, {}, tid="r1"), tool_result(body, tid="r1", is_error=is_error)]
    return [e for e in _events_for(tmp_path, recs) if e["kind"] in ("signal", "result")]


@pytest.mark.parametrize("tool", ["mcp__pyrevit__get_skill", "mcp__pyrevit__list_skills", "Read", "Skill",
                                  "Grep", "ToolSearch"])
def test_reader_tool_text_with_signal_words_gives_no_signal(tmp_path, tool):
    body = "Error names: revit_busy, pipe_error.\nTraceback (most recent call last) is a Python term."
    assert _result_events(tmp_path, tool, body) == []


def test_shell_result_with_a_printed_traceback_word_and_no_error_gives_no_signal(tmp_path):
    assert _result_events(tmp_path, "Bash", "A1\nA2\nTraceback (most recent call last) was caught") == []


def test_real_busy_error_of_a_code_tool_still_gives_revit_busy(tmp_path):
    evs = _result_events(tmp_path, "mcp__pyrevit__run_modify", '{"ok": false, "error": "revit_busy"}', is_error=True)
    assert [e["kind"] for e in evs] == ["result", "signal"]
    assert "revit_busy" in evs[1]["text"]


def test_busy_status_in_the_json_of_a_successful_code_tool_still_gives_revit_busy(tmp_path):
    evs = _result_events(tmp_path, "mcp__pyrevit__run_query", '{"status": "revit_busy", "message": "wait"}')
    assert [e["kind"] for e in evs] == ["signal"]
    assert evs[0]["text"].startswith("revit_busy")


def test_code_tool_result_that_only_prints_the_word_gives_no_signal(tmp_path):
    body = '{"ok": true, "output": "the name revit_busy appears in this text"}'
    assert _result_events(tmp_path, "mcp__pyrevit__run_query", body) == []


def test_ok_false_in_a_successful_code_tool_result_still_gives_a_signal(tmp_path):
    evs = _result_events(tmp_path, "mcp__pyrevit__run_modify", '{"ok": false, "error": "x"}')
    assert [e["kind"] for e in evs] == ["signal"]


@pytest.mark.parametrize("text", [
    "<task-notification><task-id>x</task-id><summary>no, it did not finish; wrong path</summary></task-notification>",
    "This session is being continued from a previous conversation. The user said no, that is wrong.",
    "STOP. READ THIS FIRST. You are a forked worker process. Do not do it instead.",
])
def test_notices_summaries_and_fork_text_are_not_corrections(tmp_path, text):
    for content in (text, [{"type": "text", "text": text}]):
        evs = [e for e in _events_for(tmp_path, [rec("user", content)]) if e["kind"] == "user"]
        assert len(evs) == 1 and evs[0]["correction"] is False


@pytest.mark.parametrize("text", ["no, that is the wrong sheet", "Please undo that, you missed one"])
def test_a_real_user_correction_still_counts(tmp_path, text):
    for content in (text, [{"type": "text", "text": text}]):
        evs = [e for e in _events_for(tmp_path, [rec("user", content)]) if e["kind"] == "user"]
        assert len(evs) == 1 and evs[0]["correction"] is True


@pytest.mark.parametrize("name,expected", [
    ("mcp__pyrevit__run_query", True),
    ("mcp__plugin_archi-magic_pyrevit__run_modify", True),
    ("mcp__PyRevit__get_run", True),
    ("mcp__pyrevit__get_skill", False),
    ("mcp__other__run_query", False),
    ("run_query", False),
    ("", False),
])
def test_status_tool_is_found_under_any_pyrevit_server_name(name, expected):
    assert td._is_status_tool(name) is expected


def test_plugin_prefixed_pyrevit_error_still_gives_a_signal(tmp_path):
    evs = _result_events(tmp_path, "mcp__plugin_x_pyrevit__run_modify", '{"ok": false, "error": "revit_busy"}')
    assert [e["kind"] for e in evs] == ["signal"]


def _long_subagent_projects(tmp_path):
    """A projects folder whose subagent log has a full path over 260 characters, or None."""
    proj = tmp_path / "projects" / ("proj-" + "x" * 150)
    sub = os.path.join(str(proj), "11111111-2222-3333-4444-555555555555", "subagents", "agent-" + "a" * 17 + ".jsonl")
    assert len(sub) > 260
    try:
        os.makedirs(td.long_path(os.path.dirname(sub)), exist_ok=True)
        with io.open(td.long_path(sub), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(tool_use("Skill", {"skill": "am-safe-change"}), separators=(",", ":")) + "\n")
            fh.write(json.dumps(tool_result("error text", is_error=True), separators=(",", ":")) + "\n")
        with io.open(td.long_path(str(proj / "11111111-2222-3333-4444-555555555555.jsonl")), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec("user", "hello")) + "\n")
    except OSError:
        return None
    return str(tmp_path / "projects"), sub


def test_long_path_is_unchanged_off_windows_or_when_short():
    short = os.path.join("a", "b.jsonl")
    assert td.long_path(short) == short
    assert td.long_path("") == ""
    if os.name != "nt":
        assert td.long_path("/x/" + "y" * 300) == "/x/" + "y" * 300


def test_long_path_prefix_on_windows():
    import pytest
    if os.name != "nt":
        pytest.skip("the extended-length prefix is added on Windows only")
    bs = chr(92)
    out = td.long_path("C:" + bs + "a" * 300)
    assert out.startswith(bs * 2 + "?" + bs + "C:")
    assert td.long_path(out) == out


def test_subagent_log_with_path_over_260_chars_is_read(tmp_path):
    import pytest
    made = _long_subagent_projects(tmp_path)
    if made is None:
        pytest.skip("this OS or folder cannot create a path over 260 characters")
    projects, sub = made
    text = td.build_digest(projects, td.parse_utc(BEFORE), include_all=True)
    assert "1 subagent(s)" in text
    assert "SKIPPED" not in text
    assert "ERROR" in text and "am-safe-change" in text


def test_unreadable_file_is_counted_in_the_header_without_a_path(tmp_path):
    proj = tmp_path / "projects" / "proj-private-name"
    write_jsonl(proj / "ok.jsonl", [rec("user", "hello")])
    # A folder with a .jsonl name lists like a log but cannot be opened as a file.
    os.makedirs(str(proj / "broken.jsonl"))
    for extra in ([], ["--all"]):
        out = subprocess.run([sys.executable, "-I", PY, "--since", BEFORE, "--projects", str(tmp_path / "projects")] + extra,
                             capture_output=True, text=True, encoding="utf-8").stdout
        lines = [ln for ln in out.splitlines() if ln.startswith("SKIPPED")]
        assert len(lines) == 1, out
        assert lines[0].startswith("SKIPPED: 1 file(s) or folder(s) could not be read (")
        assert "proj-private-name" not in lines[0] and "broken" not in lines[0]
        assert out.splitlines().index(lines[0]) <= 2  # in the header, before any session


def test_clean_run_has_no_skipped_line(tmp_path):
    make_projects(tmp_path)
    text = td.build_digest(str(tmp_path / "projects"), td.parse_utc(BEFORE), include_all=True)
    assert "SKIPPED" not in text


# ---- All architect work (R5): --all reads every changed session, with no cap ----

def make_work_sessions(root, n_plain=12):
    """12 sessions with no archi-magic tool (PDF, email, research work) plus one pyRevit and one Rhino session."""
    proj = root / "projects" / "proj-w"
    for i in range(n_plain):
        write_jsonl(proj / ("plain%02d.jsonl" % i), [
            rec("user", "sort the sheet PDFs into one set"),
            tool_use("Bash", {"command": "ls"}),
        ])
    write_jsonl(proj / "revit.jsonl", [tool_use("mcp__pyrevit__run_query", {"script": "print(1)"}, tid="r1")])
    write_jsonl(proj / "rhino.jsonl", [tool_use("mcp__plugin_x_rhino-mcp__run_python", {"code": "1"}, tid="h1")])
    return str(root / "projects")


def test_default_selection_keeps_pyrevit_and_rhino_sessions_only(tmp_path):
    out = td.build_digest(make_work_sessions(tmp_path), td.parse_utc(SINCE))
    assert "2 of 14 changed session(s) used archi-magic" in out.splitlines()[0]
    assert "plain00" not in out
    assert "Rhino calls 1" in out


def test_all_lists_every_changed_session_with_no_cap(tmp_path):
    out = td.build_digest(make_work_sessions(tmp_path), td.parse_utc(SINCE), include_all=True)
    first = out.splitlines()[0]
    assert "14 of 14 changed session(s) listed (--all); showing 14" in first
    assert "2 with pyRevit, Rhino or am-* use" in first
    assert "not shown" not in out
    assert out.count("== session ") == 14


def test_each_session_header_says_what_it_used(tmp_path):
    out = td.build_digest(make_work_sessions(tmp_path), td.parse_utc(SINCE), include_all=True)
    headers = [line for line in out.splitlines() if line.startswith("== session ")]
    assert sum("pyRevit calls 1; skills none; Rhino calls 0" in h for h in headers) == 1
    assert sum("pyRevit calls 0; skills none; Rhino calls 1" in h for h in headers) == 1
    assert sum("pyRevit calls 0; skills none; Rhino calls 0" in h for h in headers) == 12


def test_explicit_max_sessions_still_caps_and_zero_means_no_cap(tmp_path):
    projects = make_work_sessions(tmp_path)
    since = td.parse_utc(SINCE)
    capped = td.build_digest(projects, since, max_sessions=3, include_all=True)
    assert "showing 3" in capped.splitlines()[0]
    assert "11 older session(s) not shown (raise --max-sessions)" in capped
    assert "showing 14" in td.build_digest(projects, since, max_sessions=0, include_all=True).splitlines()[0]


def test_without_all_the_default_cap_is_ten(tmp_path):
    proj = tmp_path / "projects" / "proj-c"
    for i in range(12):
        write_jsonl(proj / ("s%02d.jsonl" % i), [tool_use("mcp__pyrevit__run_query", {}, tid="q")])
    out = td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE))
    assert "showing 10" in out.splitlines()[0]
    assert "2 older session(s) not shown" in out


def test_all_still_skips_scout_runs(tmp_path):
    projects = make_projects(tmp_path)
    out = td.build_digest(projects, td.parse_utc(SINCE), include_all=True)
    assert "1 scout transcript(s) skipped" in out.splitlines()[0]
    assert "agent-s1" not in out
    assert "old.jsonl" not in out


def test_rhino_tool_name_check():
    assert td._is_rhino_tool("mcp__rhino__run_python")
    assert td._is_rhino_tool("mcp__plugin_x_Rhino-MCP__get_layers")
    assert not td._is_rhino_tool("mcp__pyrevit__run_query")
    assert not td._is_rhino_tool("Bash")


def test_cli_all_without_max_sessions_shows_everything(tmp_path):
    projects = make_work_sessions(tmp_path)
    r = subprocess.run([sys.executable, "-I", PY, "--projects", projects, "--since", SINCE, "--all"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    text = r.stdout.decode("utf-8")
    assert r.returncode == 0
    assert "showing 14" in text.splitlines()[0]

# ---- TODO-9969: digest redact() gaps -------------------------------------------------------------

def test_digest_redacts_a_comma_joined_value_tail():
    assert td.redact("password=abcdef123,ter2xyz") == "password=[REDACTED]"
    assert td.redact("password=abc, token=def") == "password=[REDACTED], token=[REDACTED]"


def test_digest_redacts_passphrase_and_password_is():
    secret = PW
    assert td.redact("passphrase: " + secret) == "passphrase: [REDACTED]"
    assert td.redact("password is " + secret) == "password is [REDACTED]"
    assert td.redact("token is " + secret) == "token is [REDACTED]"


def test_digest_redacts_emails_paths_and_phones():
    cases = [
        ("mail jdoe@example.com", "mail [REDACTED]"),
        ("see /Users/jdoe/x", "see [REDACTED]"),
        ("see C:\\Users\\jdoe\\x", "see [REDACTED]"),
        ("see Users/jdoe/Documents/x", "see [REDACTED]"),
        ("call 212-555-0147", "call [REDACTED]"),
    ]
    for text, want in cases:
        assert td.redact(text) == want, text
    # The plugin id is not an address, and "home/office" is not a path.
    assert td.redact("run archi-magic@archi-magic") == "run archi-magic@archi-magic"
    assert td.redact("go home/office today") == "go home/office today"


def test_digest_redacts_an_address_and_a_path_in_a_tool_command(tmp_path):
    got = _tool_texts(tmp_path, ["mail jdoe@example.com from /Users/jdoe/x"])
    assert got == ["mail [REDACTED] from [REDACTED]"]


# ---- Host tags and the scout fixtures (issue #661) --------------------------------------------

FIXTURES = os.path.join(HERE, "fixtures")


def _fixture_digest(tmp_path, name, **kw):
    proj = tmp_path / "projects" / "demo"
    proj.mkdir(parents=True)
    shutil.copyfile(os.path.join(FIXTURES, name), str(proj / name))
    return td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE), **kw)


def _header(out):
    return [line for line in out.splitlines() if line.startswith("== session ")]


def test_rhino_fixture_shows_the_tag_the_error_the_correction_and_the_accepted_sequence(tmp_path):
    out = _fixture_digest(tmp_path, "rhino-session.jsonl")
    assert _header(out)[0].endswith("Rhino calls 9; hosts Rhino")
    assert "ERROR mcp__rhino__execute_rhinoscript_python_code Error:" in out
    assert "user [correction?] No, that is wrong." in out
    assert "user Good, that works. Do the same" in out
    assert out.count("main tool mcp__rhino__capture_viewport") == 2


def test_office_fixture_without_a_cad_tool_is_tagged_as_office_work(tmp_path):
    out = _fixture_digest(tmp_path, "office-session.jsonl")
    head = _header(out)
    assert len(head) == 1, out  # kept without --all
    assert head[0].endswith("skills none; Rhino calls 0; hosts office")
    assert "section-draft" not in head[0] and ".xlsx" not in head[0]
    assert "user [correction?] No, the section number is wrong." in out


@pytest.mark.parametrize("name,inp,expected", [
    ("Read", {"file_path": "/w/a.3dm"}, {"Rhino"}),
    ("Write", {"file_path": "C:\\w\\facade.GH"}, {"Grasshopper"}),
    ("Bash", {"command": "ls *.dwg plan.skp"}, {"AutoCAD", "SketchUp"}),
    ("Read", {"file_path": "a.docx"}, {"office"}),
    ("Read", {"file_path": "set.pdf"}, {"PDF"}),
    ("mcp__rhino__gh_solve", {}, {"Rhino", "Grasshopper"}),
    ("mcp__grasshopper__solve", {}, {"Grasshopper"}),
    ("mcp__autocad-mcp__draw", {}, {"AutoCAD"}),
    ("mcp__sketchup__eval", {}, {"SketchUp"}),
    ("mcp__blender__run", {}, {"Blender"}),
    ("mcp__adobe_photoshop__run", {}, {"Adobe"}),
    ("mcp__word__open", {}, {"office"}),
    ("WebSearch", {"query": "exit width"}, {"web"}),
    ("mcp__1password__get", {}, set()),
    ("Bash", {"command": "curl https://cli.github.com/x; open claude.ai"}, set()),
    ("Write", {"file_path": "notes.md", "content": "export to a.dwg and b.pdf"}, set()),
])
def test_host_tags_from_tool_names_and_extensions(name, inp, expected):
    assert td.tool_hosts(name, inp) == expected


def test_host_tags_from_skill_names():
    skills = ["am-autocad-draw", "am-sketchup-scripting", "am-blender-model", "am-adobe-scripting", "am-excel-vba",
              "am-rhino-setup", "am-safe-change"]
    assert td.skill_hosts(skills) == {"AutoCAD", "SketchUp", "Blender", "Adobe", "office", "Rhino"}


def test_header_holds_tags_and_no_file_name(tmp_path):
    proj = tmp_path / "projects" / "p"
    write_jsonl(proj / "a.jsonl", [tool_use("Read", {"file_path": "/w/quiet-name.3dm"}),
                                   tool_use("Read", {"file_path": "/w/other-name.gh"}, tid="t2")])
    head = _header(td.build_digest(str(tmp_path / "projects"), td.parse_utc(SINCE)))[0]
    assert head.endswith("hosts Rhino, Grasshopper")
    assert "quiet-name" not in head and "other-name" not in head


def test_scout_text_has_the_method_kind_and_envelope_section():
    core = os.path.join(HERE, "..", "..", "..")
    with io.open(os.path.join(core, "agents", "am-feedback-scout.md"), encoding="utf-8") as fh:
        agent = fh.read()
    with io.open(os.path.join(HERE, "..", "SKILL.md"), encoding="utf-8") as fh:
        skill = fh.read()
    for text in (agent, skill):
        assert "Rhino and Grasshopper" in text and "any host" in text
    assert "Methods worth packaging:" in agent
    assert "target: <new skill | recipe in am-xxx | reference doc>" in agent
    assert "Evidence that it worked, Proposed target" in skill
    assert "the draft is not a method draft" in skill
