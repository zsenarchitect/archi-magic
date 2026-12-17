# -*- coding: utf-8 -*-
"""Bulk distill helper for past session transcripts (issue #431).

It prepares the work for worker agents and merges their results. It does not
write the decision store. `merge` reads all store files (read only): it drops
candidates that the store already holds, and it lists candidates that are close
to an old active record (consolidate, do not duplicate).

Commands:
  plan    read the transcripts, write one text extract for each session,
          group the extracts into batches, write plan.json
  status  tell which batch outputs are DONE, INVALID or PENDING
          (exit 0 when all are DONE, 3 otherwise)
  merge   read the DONE outputs, check each candidate with decisions.py,
          drop duplicates and candidates that the store holds,
          write candidates.json with these lists:
            candidates          the new candidates
            invalid             candidates that failed the checks
            similar_existing    candidates that are close to old active records
                                of ANY store file (office and every project):
                                {candidate, rule, old: [{id, score, suggest, ...}]}
            similar_candidates  pairs of candidates of this run that are close
                                to each other: {candidates: [i, j], score}
          The indexes point into `candidates`.

Work folder layout:
  extracts/<folder>_<sid8>.txt   one extract for each session
  batches/batch-<NN>.lst         one extract path on each line
  out-<NN>.json                  written by the worker of batch NN
  plan.json, candidates.json

The extracts hold the words of the user. They stay on this computer. Never
post them.

Standard library only. UTF-8 output.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import decisions  # noqa: E402
import transcript_digest as td  # noqa: E402

MSG_CAP = 2500
ANSWER_CAP = 1500
COMPACTION_CAP = 3000
ANSWER_MARKS = ("questions have been answered", "User has answered")
SKIP_PREFIXES = ("<command-", "Caveat:")
SKIP_CONTAINS = ("<local-command", "<task-notification>")
CUT_MARK = "[... middle cut ...]"


def _out(text: str) -> None:
    data = (text + "\n").encode("utf-8", errors="replace")
    buf = getattr(sys.stdout, "buffer", None)
    if buf is not None:
        buf.write(data)
        buf.flush()
    else:
        sys.stdout.write(text + "\n")


# ---------------------------------------------------------------- extract

def _block_texts(content: Any, kind: str) -> List[str]:
    """Texts of the blocks of one kind ('text' or 'tool_result')."""
    out: List[str] = []
    if not isinstance(content, list):
        return out
    for b in content:
        if not isinstance(b, dict) or b.get("type") != kind:
            continue
        if kind == "text":
            out.append(str(b.get("text") or ""))
        else:
            inner = b.get("content")
            if isinstance(inner, str):
                out.append(inner)
            elif isinstance(inner, list):
                out.append("\n".join(str(x.get("text") or "") for x in inner
                                     if isinstance(x, dict)))
    return out


def message_lines(rec: Dict[str, Any]) -> List[str]:
    """Extract lines (without time stamp) of one user event."""
    content = (rec.get("message") or {}).get("content")
    texts: List[str] = []
    if isinstance(content, str):
        texts.append(content)
    else:
        texts.extend(_block_texts(content, "text"))
    out: List[str] = []
    for text in texts:
        text = text.strip()
        if not text:
            continue
        if text.startswith(SKIP_PREFIXES) or any(m in text for m in SKIP_CONTAINS):
            continue
        if "This session is being continued" in text:
            out.append("[COMPACTION SUMMARY] " + text[:COMPACTION_CAP])
        else:
            out.append(text[:MSG_CAP])
    for text in _block_texts(content, "tool_result"):
        if any(m in text for m in ANSWER_MARKS):
            out.append("[ANSWER] " + text.strip()[:ANSWER_CAP])
    return out


def extract_session(path: str) -> Optional[Dict[str, Any]]:
    """Read one transcript. Return None when it cannot be read."""
    first = last = None
    title = ""
    lines: List[str] = []
    n_user = 0
    try:
        with io.open(td.long_path(path), "r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                ts = rec.get("timestamp")
                if isinstance(ts, str) and ts:
                    first = first or ts
                    last = ts
                kind = rec.get("type")
                if kind == "summary" and rec.get("summary"):
                    title = str(rec["summary"])
                elif kind == "custom-title" and rec.get("customTitle"):
                    title = str(rec["customTitle"])
                if kind != "user" or rec.get("isMeta") or rec.get("isSidechain"):
                    continue
                stamp = (ts or "")[:16] if isinstance(ts, str) else ""
                for text in message_lines(rec):
                    lines.append("[%s] %s" % (stamp, td.redact(text)))
                    n_user += 1
    except OSError:
        return None
    return {"first": first, "last": last, "title": title.strip(),
            "lines": lines, "messages": n_user}


def cut_body(body: str, max_chars: int) -> str:
    if len(body) <= max_chars:
        return body
    half = max_chars // 2
    return body[:half] + "\n" + CUT_MARK + "\n" + body[-half:]


def render(sid: str, folder: str, info: Dict[str, Any], max_chars: int) -> str:
    body = cut_body("\n".join(info["lines"]), max_chars)
    head = [
        "SESSION: " + sid,
        "PROJECT: " + folder,
        "TITLE: " + (info["title"] or "(none)"),
        "FROM: %s  TO: %s" % (info["first"] or "?", info["last"] or "?"),
        "USER_MESSAGES: %d" % info["messages"],
        "",
    ]
    return "\n".join(head) + body + "\n"


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-")
    return s[:60].strip("-") or "project"


def _day(stamp: Optional[str]) -> str:
    return (stamp or "")[:10]


# ---------------------------------------------------------------- plan

def _list_sessions(projects: str, skipped: Dict[str, int]) -> List[Dict[str, str]]:
    """Top-level transcripts: <projects>/<folder>/<id>.jsonl."""
    out = []
    for folder in td._list_dirs(projects, skipped):
        fpath = os.path.join(projects, folder)
        for name in td._list_jsonl(fpath, skipped):
            out.append({"folder": folder, "id": name[:-len(".jsonl")],
                        "path": os.path.join(fpath, name)})
    return out


def _clear(folder: str, pattern: str) -> None:
    for p in glob.glob(os.path.join(folder, pattern)):
        try:
            os.remove(p)
        except OSError:
            pass


def make_batches(items: List[Dict[str, Any]], batch_chars: int) -> List[List[Dict[str, Any]]]:
    batches: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    size = 0
    for it in items:
        if cur and size + it["chars"] > batch_chars:
            batches.append(cur)
            cur, size = [], 0
        cur.append(it)
        size += it["chars"]
    if cur:
        batches.append(cur)
    return batches


def cmd_plan(args: argparse.Namespace) -> int:
    projects = args.projects or td.default_projects_dir()
    if not os.path.isdir(td.long_path(projects)):
        _out("ERROR: projects folder not found: " + projects)
        return 2
    since = args.since or ""
    if since and not re.match(r"^\d{4}-\d{2}-\d{2}$", since):
        _out("ERROR: --since must be YYYY-MM-DD")
        return 2
    skip_ids = set(args.skip or [])
    out = os.path.abspath(args.out)
    ex_dir = os.path.join(out, "extracts")
    b_dir = os.path.join(out, "batches")
    for d in (ex_dir, b_dir):
        os.makedirs(td.long_path(d), exist_ok=True)
    _clear(ex_dir, "*.txt")
    _clear(b_dir, "batch-*.lst")

    unreadable: Dict[str, int] = {}
    reasons: Dict[str, int] = {}

    def skip(why: str) -> None:
        reasons[why] = reasons.get(why, 0) + 1

    items: List[Dict[str, Any]] = []
    for s in _list_sessions(projects, unreadable):
        if s["id"] in skip_ids:
            skip("listed in --skip")
            continue
        if td.is_scout_transcript(s["path"]):
            skip("scout transcript")
            continue
        info = extract_session(s["path"])
        if info is None:
            skip("could not be read")
            continue
        if since and _day(info["last"]) and _day(info["last"]) < since:
            skip("older than --since")
            continue
        if not info["lines"]:
            skip("no user messages")
            continue
        text = render(s["id"], s["folder"], info, args.max_chars)
        name = "%s_%s.txt" % (_slug(s["folder"]), s["id"][:8])
        path = os.path.join(ex_dir, name)
        with io.open(td.long_path(path), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        items.append({"id": s["id"], "folder": s["folder"], "title": info["title"],
                      "first": info["first"], "last": info["last"],
                      "chars": len(text), "file": path})
    items.sort(key=lambda i: (i["folder"], i["first"] or "", i["id"]))
    batches = make_batches(items, args.batch_chars)
    plan_batches = []
    for n, group in enumerate(batches, 1):
        label = "%02d" % n
        lst = os.path.join(b_dir, "batch-%s.lst" % label)
        with io.open(lst, "w", encoding="utf-8", newline="\n") as fh:
            for it in group:
                it["batch"] = label
                fh.write(it["file"] + "\n")
        plan_batches.append({"batch": label, "list": lst, "output": os.path.join(out, "out-%s.json" % label),
                             "sessions": len(group), "chars": sum(i["chars"] for i in group)})
    plan = {"projects": projects, "since": since or None, "max_chars": args.max_chars,
            "batch_chars": args.batch_chars, "sessions": items, "batches": plan_batches,
            "skipped": reasons}
    with io.open(os.path.join(out, "plan.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=2)
    total = sum(i["chars"] for i in items)
    _out("Sessions: %d" % len(items))
    nskip = sum(reasons.values())
    _out("Skipped: %d%s" % (nskip, (" (" + ", ".join("%d %s" % (n, r) for r, n in sorted(reasons.items())) + ")") if nskip else ""))
    if unreadable:
        _out(td.skipped_line(unreadable))
    _out("Total chars: %d (about %d tokens)" % (total, total // 4))
    _out("Batches: %d" % len(plan_batches))
    for b in plan_batches:
        _out("  batch %s: %d session(s), %d chars" % (b["batch"], b["sessions"], b["chars"]))
    if glob.glob(os.path.join(out, "out-*.json")):
        _out("NOTE: out-*.json files exist. They were kept. If the batches changed, check them with `status`.")
    _out("Work folder: " + out)
    return 0


# ---------------------------------------------------------------- status

def _load_plan(out: str) -> Dict[str, Any]:
    path = os.path.join(out, "plan.json")
    try:
        with io.open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise SystemExit("ERROR: cannot read plan.json in the work folder (%s). Run `plan` first." % type(exc).__name__)


def read_output(path: str):
    """Return (state, detail, data). State is DONE, INVALID or PENDING."""
    if not os.path.isfile(td.long_path(path)):
        return "PENDING", "no output file yet", None
    try:
        with io.open(td.long_path(path), "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except ValueError as exc:
        return "INVALID", "not valid JSON (%s)" % str(exc)[:80], None
    except OSError as exc:
        return "INVALID", "cannot read the file (%s)" % type(exc).__name__, None
    if not isinstance(data, list):
        return "INVALID", "JSON is %s, not an array" % type(data).__name__, None
    return "DONE", "%d candidate(s)" % len(data), data


def cmd_status(args: argparse.Namespace) -> int:
    out = os.path.abspath(args.out)
    plan = _load_plan(out)
    pending = 0
    for b in plan.get("batches", []):
        state, detail, _ = read_output(b["output"])
        if state != "DONE":
            pending += 1
        _out("batch %s: %s - %s" % (b["batch"], state, detail))
    _out("Not done: %d of %d" % (pending, len(plan.get("batches", []))))
    return 0 if pending == 0 else 3


# ---------------------------------------------------------------- merge

def norm(rec: Dict[str, Any]) -> tuple:
    def n(v: Any) -> str:
        return re.sub(r"\s+", " ", str(v or "").lower()).strip()
    return (n(rec.get("scope")), n(rec.get("project")), n(rec.get("rule")))


def find_similar_lists(cands: List[Dict[str, Any]], old_active: List[Dict[str, Any]]):
    """Near-duplicates by meaning, not by wording only (see decisions.find_similar).

    Returns (similar_existing, similar_candidates). The first holds one entry
    for each candidate that is close to old active records of any store file.
    The second holds each pair of candidates that are close to each other.
    """
    existing: List[Dict[str, Any]] = []
    for i, c in enumerate(cands):
        hits = decisions.find_similar(c.get("rule"), c.get("trigger"), old_active)
        if hits:
            existing.append({"candidate": i, "rule": c.get("rule"), "old": hits})
    pairs: List[Dict[str, Any]] = []
    for i, c in enumerate(cands):
        for j in range(i + 1, len(cands)):
            score, _hint = decisions.similarity(c.get("rule"), c.get("trigger"),
                                                cands[j].get("rule"), cands[j].get("trigger"))
            if score >= decisions.SIMILAR_MIN:
                pairs.append({"candidates": [i, j], "score": round(score, 2)})
    return existing, pairs


def cmd_merge(args: argparse.Namespace) -> int:
    out = os.path.abspath(args.out)
    plan = _load_plan(out)
    store = args.store or decisions.store_dir()
    existing = set()
    old_active: List[Dict[str, Any]] = []
    for path in decisions.all_files(store):
        try:
            recs = decisions.load(path)
        except decisions.DecisionError:
            continue
        for r in recs:
            if isinstance(r, dict) and r.get("status") == "active":
                existing.add(norm(r))
                old_active.append(r)
    seen = set()
    cands: List[Dict[str, Any]] = []
    invalid: List[Dict[str, Any]] = []
    dup = ex = 0
    for b in plan.get("batches", []):
        state, _detail, data = read_output(b["output"])
        if state != "DONE":
            continue
        for i, c in enumerate(data):
            if not isinstance(c, dict):
                invalid.append({"batch": b["batch"], "index": i, "error": "candidate is not an object", "candidate": c})
                continue
            try:
                decisions.make_record(
                    c.get("scope"), c.get("rule"), c.get("trigger"), c.get("evidence"),
                    c.get("confidence"), keys=c.get("keys"), project=c.get("project"),
                    clause=c.get("clause"))
            except Exception as exc:  # bad worker output must not crash the merge
                invalid.append({"batch": b["batch"], "index": i, "error": str(exc), "candidate": c})
                continue
            key = norm(c)
            if key in seen:
                dup += 1
                continue
            seen.add(key)
            if key in existing:
                ex += 1
                continue
            item = dict(c)
            item["batch"] = b["batch"]
            cands.append(item)
    similar_existing, similar_candidates = find_similar_lists(cands, old_active)
    result = {"candidates": cands, "invalid": invalid,
              "dropped_duplicates": dup, "dropped_existing": ex,
              "similar_existing": similar_existing,
              "similar_candidates": similar_candidates}
    with io.open(os.path.join(out, "candidates.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    by: Dict[str, int] = {}
    for c in cands:
        by[c["scope"]] = by.get(c["scope"], 0) + 1
    _out("Candidates: %d" % len(cands))
    for scope in decisions.SCOPES:
        if scope in by:
            _out("  %s: %d" % (scope, by[scope]))
    _out("Invalid: %d" % len(invalid))
    _out("Dropped duplicates: %d" % dup)
    _out("Dropped existing: %d" % ex)
    _out("Similar to old records: %d" % len(similar_existing))
    _out("Similar candidates: %d" % len(similar_candidates))
    _out("Written: " + os.path.join(out, "candidates.json"))
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="distill_sessions.py",
                                description="Prepare and merge a bulk distill of past sessions.")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    pl = sub.add_parser("plan", help="extract sessions and group them into batches")
    pl.add_argument("--out", required=True)
    pl.add_argument("--projects")
    pl.add_argument("--since", help="YYYY-MM-DD: skip sessions that ended before this day")
    pl.add_argument("--skip", nargs="*", default=[], help="session ids to skip")
    pl.add_argument("--max-chars", type=int, default=60000)
    pl.add_argument("--batch-chars", type=int, default=150000)
    st = sub.add_parser("status", help="DONE, INVALID or PENDING for each batch")
    st.add_argument("--out", required=True)
    mg = sub.add_parser("merge", help="merge the DONE outputs into candidates.json")
    mg.add_argument("--out", required=True)
    mg.add_argument("--store", help="decisions folder (read only)")
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code not in (0, None) else 0
    if args.cmd == "plan" and (args.max_chars < 1000 or args.batch_chars < 1000):
        _out("ERROR: --max-chars and --batch-chars must be 1000 or more")
        return 2
    try:
        return {"plan": cmd_plan, "status": cmd_status, "merge": cmd_merge}[args.cmd](args)
    except SystemExit as exc:
        if isinstance(exc.code, str):
            _out(exc.code)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
