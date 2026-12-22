# -*- coding: utf-8 -*-
"""Transcript digest for am-feedback-scout and am-feedback (issue #274).

One JSONL line of a Claude Code transcript can hold a whole tool result, so a
Grep match prints a very long line. This script reads the transcripts that
changed after `since` and prints one short line for each event after `since`:
time, transcript, kind, tool name, an ERROR mark for a failed tool call, a
[correction?] mark for user text that looks like a correction, and a short text.

By default it selects only the sessions that used archi-magic or an architect host tool after `since`:
- a real pyRevit tool call (a tool_use block named mcp__pyrevit__*), not the
  tool list that Claude Code writes into every transcript;
- a real Rhino tool call (a tool_use block of an MCP server with "rhino" in its name);
- an am-* skill launch (Skill tool call or slash command), with or without a
  plugin prefix, but not am-feedback itself;
- any host tag (see below).
Host tags name the host or file family of the work: Rhino, Grasshopper, AutoCAD, SketchUp, Blender,
Adobe, office, PDF, web. They come from MCP server names, am-* skill names, the web tools and file
extensions in tool inputs. The header holds the tag only, never a file name.
With --all it lists every changed session (PDF sets, Word and Excel files, research,
email, and so on) and shows all of them, with no limit on the number. The header of
each session says whether it used pyRevit, Rhino or am-* skills, and lists its host tags.
Subagent transcripts (<session>/subagents/*.jsonl) are read with their parent
session. Transcripts of earlier feedback scout runs are skipped.

Usage (call a real Python: "py -3" or the full path, not the Store alias):
    py -3 -I transcript_digest.py [--since <UTC time>] [--projects <dir>]
          [--max-sessions N] [--max-events 400] [--text-chars 160] [--all] [--out <file>]

The first line starts with "DIGEST since". When no session is selected,
it says "no session used archi-magic": there is nothing to read.
Output is UTF-8, also under -I (isolated mode ignores PYTHONIOENCODING).
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

UTC = dt.timezone.utc
SCOUT_AGENT = "am-feedback-scout"
NOT_ARCHI_MAGIC_USE = {"am-feedback"}

TIME_RX = re.compile(
    r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?\s*(Z|[+-]\d{2}:?\d{2})?\s*$",
    re.IGNORECASE,
)
SKILL_RX = re.compile(r"^/?(?:[\w-]+:)?(am-[\w-]+)$")
ANY_COMMAND_RX = re.compile(r"<command-name>\s*([^<]*?)\s*</command-name>")
REMINDER_RX = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
TAG_RX = re.compile(r"</?[\w-]+>")
SPACE_RX = re.compile(r"\s+")
CORRECTION_RX = re.compile(
    r"^\s*(no|nope)\b|\b(wrong|stale|not right|not what|not correct|fix the|this is also|instead|undo|revert|you missed|didn't|did not)\b",
    re.IGNORECASE,
)
SIGNAL_RX = re.compile(
    r"revit_busy|pipe_error|ResultSerializationError|Traceback \(most recent call last\)|\"ok\"\s*:\s*false",
    re.IGNORECASE,
)
# User text that the user did not type. It never counts as a correction.
NOT_TYPED_RX = re.compile(
    r"^\s*(?:<task-notification|<local-command-|This session is being continued from a previous conversation"
    r"|STOP\. READ THIS FIRST|You are a forked (?:worker|agent|process)|You are a fork)",
    re.IGNORECASE,
)
# pyRevit tools whose result is a status report of a call. Other tools print text (skills, files, search).
STATUS_TOOLS = ("run_query", "run_modify", "run_automation", "capture_view", "inspect_elements",
                "show_elements", "navigate_revit_link", "get_run")
STATUS_KEYS = ("status", "error", "error_code", "code", "reason", "type")
INPUT_KEYS = ("skill", "subagent_type", "description", "command", "file_path", "pattern", "query", "url", "path")


def parse_utc(text: str) -> dt.datetime:
    """Parse an ISO 8601 time. A time without a zone is UTC. 7 fraction digits are fine."""
    m = TIME_RX.match(str(text or ""))
    if not m:
        raise ValueError("not an ISO 8601 time: %r" % text)
    y, mo, d, h, mi, s, frac, zone = m.groups()
    micro = int((frac or "0")[:6].ljust(6, "0"))
    tz = UTC
    if zone and zone.upper() != "Z":
        z = zone.replace(":", "")
        offset = dt.timedelta(hours=int(z[1:3]), minutes=int(z[3:5]))
        tz = dt.timezone(-offset if z[0] == "-" else offset)
    when = dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), micro, tzinfo=tz)
    return when.astimezone(UTC)

# Work per field is bounded: the redaction patterns cost time for each character, and one transcript line
# can hold a whole tool result. A field longer than this is replaced by a marker. It is never cut and
# then scanned, so no part of a secret can be left in the digest.
FIELD_MAX = 10000


def bound(text: Any) -> str:
    """Return the text, or "[TRUNCATED n chars]" when it is longer than FIELD_MAX characters."""
    s = str(text or "")
    if len(s) > FIELD_MAX:
        return "[TRUNCATED %d chars]" % len(s)
    return s



REDACTED = "[REDACTED]"
_KEY_WORDS = r"(?:password|passwd|pwd|passphrase|secret|token|api[_ -]?key|access[_ -]?key|authorization)"
# A value: quoted, or a run of plain characters that may continue on the next line after a backslash.
# A comma belongs to the value when the next character is not a space: "password=abc,def" is one
# value (its tail used to leak), while "password=abc, token=def" still ends the value at the comma
# so the next pair is redacted by its own rule.
_VALUE = (r"(\"[^\"]*\"|'[^']*'|(?:[^\s\"',;&\\]|\\(?![\r\n])|,(?=\S))+"
          r"(?:\\\r?\n[ \t]*(?:[^\s\"',;&\\]|\\(?![\r\n])|,(?=\S))+)*)")
# A key: a whole run of word characters, dots and hyphens that holds a secret word. The run starts
# where the previous character is not part of a key, so each run is read once (the cost is linear),
# and no limit on its length is needed: a long key name is still redacted.
_KEY_RUN = r"(?<![\w.-])(?=[\w.-]*?" + _KEY_WORDS + r")([\w.-]+)"


def _redact_value(m: "re.Match") -> str:
    """key=value: keep the key and the separator, hide the value. No exemption: a number is hidden too
    (max_tokens=100 is over-redacted on purpose; a PIN under max_password must never leak)."""
    return m.group(1) + m.group(2) + REDACTED


def _redact_block(m: "re.Match") -> str:
    """key: | then an indented block (YAML): keep the key, hide the block."""
    return m.group(1) + m.group(2) + REDACTED + "\n"


# Each rule is (pattern, replacement). Rules run in order, before text is cut or joined.
# They keep the key name and replace only the value, so the digest stays readable.
REDACTIONS = [
    # A private key block, also one that is cut off (no END line): hide everything up to the end.
    (re.compile(r"(?<!-)-{3,}\s*BEGIN [A-Z ]*PRIVATE KEY.*?(?:PRIVATE KEY\s*-{3,}|\Z)", re.DOTALL | re.IGNORECASE), REDACTED),
    # Known token shapes.
    (re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{10,}"), REDACTED),
    (re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}"), REDACTED),
    (re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{10,}"), REDACTED),
    (re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{12,}"), REDACTED),
    (re.compile(r"(?<![A-Za-z0-9])AIza[A-Za-z0-9_-]{20,}"), REDACTED),
    (re.compile(r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]+"), REDACTED),
    # URL user:password@host.
    (re.compile(r"(://[^\s/@:]+:)[^\s/@]+(@)"), r"\1" + REDACTED + r"\2"),
    # Authorization header, with or without a scheme word.
    (re.compile(r"(\bauthorization[\"']?\s*[:=]\s*[\"']?)(?:(?:bearer|basic|token)\s+)?[^\s\"',;]+", re.IGNORECASE),
     r"\1" + REDACTED),
    (re.compile(r"(\bbearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE), r"\1" + REDACTED),
    # A Basic credential in any header (the Authorization header is handled above). A word like
    # "Basic configuration" is not base64: a real value holds a digit, "+", "/" or "=".
    (re.compile(r"(\bbasic\s+)(?=[A-Za-z0-9+/]*[0-9+/=])[A-Za-z0-9+/]{8,}={0,2}", re.IGNORECASE), r"\1" + REDACTED),
    # Cookie: name=value; name=value. Hide the whole list on that line.
    (re.compile(r"(\bcookie\s*:\s*)(?=[^\s=;]+=)[^\r\n\"']+", re.IGNORECASE), r"\1" + REDACTED),
    # curl -u user:password and curl --user user:password.
    (re.compile(r"(\bcurl\b[^\r\n]{0,200}?\s(?:-u\s*|--user[\s=]+)[^\s:]+:)[^\s]+", re.IGNORECASE), r"\1" + REDACTED),
    # mysql -pPASSWORD: the glued short flag. Only a lower-case -p (-P is the port).
    (re.compile(r"((?i:\bmysql\w*)[^\r\n]{0,200}?\s-p)[^\s]+"), r"\1" + REDACTED),
    # key: | followed by an indented block (YAML multi-line value).
    (re.compile(_KEY_RUN + r"([\"']?\s*:\s*)[|>][+-]?[ \t]*\r?\n(?:[ \t]+[^\n]*(?:\n|\Z))+", re.IGNORECASE),
     _redact_block),
    # key=value, key: value, "key": "value" for a key that names a secret.
    (re.compile(_KEY_RUN + r"([\"']?\s*[:=]\s*)" + _VALUE, re.IGNORECASE), _redact_value),
    (re.compile(r"((?:api|access) key[\"']?\s*[:=]\s*)" + _VALUE, re.IGNORECASE), r"\1" + REDACTED),
    # "password is x": the value after "is" is a secret too. Over-redacted on purpose, like the
    # key=value rule: "password is required" reads as "password is [REDACTED]".
    (re.compile(r"(\b(?:password|passwd|pwd|passphrase|secret|token|api[_ -]?key|access[_ -]?key)\s+is\s+[\"']?)[^\s\"',;]+",
                re.IGNORECASE),
     r"\1" + REDACTED),
    # A flag with its value in the next word: --token abc, --password abc.
    (re.compile(r"(\s--?(?:password|passwd|secret|token|api-key|access-key)\s+)(?!-)[^\s]+", re.IGNORECASE),
     r"\1" + REDACTED),
    # An email address, and a user or home path. Last, so the URL-userinfo rule above keeps the
    # host: "https://jdoe:[REDACTED]@host.example/r" is not re-read as an address. The plugin id
    # (archi-magic@archi-magic, no dot in the domain) is not an address and stays.
    (re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), REDACTED),
    (re.compile(r"(?:[a-z]:[\\/]+|\\\\[^\s\\/]+[\\/]+|[\\/]+)(?:users|home)[\\/][^\s\"',;]+", re.IGNORECASE),
     REDACTED),
    (re.compile(r"\busers[\\/][^\s\"',;/]+[\\/][^\s\"',;]*", re.IGNORECASE), REDACTED),
    # A phone number.
    (re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}"), REDACTED),
]


def redact(text: str) -> str:
    """Replace secret-shaped values with [REDACTED]. Runs on all digest text before it is cut."""
    text = bound(text)
    for rx, repl in REDACTIONS:
        text = rx.sub(repl, text)
    return text


def _clean(text: Any, limit: int) -> str:
    s = redact(REMINDER_RX.sub(" ", bound(text)))
    s = SPACE_RX.sub(" ", s).strip()
    if len(s) > limit:
        s = s[: max(limit - 3, 1)] + "..."
    return s


def _block_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(str(b.get("text") or ""))
            elif isinstance(b, str):
                parts.append(b)
        return "\n".join(parts)
    return ""


def is_correction(text: str) -> bool:
    """True when typed user text looks like a correction. Notices and summaries do not count."""
    return not NOT_TYPED_RX.match(text or "") and bool(CORRECTION_RX.search(text or ""))


def _is_status_tool(name: str) -> bool:
    """True for a pyRevit run tool. The server name can differ (mcp__pyrevit__x, mcp__plugin_y_pyrevit__x)."""
    parts = (name or "").split("__")
    return len(parts) >= 3 and parts[0] == "mcp" and "pyrevit" in parts[1].lower() and parts[-1] in STATUS_TOOLS


def _is_rhino_tool(name: str) -> bool:
    """True for a tool of a Rhino MCP server. The server name can differ (mcp__rhino__x, mcp__plugin_y_rhino-mcp__x)."""
    parts = (name or "").split("__")
    return len(parts) >= 3 and parts[0] == "mcp" and "rhino" in parts[1].lower()


# Host tags, in the order the header prints them.
HOSTS = ("Rhino", "Grasshopper", "AutoCAD", "SketchUp", "Blender", "Adobe", "office", "PDF", "web")
# MCP server name, split into words at "-", "_" and spaces. "word" must be a whole word ("1password" is not Word).
_SERVER_WORDS = {
    "rhino": "Rhino", "rhinoceros": "Rhino", "grasshopper": "Grasshopper", "autocad": "AutoCAD", "acad": "AutoCAD",
    "sketchup": "SketchUp", "blender": "Blender", "adobe": "Adobe", "photoshop": "Adobe", "illustrator": "Adobe",
    "indesign": "Adobe", "word": "office", "excel": "office", "powerpoint": "office", "office": "office", "pdf": "PDF",
}
_SKILL_HOSTS = (
    ("am-rhino", "Rhino"), ("am-revit2rhino", "Rhino"), ("am-autocad-", "AutoCAD"), ("am-sketchup-", "SketchUp"),
    ("am-blender-", "Blender"), ("am-adobe-", "Adobe"), ("am-excel-", "office"), ("am-pdf-", "PDF"),
    ("am-research", "web"),
)
_EXTENSION_HOSTS = {
    "3dm": "Rhino", "gh": "Grasshopper", "ghx": "Grasshopper", "dwg": "AutoCAD", "skp": "SketchUp",
    "blend": "Blender", "psd": "Adobe", "indd": "Adobe", "doc": "office", "docx": "office", "xls": "office",
    "xlsx": "office", "xlsm": "office", "ppt": "office", "pptx": "office", "pdf": "PDF",
}
# A file extension after a name character. ".github.com" and "a.document" do not match.
EXTENSION_RX = re.compile(r"(?<=[\w)\]*])\.(%s)(?![\w-]|\.\w)" % "|".join(sorted(_EXTENSION_HOSTS)), re.IGNORECASE)
# Input fields that hold file content or a prompt, not a path or a command.
CONTENT_KEYS = frozenset(("content", "old_string", "new_string", "new_source", "prompt"))
WEB_TOOLS = ("WebSearch", "WebFetch")


def _input_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in CONTENT_KEYS:
                yield from _input_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _input_strings(item)


def tool_hosts(name: str, inp: Any) -> set:
    """Host tags of one tool call, from the tool name and the file extensions in its input."""
    found = set()
    if name in WEB_TOOLS:
        found.add("web")
    parts = (name or "").split("__")
    if len(parts) >= 3 and parts[0] == "mcp":
        server = parts[1].lower()
        found.update(_SERVER_WORDS[w] for w in re.split(r"[-_ ]+", server) if w in _SERVER_WORDS)
        if "rhino" in server:
            found.add("Rhino")
        if "grasshopper" in parts[-1].lower() or ("Rhino" in found and parts[-1].lower().startswith("gh_")):
            found.add("Grasshopper")
    for text in _input_strings(inp):
        found.update(_EXTENSION_HOSTS[m.group(1).lower()] for m in EXTENSION_RX.finditer(text))
    return found


def skill_hosts(skills: Any) -> set:
    return {host for skill in skills for prefix, host in _SKILL_HOSTS if skill.startswith(prefix)}


def _is_shell_tool(name: str) -> bool:
    return name in ("Bash", "PowerShell")


def status_signal(body: str) -> Optional[str]:
    """Signal text from the JSON status fields of a pyRevit tool result, or None.

    Only the status fields are read ("ok", "status", "error", ...), not the whole text.
    """
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("ok") is False:
        return '"ok": false'
    for key in STATUS_KEYS:
        val = data.get(key)
        if isinstance(val, dict):
            val = " ".join(str(val.get(k) or "") for k in STATUS_KEYS)
        m = SIGNAL_RX.search(str(val or ""))
        if m:
            return m.group(0)
    return None


def _first_line(text: str) -> str:
    """First non-empty line. A bare 'Exit code N' line also gets the next line (the message)."""
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return ""
    if len(lines) > 1 and re.match(r"^\s*Exit code -?\d+\s*$", lines[0]):
        return lines[0].strip() + " | " + lines[1]
    return lines[0]


def _input_summary(inp: Any) -> str:
    if not isinstance(inp, dict):
        return ""
    for key in INPUT_KEYS:
        if inp.get(key):
            return str(inp[key])
    for value in inp.values():
        if isinstance(value, str) and value.strip():
            return value
    return ""


def skill_name(raw: Any) -> Optional[str]:
    """'<plugin>:am-safe-change', 'am-safe-change' or '/am-safe-change' -> 'am-safe-change'."""
    m = SKILL_RX.match(str(raw or "").strip())
    return m.group(1) if m else None


LONG_PATH_LIMIT = 240  # Windows stops at 260 characters; stay below it to be safe.


def long_path(path: str) -> str:
    """Return a path that Windows can open when it is longer than 260 characters.

    On Windows the extended-length prefix is added to an absolute path (a network path
    gets the UNC form). On Linux and macOS, and for a short path, the path is unchanged.
    The prefix is built with chr(92), so no backslash-question-mark text is needed in code.
    """
    if os.name != "nt" or not path:
        return path
    bs = chr(92)
    if path.startswith(bs * 2 + "?" + bs) or path.startswith(bs * 2 + "." + bs):
        return path
    full = os.path.abspath(path)
    if len(full) < LONG_PATH_LIMIT:
        return path
    if full.startswith(bs * 2):
        return bs * 2 + "?" + bs + "UNC" + bs + full[2:]
    return bs * 2 + "?" + bs + full


def _reason(exc: BaseException) -> str:
    """Short reason for a skipped file. It never holds a path (strerror has none)."""
    text = getattr(exc, "strerror", None) or type(exc).__name__
    return SPACE_RX.sub(" ", str(text)).strip()[:80] or type(exc).__name__


def _list_jsonl(folder: str, skipped: Dict[str, int]) -> List[str]:
    """Names of the .jsonl files in a folder. A folder that cannot be listed is counted as skipped."""
    try:
        with os.scandir(long_path(folder)) as it:
            return sorted(e.name for e in it if e.name.endswith(".jsonl"))
    except OSError as exc:
        _count(skipped, exc)
        return []


def _list_dirs(folder: str, skipped: Dict[str, int]) -> List[str]:
    try:
        with os.scandir(long_path(folder)) as it:
            return sorted(e.name for e in it if e.is_dir())
    except OSError as exc:
        _count(skipped, exc)
        return []


def _count(skipped: Dict[str, int], exc: BaseException) -> None:
    key = _reason(exc)
    skipped[key] = skipped.get(key, 0) + 1


def skipped_line(skipped: Dict[str, int]) -> str:
    """One header line for the files that could not be read: counts and reasons, no path."""
    total = sum(skipped.values())
    why = "; ".join("%d x %s" % (n, r) for r, n in sorted(skipped.items()))
    return "SKIPPED: %d file(s) or folder(s) could not be read (%s). Their events are missing from this digest." % (total, why)


def is_scout_transcript(path: str) -> bool:
    """True for the transcript of a feedback scout run (its .meta.json names the scout agent)."""
    meta = path[: -len(".jsonl")] + ".meta.json"
    if os.path.isfile(long_path(meta)):
        try:
            with io.open(long_path(meta), "r", encoding="utf-8-sig") as fh:
                agent = str(json.load(fh).get("agentType") or "")
            return agent == SCOUT_AGENT or agent.endswith(":" + SCOUT_AGENT)
        except (ValueError, OSError, AttributeError):
            pass
    # No readable meta file: look at the first prompt of a subagent transcript.
    try:
        with io.open(long_path(path), "r", encoding="utf-8", errors="replace") as fh:
            for _ in range(5):
                line = fh.readline()
                if not line:
                    break
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("type") == "user" and rec.get("isSidechain"):
                    text = _block_text((rec.get("message") or {}).get("content"))
                    return SCOUT_AGENT in text[:2000]
    except OSError:
        pass
    return False


def read_events(path: str, since: dt.datetime, text_chars: int = 160) -> Dict[str, Any]:
    """Read one transcript. Return its events after `since` and its archi-magic use."""
    events: List[Dict[str, Any]] = []
    tool_names: Dict[str, str] = {}
    pyrevit_calls = 0
    rhino_calls = 0
    skills = set()
    hosts = set()
    bad_lines = 0
    with io.open(long_path(path), "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except ValueError:
                bad_lines += 1
                continue
            if not isinstance(rec, dict):
                continue
            kind = rec.get("type")
            if kind not in ("user", "assistant"):
                continue
            msg = rec.get("message") or {}
            content = msg.get("content")
            if isinstance(content, str):
                content = bound(content)
            # Remember every tool id, also before `since`, to name a later result.
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        tool_names[str(b.get("id"))] = str(b.get("name") or "?")
            try:
                when = parse_utc(rec.get("timestamp"))
            except ValueError:
                continue
            if when <= since:
                continue

            def add(ev_kind, text="", tool="", error=False, correction=False):
                events.append({"time": when, "kind": ev_kind, "tool": tool, "error": error,
                               "correction": correction, "text": _clean(text, text_chars)})

            if kind == "user":
                if rec.get("isMeta"):
                    continue
                if isinstance(content, str):
                    cmd = ANY_COMMAND_RX.search(content)
                    if cmd:
                        name = skill_name(cmd.group(1))
                        if name and name not in NOT_ARCHI_MAGIC_USE:
                            skills.add(name)
                        add("command", cmd.group(1))
                        continue
                    text = TAG_RX.sub(" ", REMINDER_RX.sub(" ", content))
                    if text.strip():
                        add("user", text, correction=is_correction(REMINDER_RX.sub(" ", content)))
                    continue
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_result":
                        name = tool_names.get(str(b.get("tool_use_id")), "?")
                        body = bound(_block_text(b.get("content")))
                        if b.get("is_error"):
                            add("result", _first_line(body), tool=name, error=True)
                            # A signal word counts in a real error of a code or shell tool, not of a reader tool.
                            sig = SIGNAL_RX.search(body) if (_is_status_tool(name) or _is_shell_tool(name)) else None
                            if sig:
                                add("signal", sig.group(0) + ": " + _first_line(body), tool=name)
                        elif _is_status_tool(name):
                            # A successful call can still report a status in its JSON fields.
                            sig = status_signal(body.strip())
                            if sig:
                                add("signal", sig + ": " + _first_line(body), tool=name)
                    elif b.get("type") == "text":
                        text = REMINDER_RX.sub(" ", bound(b.get("text")))
                        if text.strip():
                            add("user", text, correction=is_correction(text))
            else:
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        name = str(b.get("name") or "?")
                        inp = b.get("input")
                        if name.startswith("mcp__pyrevit__"):
                            pyrevit_calls += 1
                        elif _is_rhino_tool(name):
                            rhino_calls += 1
                        if name == "Skill" and isinstance(inp, dict):
                            sk = skill_name(inp.get("skill"))
                            if sk and sk not in NOT_ARCHI_MAGIC_USE:
                                skills.add(sk)
                        hosts.update(tool_hosts(name, inp))
                        add("tool", _input_summary(inp), tool=name)
                    elif b.get("type") == "text" and str(b.get("text") or "").strip():
                        add("said", b.get("text"))
    return {"events": events, "pyrevit_calls": pyrevit_calls, "rhino_calls": rhino_calls, "skills": skills,
            "hosts": hosts | skill_hosts(skills), "bad_lines": bad_lines}


def find_sessions(projects: str, since: dt.datetime) -> Dict[str, Any]:
    """Group the transcripts changed after `since` by session (main file plus subagents)."""
    since_ts = since.timestamp()
    groups: Dict[str, Dict[str, Any]] = {}
    scouts = 0
    skipped: Dict[str, int] = {}
    mains: List[str] = []
    subs: List[str] = []
    for proj in _list_dirs(projects, skipped):
        pdir = os.path.join(projects, proj)
        mains.extend(os.path.join(pdir, n) for n in _list_jsonl(pdir, skipped))
        for sess in _list_dirs(pdir, skipped):
            sdir = os.path.join(pdir, sess, "subagents")
            if os.path.isdir(long_path(sdir)):
                subs.extend(os.path.join(sdir, n) for n in _list_jsonl(sdir, skipped))
    for path in mains + subs:
        try:
            mtime = os.path.getmtime(long_path(path))
        except OSError as exc:
            _count(skipped, exc)
            continue
        if mtime <= since_ts:
            continue
        is_sub = os.path.basename(os.path.dirname(path)) == "subagents"
        if is_sub:
            session_dir = os.path.dirname(os.path.dirname(path))
            key = session_dir
            if is_scout_transcript(path):
                scouts += 1
                continue
        else:
            key = path[: -len(".jsonl")]
        g = groups.setdefault(key, {"id": os.path.basename(key), "main": None, "subagents": [], "mtime": 0.0})
        if is_sub:
            g["subagents"].append(path)
        else:
            g["main"] = path
        g["mtime"] = max(g["mtime"], mtime)
    # A subagent whose main file did not change still belongs to its session.
    for key, g in groups.items():
        if g["main"] is None and os.path.isfile(long_path(key + ".jsonl")):
            g["main"] = key + ".jsonl"
        g["subagents"].sort()
    return {"sessions": sorted(groups.values(), key=lambda s: s["mtime"], reverse=True), "scouts_skipped": scouts,
            "skipped": skipped}


DEFAULT_MAX_SESSIONS = 10


def build_digest(projects: str, since: dt.datetime, max_sessions: Optional[int] = None, max_events: int = 400,
                 text_chars: int = 160, include_all: bool = False) -> str:
    """Build the digest text.

    max_sessions None: 10 sessions by default, all sessions with include_all.
    max_sessions 0 or less: no limit. Any other number: that many newest sessions.
    """
    if max_sessions is None:
        max_sessions = 0 if include_all else DEFAULT_MAX_SESSIONS
    found = find_sessions(projects, since)
    since_txt = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    skipped: Dict[str, int] = dict(found["skipped"])
    selected = []
    without = 0
    for s in found["sessions"]:
        files = ([("main", s["main"])] if s["main"] else []) + [
            ("sub%d" % (i + 1), p) for i, p in enumerate(s["subagents"])]
        reads = []
        for tag, path in files:
            try:
                reads.append((tag, path, read_events(path, since, text_chars)))
            except OSError as exc:
                _count(skipped, exc)
                reads.append((tag, path, {"events": [], "pyrevit_calls": 0, "rhino_calls": 0, "skills": set(),
                                    "hosts": set(), "bad_lines": -1}))
        calls = sum(r["pyrevit_calls"] for _t, _p, r in reads)
        rhino = sum(r["rhino_calls"] for _t, _p, r in reads)
        skills = sorted(set().union(*[r["skills"] for _t, _p, r in reads])) if reads else []
        found_hosts = set().union(*[r["hosts"] for _t, _p, r in reads]) if reads else set()
        hosts = [h for h in HOSTS if h in found_hosts]
        if calls or rhino or skills or hosts or include_all:
            selected.append((s, reads, calls, rhino, skills, hosts))
        else:
            without += 1
    total = len(found["sessions"])
    lines = []
    if not selected:
        lines.append("DIGEST since %s: no session used archi-magic or an architect host tool "
                     "(%d changed session(s), %d scout transcript(s) skipped). Nothing to read." % (since_txt, total, found["scouts_skipped"]))
        if skipped:
            lines.append(skipped_line(skipped))
        return "\n".join(lines) + "\n"
    shown = selected[:max_sessions] if max_sessions > 0 else selected
    with_tools = sum(1 for item in selected if item[2] or item[3] or item[4])
    lines.append("DIGEST since %s: %d of %d changed session(s) %s; showing %d; %d scout transcript(s) skipped; "
                 "%d without archi-magic use; %d with pyRevit, Rhino or am-* use" % (
                     since_txt, len(selected), total, "listed (--all)" if include_all else "used archi-magic or a host tool",
                     len(shown), found["scouts_skipped"], without, with_tools))
    lines.append("Columns: time (UTC), transcript, kind, tool, text. ERROR = failed tool call; "
                 "[correction?] = user text that may correct the agent.")
    if skipped:
        lines.append(skipped_line(skipped))
    for n, (s, reads, calls, rhino, skills, hosts) in enumerate(shown, 1):
        use = "pyRevit calls %d; skills %s; Rhino calls %d; hosts %s" % (
            calls, ", ".join(skills) if skills else "none", rhino, ", ".join(hosts) if hosts else "none")
        lines.append("")
        lines.append("== session %d/%d  id %s  %d subagent(s)  use: %s" % (n, len(shown), s["id"][:8], len(s["subagents"]), use))
        merged = []
        for tag, path, r in reads:
            note = ""
            if r["bad_lines"] > 0:
                note = "  (%d unreadable line(s))" % r["bad_lines"]
            elif r["bad_lines"] < 0:
                note = "  (could not read)"
            lines.append("   %s: %s%s" % (tag, path, note))
            merged.extend((ev["time"], tag, ev) for ev in r["events"])
        merged.sort(key=lambda item: item[0])
        for when, tag, ev in merged[:max_events]:
            parts = [when.strftime("%m-%d %H:%M:%S"), tag, "ERROR" if ev["error"] else ev["kind"]]
            if ev["tool"]:
                parts.append(ev["tool"])
            if ev["correction"]:
                parts.append("[correction?]")
            if ev["text"]:
                parts.append(ev["text"])
            lines.append(" ".join(parts))
        if len(merged) > max_events:
            lines.append("... %d more event(s) not shown (raise --max-events)" % (len(merged) - max_events))
    if len(selected) > len(shown):
        lines.append("")
        lines.append("... %d older session(s) not shown (raise --max-sessions)" % (len(selected) - len(shown)))
    return "\n".join(lines) + "\n"


def default_projects_dir() -> str:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "projects")


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="One line per transcript event after a UTC time.")
    ap.add_argument("--since", help="UTC time (ISO 8601). Default: 2 hours ago.")
    ap.add_argument("--projects", default=default_projects_dir(), help="Claude Code projects folder")
    ap.add_argument("--max-sessions", type=int, default=None,
                    help="most sessions to show (0 = no limit). Default: 10, or no limit with --all")
    ap.add_argument("--max-events", type=int, default=400, help="per session")
    ap.add_argument("--text-chars", type=int, default=160)
    ap.add_argument("--all", action="store_true", help="list and show every changed session (all architect work), not only tagged ones; no session limit")
    ap.add_argument("--out", help="also write the digest to this UTF-8 file")
    args = ap.parse_args(argv)
    try:
        since = parse_utc(args.since) if args.since else dt.datetime.now(UTC) - dt.timedelta(hours=2)
    except ValueError as exc:
        sys.stdout.write("DIGEST ERROR: %s\n" % exc)
        return 2
    if not os.path.isdir(long_path(args.projects)):
        sys.stdout.write("DIGEST ERROR: no projects folder at %s\n" % args.projects)
        return 2
    text = build_digest(args.projects, since, args.max_sessions, args.max_events, args.text_chars, args.all)
    sys.stdout.write(text)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
