# -*- coding: utf-8 -*-
"""Local run log for am-safe-change (provenance of agent changes).

Runs on the host with CPython 3 and the standard library only. It does not run
in Revit. It never writes into a model or a repository.

    python run_log.py append --model "<title>" --transaction "Agent: <title>" \
        --skill am-safe-change --recipe sheet-renumber \
        --created 101,102 --changed 7,8 --deleted 9 \
        --view "Legend A" --sheet "Sheet 1" --agent-text code_text \
        --unique-ids unique-ids.json
    python run_log.py find "<transaction name, element id or text>"

append writes one JSON line to <root>/<yyyy-mm>.jsonl. The default root is
%LOCALAPPDATA%\\archi-magic\\runs (a durable folder, not a temp folder).
find searches all month files, newest first.

The log is local only. It can hold model names. Do not quote it in an issue or
a pull request.

--unique-ids stores the UniqueId of each created or changed element (a file
from read_values_by_id.py with "with_unique_ids": true, or a plain
{"<id>": "<UniqueId>"} map). Sync with Central can give new elements new ids;
the UniqueId stays (issue #449). At most MAX_IDS pairs are stored; the count
stays exact.

Agent-text kinds (--agent-text, repeatable): code_text, standard_text,
rule_text, or another short lower-case word.

Exit codes: 0 ok (find: at least one match), 1 find without a match, 2 bad input.
"""
import argparse
import datetime
import io
import json
import os
import re
import sys

MAX_LINE_BYTES = 64 * 1024         # find skips longer lines
MAX_FILE_BYTES = 50 * 1024 * 1024  # find reads at most this much per file
MAX_FILES = 60                     # month files scanned by find
MAX_IDS = 200                      # ids stored per list (the count stays exact)
MAX_NAMES = 50
MAX_TEXT = 200
DEFAULT_LIMIT = 20
HARD_LIMIT = 200
FLAG_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
FILE_RE = re.compile(r"^\d{4}-\d{2}\.jsonl$")
ID_LISTS = ("created", "changed", "deleted")


def default_root():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "archi-magic", "runs")


def _clip(text):
    text = " ".join(str(text).split())
    return text[:MAX_TEXT]


def _parse_ids(values):
    ids = []
    for value in values or []:
        for part in re.split(r"[,\s]+", str(value).strip()):
            if not part:
                continue
            if not re.match(r"^-?\d+$", part):
                raise ValueError("not an element id: %r" % part)
            ids.append(int(part))
    return ids


def _id_entry(ids):
    seen = []
    known = set()
    for i in ids:
        if i not in known:
            known.add(i)
            seen.append(i)
    entry = {"count": len(seen), "ids": seen[:MAX_IDS]}
    if len(seen) > MAX_IDS:
        entry["ids_truncated"] = True
    return entry


def _load_unique_ids(path):
    """The {"<id>": "<UniqueId>"} map from a --unique-ids file (issue #449).

    Accepts a plain map, or JSON with a top-level "unique_ids" map, also inside
    a run envelope ("result", as an object or a JSON string).
    """
    try:
        with io.open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read --unique-ids file %s: %s" % (path, exc))
    for _ in range(4):
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                break
        if not isinstance(data, dict):
            break
        if isinstance(data.get("unique_ids"), dict):
            data = data["unique_ids"]
            break
        if "result" in data:
            data = data["result"]
            continue
        break
    if not isinstance(data, dict) or not data:
        raise ValueError("the --unique-ids file holds no {\"<id>\": \"<UniqueId>\"} map")
    out = {}
    for key, value in data.items():
        if not re.match(r"^-?\d+$", str(key)) or not isinstance(value, str) or not value:
            raise ValueError("bad --unique-ids entry: %r" % (key,))
        out[str(int(key))] = value
    return out


def _unique_id_entry(mapping):
    keys = sorted(mapping, key=lambda k: int(k))
    entry = {"count": len(keys), "map": dict((k, mapping[k]) for k in keys[:MAX_IDS])}
    if len(keys) > MAX_IDS:
        entry["map_truncated"] = True
    return entry


def _parse_time(value):
    if not value:
        return datetime.datetime.now(datetime.timezone.utc)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


def build_record(args, when):
    flags = []
    for flag in args.agent_text or []:
        for part in str(flag).split(","):
            part = part.strip().lower()
            if not part:
                continue
            if not FLAG_RE.match(part):
                raise ValueError("bad agent-text kind: %r" % part)
            if part not in flags:
                flags.append(part)
    record = {
        "time": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": _clip(args.model),
        "transaction": _clip(args.transaction),
        "skill": _clip(args.skill),
        "recipe": _clip(args.recipe or ""),
        "views": [_clip(v) for v in (args.view or [])][:MAX_NAMES],
        "sheets": [_clip(v) for v in (args.sheet or [])][:MAX_NAMES],
        "agent_text": flags,
    }
    for name in ID_LISTS:
        record[name] = _id_entry(_parse_ids(getattr(args, name)))
    if getattr(args, "unique_ids", None):
        record["unique_ids"] = _unique_id_entry(_load_unique_ids(args.unique_ids))
    if args.note:
        record["note"] = _clip(args.note)
    return record


def log_path(root, when):
    return os.path.join(root, when.strftime("%Y-%m") + ".jsonl")


def append_record(root, record, when):
    os.makedirs(root, exist_ok=True)
    path = log_path(root, when)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    with io.open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
    return path


def _iter_lines(path):
    """Yield decoded lines up to MAX_LINE_BYTES. Skip longer lines."""
    read = 0
    with open(path, "rb") as handle:
        while read < MAX_FILE_BYTES:
            chunk = handle.readline(MAX_LINE_BYTES + 1)
            if not chunk:
                return
            read += len(chunk)
            if len(chunk) > MAX_LINE_BYTES and not chunk.endswith(b"\n"):
                # Too long: drop the rest of this line.
                while True:
                    rest = handle.readline(MAX_LINE_BYTES)
                    read += len(rest)
                    if not rest or rest.endswith(b"\n") or read >= MAX_FILE_BYTES:
                        break
                continue
            try:
                yield chunk.decode("utf-8")
            except UnicodeDecodeError:
                continue


def _month_files(root):
    if not os.path.isdir(root):
        return []
    names = sorted((n for n in os.listdir(root) if FILE_RE.match(n)), reverse=True)
    return [os.path.join(root, n) for n in names[:MAX_FILES]]


def _matches(record, query, element_id, transaction):
    if transaction is not None:
        if transaction.lower() not in str(record.get("transaction", "")).lower():
            return False
    if element_id is not None:
        found = False
        for name in ID_LISTS:
            entry = record.get(name)
            if isinstance(entry, dict) and element_id in (entry.get("ids") or []):
                found = True
        if not found:
            return False
    if query:
        hay = json.dumps(record, ensure_ascii=False).lower()
        if query.lower() not in hay:
            return False
    return True


def find_records(root, query=None, element_id=None, transaction=None,
                 limit=DEFAULT_LIMIT):
    limit = max(1, min(int(limit), HARD_LIMIT))
    found = []
    for path in _month_files(root):
        for line in _iter_lines(path):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            if _matches(record, query, element_id, transaction):
                found.append(record)
        # Month files go newest first, so an older file cannot add a newer
        # record once a full page exists.
        if len(found) >= limit:
            break
    found.sort(key=lambda r: str(r.get("time", "")), reverse=True)
    return found[:limit]


def format_record(record):
    def count(name):
        entry = record.get(name)
        return entry.get("count", 0) if isinstance(entry, dict) else 0

    skill = str(record.get("skill", ""))
    if record.get("recipe"):
        skill = "%s/%s" % (skill, record.get("recipe"))
    parts = [
        str(record.get("time", "?")),
        str(record.get("transaction", "")),
        skill,
        "model: %s" % record.get("model", ""),
        "created %d, changed %d, deleted %d" % (
            count("created"), count("changed"), count("deleted")),
    ]
    names = list(record.get("sheets") or []) + list(record.get("views") or [])
    if names:
        parts.append("views/sheets: " + "; ".join(str(n) for n in names[:8]))
    flags = record.get("agent_text") or []
    if flags:
        parts.append("AGENT-WRITTEN TEXT: " + ", ".join(str(f) for f in flags))
    for name in ID_LISTS:
        entry = record.get(name)
        if isinstance(entry, dict) and entry.get("ids"):
            parts.append("%s ids: %s" % (
                name, ",".join(str(i) for i in entry["ids"][:20])))
    return " | ".join(parts)


def cmd_append(args):
    try:
        when = _parse_time(args.time)
        record = build_record(args, when)
    except ValueError as exc:
        sys.stderr.write("run_log: %s\n" % exc)
        return 2
    root = args.root or default_root()
    try:
        path = append_record(root, record, when)
    except OSError as exc:
        sys.stderr.write("run_log: cannot write the log: %s\n" % exc)
        return 2
    print("Run log: %s" % path)
    if record["agent_text"]:
        print("This text was written by the agent. A person must check it before issue.")
    return 0


def cmd_find(args):
    element_id = args.id
    query = args.query
    if element_id is None and query and not args.text_only \
            and re.match(r"^\d{4,}$", query.strip()):
        element_id = int(query.strip())
        query = None
    root = args.root or default_root()
    records = find_records(root, query=query, element_id=element_id,
                           transaction=args.transaction, limit=args.limit)
    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        for record in records:
            print(format_record(record))
        print("%d run(s) found in %s" % (len(records), root))
    return 0 if records else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local run log for am-safe-change.")
    sub = parser.add_subparsers(dest="cmd")
    sub.required = True

    ap = sub.add_parser("append", help="write one run line")
    ap.add_argument("--root", help="log folder (default: %%LOCALAPPDATA%%\\archi-magic\\runs)")
    ap.add_argument("--time", help="UTC time, ISO 8601 (default: now). For tests.")
    ap.add_argument("--model", required=True, help="model title as Revit gives it")
    ap.add_argument("--transaction", required=True, help="transaction or undo name")
    ap.add_argument("--skill", default="am-safe-change")
    ap.add_argument("--recipe", default="")
    ap.add_argument("--created", action="append", help="element ids, comma separated")
    ap.add_argument("--changed", action="append", help="element ids, comma separated")
    ap.add_argument("--deleted", action="append", help="element ids, comma separated")
    ap.add_argument("--view", action="append", help="view name touched (repeatable)")
    ap.add_argument("--sheet", action="append", help="sheet name touched (repeatable)")
    ap.add_argument("--agent-text", action="append",
                    help="kind of text the agent wrote, for example code_text or standard_text")
    ap.add_argument("--note", help="short free note")
    ap.add_argument("--unique-ids",
                    help="JSON file with the UniqueIds of the created and changed elements")
    ap.set_defaults(func=cmd_append)

    fp = sub.add_parser("find", help="search the log, newest first")
    fp.add_argument("query", nargs="?", help="text, or an element id of 4 or more digits")
    fp.add_argument("--root", help="log folder")
    fp.add_argument("--id", type=int, help="element id in created, changed or deleted")
    fp.add_argument("--transaction", help="part of the transaction name")
    fp.add_argument("--text-only", action="store_true",
                    help="treat a numeric query as text, not as an element id")
    fp.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                    help="most results (default %d, cap %d)" % (DEFAULT_LIMIT, HARD_LIMIT))
    fp.add_argument("--json", action="store_true", help="print the records as JSON")
    fp.set_defaults(func=cmd_find)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
