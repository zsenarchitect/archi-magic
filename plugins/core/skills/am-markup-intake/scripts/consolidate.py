# -*- coding: utf-8 -*-
"""CONSOLIDATE step for am-markup-intake: records -> one action tracker.

    python consolidate.py <in.json> [<in.json> ...] --out tracker.json
                          [--model model-index.json] [--csv tracker.csv]
                          [--schedules tracker.schedules.json] [--quiet]

Inputs (each file, detected by "kind"):
  "markup-records"   {"kind": "markup-records", "records": [ ... ]}  (from the
                     extraction subagents; a bare list of records also works)
  "pdf-annotations"  output of pdf_annots.py. Each annotation becomes a record
                     with its verbatim text. The sheet comes from a
                     "sheetMap" in a markup-records file, else from a single
                     sheetCandidate on that page.
--model: output of read_model_index.py (the agent run record, its "result",
  or the plain JSON). Adds a model check to each item and an "unmatched" list.

Writes tracker.json (kind "markup-tracker"), tracker.csv (UTF-8 with BOM) and
tracker.schedules.json (kind "schedules", for am-schedule-view render-table.ps1).
Default paths for --csv / --schedules sit next to --out.

Record fields (missing ones default to ""):
  id, sourceFile, page, sheet, location, markupType, text (VERBATIM, or
  "" for a drawn mark with no words), interpreted (marked as interpretation),
  kind (change|question|fyi), discipline, confidence (high|med|low), region
  {rect:[x0,y0,x1,y1] page fractions, desc}, author, date, target, value,
  matchesAnnotation (id of a pdf annotation the same mark already has),
  inReplyTo, textSource (annotation|visual).

Rules (deterministic; no text is ever rewritten):
  Dedupe   A record joins an earlier item when
           (a) it names it in matchesAnnotation, or
           (b) same source file + page and the regions overlap (>= 50 % of the
               smaller one) and the text is similar or one side has no text, or
           (c) same sheet, similar text (normalized, ratio >= 0.85), compatible
               location (no conflicting room/door/grid/detail tags), and - when
               both regions are on the same file page - the regions overlap.
           Text similarity uses a normalized copy (case, punctuation,
           abbreviations like Rm -> room). Every verbatim variant and every
           source is kept.
  Scope    "typ.", "this bay only", "typ. at level 3" set the scope of a note:
           every, one or group. "typical" in a reference to a drawing ("match
           typical detail") gives no scope. When a note has a scope, (b) and
           (c) need the other words to be equal, not only similar. Only (a)
           can join notes with different scopes. An item takes the scope of
           the first member that has one (fields scope, scopeWords).
  Replies  A record with inReplyTo attaches to its parent item as a reply.
  Kind     From the record; else "?" or verify/confirm/clarify/check/why -> question,
           FYI/note:/for info -> fyi, else change.
  Conflict Two items on the same sheet with compatible locations and similar
           text but different scopes, also from one author. Or two items there by
           different authors, and either the same "target" with a different "value", or
           (fallback) a shared subject word plus opposite verbs (add/remove,
           widen/keep, ...) or different dimension values.
  Priority high: conflict, or life-safety / code words; low: fyi; else medium.
  Next     question -> "Check in model (read-only)" when it names a room, door,
           window, grid, detail or sheet; else answer the reviewer; RFI for a
           non-architectural discipline; fyi -> no action; change -> am-safe-change
           (model element), drawing edit (notes, dimensions, details), or
           consultant (non-architectural discipline).
Pure CPython 3.6+, ASCII source.
"""
import argparse
import csv
import difflib
import functools
import glob
import io
import json
import os
import re
import sys

SIM = 0.85
OVERLAP = 0.5
CONF_RANK = {"high": 3, "med": 2, "medium": 2, "low": 1, "": 0}
PRIO_RANK = {"high": 0, "medium": 1, "low": 2}

ABBREV = [
    (r"\brm\b", "room"), (r"\brms\b", "rooms"), (r"\bw/o\b", "without"), (r"\bw/", "with "),
    (r"\btyp\b", "typical"), (r"\bdim\b", "dimension"), (r"\bdims\b", "dimensions"),
    (r"\bclg\b", "ceiling"), (r"\bflr\b", "floor"), (r"\bdr\b", "door"), (r"\bwdw\b", "window"),
    (r"\bcorr\b", "corridor"), (r"\bext\b", "exterior"), (r"\bint\b", "interior"),
    (r"\bmin\b", "minimum"), (r"\bmax\b", "maximum"), (r"\bpls\b", "please"),
    (r"\b&\b", "and"),
]
STOP = set("""the a an and or of to at in on for with by per from this that these those
is are be been it its as into onto all any each see note please typical revise verify
confirm check provide add delete remove keep clear unit""".split())
OPPOSITES = [
    ({"add", "provide", "install", "include"}, {"remove", "delete", "omit", "eliminate"}),
    ({"widen", "increase", "enlarge", "extend", "raise"},
     {"narrow", "decrease", "reduce", "shorten", "lower", "keep", "maintain", "retain"}),
    ({"relocate", "move", "shift"}, {"keep", "maintain", "retain"}),
]
LIFE_SAFETY = re.compile(r"\b(fire|egress|exit|rated|rating|sprinkler|extinguisher|ada|"
                         r"accessib\w*|code|life safety|smoke|structural|guard ?rail|handrail)\b", re.I)
DRAWING_WORDS = re.compile(r"\b(note|notes|dimension\w*|text|leader|keynote|tag|label|detail|"
                           r"callout|title|annotation|line ?weight|hatch|legend)\b", re.I)
MODEL_WORDS = re.compile(r"\b(door|window|wall|room|swing|ceiling|floor|stair|ramp|cabinet|"
                         r"casework|partition|column|corridor|furniture|fixture|roof|rename|renumber|"
                         r"sheet number|finish)\w*", re.I)
QUESTION_START = re.compile(r"^\s*(verify|confirm|clarify|check|why|can|could|should|is|are|do|does)\b", re.I)
FYI_START = re.compile(r"^\s*(fyi|note:|for info|for your information|info only)", re.I)

ENTITY_RES = [
    ("room", re.compile(r"\b(?:room|rm)\.?\s*#?\s*([A-Z]?\d{2,4}[A-Z]?)\b", re.I)),
    ("door", re.compile(r"\b(?:door|dr)\.?\s*#?\s*([A-Z]?\d{1,4}[A-Z]{0,3})\b", re.I)),
    ("window", re.compile(r"\b(?:window|wdw)\.?\s*#?\s*([A-Z]?\d{1,4}[A-Z]{0,2})\b", re.I)),
    ("grid", re.compile(r"\bgrid(?:\s*line)?s?\s+([A-Z]{1,2}(?:\.\d)?|\d{1,2}(?:\.\d)?)\b", re.I)),
    ("detail", re.compile(r"\b(\d{1,2})\s*/\s*([A-Z]{1,3}-?\d{2,4}(?:\.\d{1,2})?)\b", re.I)),
]
DIM_RE = re.compile(r"\d+\s*'\s*-?\s*\d+(?:\s*\d+/\d+)?\s*\"?|\d+(?:\.\d+)?\s*(?:mm|cm|m|in|ft|\")")

# Scope words. "typ." and "all" say every place, "only" says one place. A named place
# or an exception says a group. Each pattern must stay fast on a long run of spaces.
_TYP = r"(?<![\w-])(?<!not )(?<!not a )(?<!not an )(?:typical\b|typ\b\.?)"
# "match typ. detail": "typ." names a drawing only after a reference word and before a drawing
# name. Elsewhere it tells the scope: "typ. raise sill elevation".
_DRAWING_REF = re.compile(
    r"(?<![\w-])(?:match(?:es|ing)?|see|per|as|like|follow(?:s|ing)?|use|reference|ref\b\.?|to|with|from|in|on)\s+"
    r"(?:(?:the|a|an)\s+)?(?P<typ>typical\b|typ\b\.?)\s+(?:(?:(?!see(?![\w-]))[a-z/-]+|&)\s+){0,3}?"
    r"(?:detail|dtl|det|section|sect|sec|elevation|elev|drawing|dwg|plan|sheet(?!s?[\s-]*metal))s?\b", re.I)
_ALL = r"\b(?P<s0>all|every|each(?!\s+other\b))\b(?![\w-])(?!\s+times\b)"
_MARKER = re.compile(_TYP + "|" + _ALL, re.I)  # a named place counts only beside one of these
_NUMBER_ID = r"[A-Z]{0,2}\d{1,3}(?:\.\d{1,2})?[A-Z]?(?![\w'])"
_LETTER_ID = r"(?:[b-z]|(?-i:A))(?![\w'])"
_SEP = r"(?:\s*(?:,|&|-)|\s+(?:and|to|thru|through)\b)\s*"
# In a list of places, a number that a unit follows is a dimension ("floor 2, 3 in. min.").
_NO_UNIT = (r"(?!\.\d)(?![\"'%])(?!\s*(?:/|\d+\s*/|in\.|in\b(?!\s+(?:the|a|an|this|that)\b)|"
            r"inch(?:es)?\b|ft\b|feet\b|foot\b|mm\b|cm\b|m\b))")
_SIDE = r"(?:side|facade|fa\u00e7ade|elevation)"
_ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
             "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
_NAMED = "(?:%s)" % "|".join([
    # A list that starts with a number goes on with numbers only: "level 3, A new sill".
    r"\b(?:levels?|lvls?\b\.?|floors?|grids?(?:[\s-]*lines?)?)(?:\s+|\s*(?=\d))(?:" +
    _NUMBER_ID + r"(?:" + _SEP + _NUMBER_ID + _NO_UNIT + r")*|" + _LETTER_ID +
    r"(?:" + _SEP + r"(?:" + _NUMBER_ID + "|" + _LETTER_ID + r")" + _NO_UNIT + r")*)",
    r"\bL\d{1,3}\b(?:" + _SEP + r"L?\d{1,3}\b" + _NO_UNIT + r")*",
    r"\b(?:(?:north|south)[\s-]?(?:east|west)|north|south|east|west|front|rear|back|left|right|"
    r"street|courtyard)\s+" + _SIDE + r"s?\b",
    r"\b(?:ground|basement|roof|top|mezzanine|\d{1,3}(?:st|nd|rd|th)|" + "|".join(_ORDINALS) + r")"
    r"\s+(?:floor|level)s?\b",
    r"\bthis\s+(?:level|floor|grid|" + _SIDE + r")\b"])
_AT = r"(?:\bat\b|\bon\b|\bfor\b|@)"
_ONE_NOUN = (r"(?P<noun>(?:bay|door|window|room|wall|unit|one|location|area|level|floor|side|"
             r"instance|elevation|opening|jamb|grid|sill|head|corner|column|mullion|panel|stair|"
             r"fixture)s?)")
_STOP_WORD = r"(?!(?:as|per|in|on|to|and|for|with|where|see|not|at|typ|typical|unless|except)\b)"
_WORD = _STOP_WORD + r"[\w-]+"
_PLURAL = (r"(?!(?:this|as|is|its|us|was|has|does|yes|thus|plus|unless|across|always|times|"
           r"perhaps|besides|towards|various|previous)\b)[a-z]*[a-rt-z]s")


def _rx(*patterns):
    return [re.compile(p, re.I) for p in patterns]


# An exception takes the rest of its clause. A comma goes on only before a number or a letter.
EXCEPT_RES = _rx(
    r"\b(?:every\s+other|all\s+but|except(?:ion\s+of)?|excluding|other\s+than)\b"
    r"(?:(?!\btyp)(?:[^.,;()\n\x00]|\.(?=\s*\d)|,(?=\s*(?:\d|[A-Z]\b))))*",
    # a negated place is an exception: "typ., not at level 3"
    r"\bnot\s+(?:(?:at|on|for)\b\s*|@\s*)?(?:(?:the|this)\s+)?" + _NAMED)
# "TYP OF 4" counts the places, so it is a group.
COUNT_RES = _rx(_TYP + r"\)?\s*of\s+(?P<count>\d+)\b" + _NO_UNIT,
                _TYP + r"\s*\(\s*(?P<count>\d+)\s*(?:(?:places?|locations?)\s*)?\)",
                _TYP + r"\s+(?P<count>\d+)\s+(?:places|locations)\b")
# "level 3 only". The "only" is looked for after each place, so a long list stays fast.
_PLACE_RX = re.compile(_NAMED, re.I)
_ONLY_AFTER = re.compile(r"\s+only\b", re.I)
_BEFORE_PLACE = re.compile(r"(?:" + _AT + r"\s*)?(?:\bthe\s+)?$", re.I)
ONE_RES = _rx(
    r"(?:\bonly\s+)?\bat\s+(?P<det>this|these)\s+(?P<noun>locations?)\b(?:\s+only\b)?",
    r"\b(?P<det>this|these)\s+" + _ONE_NOUN + r"\s+only\b",
    r"\bonly\s+(?P<det>this|these)\s+" + _ONE_NOUN + r"\b",
    r"\bhere\s+only\b", r"\bonly\s+here\b",
    r"\bonly\s+at\b(?:\s+(?P<place>(?:the\s+)?(?:" + _NAMED + "|" + _WORD +
    r"(?:\s+" + _WORD + r"){0,2})))?",
    r"(?<!not )\bonly\s+(?:(?:on|for)\b\s+)?(?:the\s+)?(?P<place>" + _NAMED + r")",
    r"\b(?:not\s+(?:an?\s+)?|non-?\s*)typ(?:ical\b|\b\.?)")
PLACE_RES = _rx(
    r"(?:" + _AT + r"\s*)?(?:(?:the|all|each|every|both)\s+){0,2}(?P<place>" + _NAMED + r")",
    # "at all levels", "on the other side": a place with no name
    _AT + r"\s*(?:(?:the|all|each|every|both|other)\s+){1,2}"
    r"(?P<place>(?:levels?|floors?|sides?|fa(?:c|\u00e7)ades?|grids?(?:[\s-]*lines?)?)\b)")
EVERY_RES = _rx(
    _TYP, r"\bthroughout\b",
    r"(?<![\w.-])u\.?(?:n\.?o|o\.?n)(?![\w-])\.?",
    r"\bunless\s+(?:noted\s+otherwise|otherwise\s+noted)\b",
    _ALL + r"\s+(?:(?:of\s+)?(?:the|these|those)\s+)?(?P<noun>(?:[a-z-]+\s+){0,2}?"
    r"(?:bay|door|window|room|floor|" + _PLURAL + r"))\b")

# scope_of does not report a doubtful "every": then the user is asked. scope_key keeps it,
# so the merge rules do not change.
_KEPT_RX = re.compile(r"\bas[\s-]+is\b|\bto\s+remain\b", re.I)
_NOT_RX = re.compile(r"\b(?:not|never|no|don't)\b", re.I)
_COMPARE_RX = re.compile(r"(?<![\w-])(?:match(?:es|ing)?|same\s+as|per|like|unlike|see|from|with|w/|clear|off)"
                         r"\s*(?:(?:the|a|an)\s+)?(?:existing\s+)?$", re.I)
_LIMIT_RX = re.compile(
    r"\b(?:this|these|here)\b|(?<![\w-])(?:in|within|at|of|on|along|thru|through|between|near)\s+"
    r"(?!(?:all|each|every)\b)(?:the\s+)?(?:[\w'-]+\s+){0,2}?"
    r"(?:room|area|space|unit|bay|zone|corridor|lobby|stair|wing|core|toilet|level|floor|side)s?\b", re.I)
_COUNT_BEFORE = re.compile(r"(?:\(\s*\d+\s*\)|\d\)?\s+(?:places|locations))\s*$", re.I)
_COUNT_AFTER = re.compile(r"\s*(?:x\s*\d+\b|(?:at|@)\s*\(?\d+\)?\s+(?:places|locations)\b)", re.I)
_CLAUSE_END = re.compile(r"[,;!?()]|\.(?=\s|$)")
# What a one-place note can name that is a kind of thing, not a certain place.
_ONE_KINDS = set("bay door window opening jamb sill head corner column mullion panel fixture wall grid".split())


# ---------------------------------------------------------------- loading
def _unescape(obj):
    """Reverse the IronPython ASCII escape of read_model_index.py ("\\u00e9" -> e-acute)."""
    if isinstance(obj, dict):
        return dict((k, _unescape(v)) for k, v in obj.items())
    if isinstance(obj, list):
        return [_unescape(v) for v in obj]
    if isinstance(obj, str) and "\\" in obj:
        return re.sub(r"\\u([0-9a-fA-F]{4})|\\\\",
                      lambda m: chr(int(m.group(1), 16)) if m.group(1) else "\\", obj)
    return obj


def load_json(path):
    with io.open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def load_model(path):
    obj = load_json(path)
    if isinstance(obj, dict) and isinstance(obj.get("result"), dict):
        obj = obj["result"]
    if isinstance(obj, dict) and isinstance(obj.get("payload"), str):
        obj = json.loads(obj["payload"])
    if not isinstance(obj, dict) or "sheets" not in obj:
        raise ValueError("%s is not a model index (no 'sheets')" % path)
    if obj.get("escaped"):
        obj = _unescape(obj)
    return obj


def annots_to_records(doc):
    """pdf_annots.py output -> records. Text stays verbatim; nothing is interpreted."""
    fname = doc.get("file", "")
    cands = dict((str(p["page"]), p.get("sheetCandidates") or []) for p in doc.get("pages", []))
    out = []
    for a in doc.get("annotations", []):
        pg = str(a.get("page", ""))
        sheet = ""
        if len(cands.get(pg, [])) == 1:
            sheet = cands[pg][0]
        out.append({
            "id": a.get("id", ""), "sourceFile": fname, "page": a.get("page", ""),
            "sheet": sheet, "location": "", "markupType": a.get("markupType", ""),
            "text": a.get("text", ""), "interpreted": "", "kind": "",
            "discipline": "", "confidence": "high", "author": a.get("author", ""),
            "date": a.get("date", ""), "region": {"rect": a.get("rect")},
            "inReplyTo": a.get("inReplyTo", ""), "textSource": "annotation",
        })
    return out


def expand_paths(paths):
    """Expand wildcards here: PowerShell and cmd pass "annots-*.json" to Python unexpanded.
    A pattern with no match (for example no annots files after pdf_annots.py exit 3)
    prints a WARN and is skipped."""
    out = []
    for p in paths:
        if any(ch in p for ch in "*?["):
            hits = sorted(glob.glob(p))
            if not hits:
                sys.stderr.write("WARN: no file matches %s (skipped)\n" % p)
            out.extend(hits)
        else:
            out.append(p)
    return out


def load_records(paths):
    """Read every input. A "sheetMap" ({"<file>": {"<page>": "A101"}}) in any
    markup-records file sets the sheet of records from that file page that have none
    (the title-block reading of the visual pass wins over a text-layer guess)."""
    recs, sheet_map = [], {}
    for p in expand_paths(paths):
        obj = load_json(p)
        if isinstance(obj, list):
            batch = obj
        elif obj.get("kind") == "pdf-annotations":
            batch = annots_to_records(obj)
        elif "records" in obj:
            batch = obj["records"]
            for f, pages in (obj.get("sheetMap") or {}).items():
                for pg, sh in pages.items():
                    sheet_map[(f, str(pg))] = sh
        else:
            raise ValueError("%s: unknown input (expected markup-records or pdf-annotations)" % p)
        recs.extend(batch)
    for r in recs:
        mapped = sheet_map.get((r.get("sourceFile") or "", str(r.get("page", ""))))
        if mapped and (r.get("textSource") == "annotation" or not r.get("sheet")):
            r["sheet"] = mapped
    return recs


# ---------------------------------------------------------------- text helpers
def norm_text(s):
    s = (s or "").lower()
    for pat, rep in ABBREV:
        s = re.sub(pat, rep, s)
    s = re.sub(r"[^a-z0-9/'\"\-]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s.strip(".-'\" ")


def norm_sheet(s):
    return re.sub(r"[\s\-_.]", "", (s or "").upper())


def _canon(words):
    """One spelling for a place or a noun: singular, "floor" = "level", "facade" = "side"."""
    s = words.lower().replace(u"\u00e7", "c")
    s = re.sub(r"^not\b", "except", s)
    # "3rd floor" and "third floor" are "level 3".
    s = re.sub(r"\b(\d+)(?:st|nd|rd|th)\s+(?:floor|level)s?\b", r"level \1", s)
    s = re.sub(r"\b(%s)\s+(?:floor|level)s?\b" % "|".join(_ORDINALS),
               lambda m: "level %d" % (_ORDINALS.index(m.group(1)) + 1), s)
    # A range ("3-5", "A to C") is not the list "3 and 5".
    s = re.sub(r"(?<=\d)\s*-\s*(?=l?\d)|(?<=\b[a-z])\s*-\s*(?=[a-z]\b)|\b(?:to|through)\b",
               " thru ", s)
    s = re.sub(r"\bl(?=\d)", "level ", s)
    s = re.sub(r"\bgrid[\s-]*lines?\b", "grid", s)
    s = re.sub(r"\b(?:excluding|other than|all but)\b", "except", s)
    out = []
    for w in re.findall(r"[a-z0-9]+(?:\.\d+)?", s):
        w = _singular(w)
        w = {"floor": "level", "lvl": "level", "facade": "side", "elevation": "side"}.get(w, w)
        if w in ("the", "all", "each", "every", "both", "at", "on", "for", "and", "of", "exception"):
            continue
        if not (w == "level" and w in out):
            out.append(w)
    return " ".join(out)


def _singular(word):
    plural = len(word) > 2 and word.endswith("s") and not word.endswith("ss") and word != "this"
    return word[:-1] if plural else word


def _one_name(m):
    """What a one-place note names ("bay", "grid 3"), or "" for "here" and "this location"."""
    named = m.groupdict()
    words = _canon(named.get("noun") or named.get("place") or "").split()
    name = " ".join(w for w in words if w not in ("this", "location", "here", "one", "instance"))
    if (named.get("det") or "").lower() == "these":
        return ("these " + name).strip()
    return name


@functools.lru_cache(maxsize=4096)
def scope_matches(text):
    """((scope, (start, end) of the words, place or noun, spans to strip), ...).
    A later pattern does not match inside an earlier match."""
    rest = text or ""
    found = []
    for m in _DRAWING_REF.finditer(rest):  # no scope word matches the "typ." of a drawing name
        start, end = m.span("typ")
        rest = rest[:start] + "\x00" * (end - start) + rest[end:]

    def take(rx):
        nonlocal rest
        hits = list(rx.finditer(rest))
        for m in hits:
            rest = rest[:m.start()] + "\x00" * (m.end() - m.start()) + rest[m.end():]
        return hits

    for rx in EXCEPT_RES:
        found.extend(("group", m.span(), _canon(m.group(0)), (m.span(),)) for m in take(rx))
    for rx in ONE_RES:
        found.extend(("one", m.span(), _one_name(m), (m.span(),)) for m in take(rx))
    for m in list(_PLACE_RX.finditer(rest)):
        only = _ONLY_AFTER.match(rest, m.end())
        if only:
            at = max(0, m.start() - 20)
            span = (at + _BEFORE_PLACE.search(rest[at:m.start()]).start(), only.end())
            found.append(("one", span, _canon(m.group(0)), (span,)))
            rest = rest[:span[0]] + "\x00" * (span[1] - span[0]) + rest[span[1]:]
    marker = _MARKER.search(rest)
    for rx in COUNT_RES:
        found.extend(("group", m.span(), "count " + m.group("count"), (m.span(),)) for m in take(rx))
    if marker:
        places = [m for rx in PLACE_RES for m in take(rx)]
        for m in places:
            # From "typ." or "all" to the place; only the place when it comes first.
            start = marker.start() if marker.start() < m.start() else m.start()
            found.append(("group", (start, m.end()), _canon(m.group("place")), (m.span(),)))
        if places:
            found.extend(("every", mm.span(), "", (mm.span(),)) for mm in take(_MARKER))
    for rx in EVERY_RES:
        for m in take(rx):
            named = m.groupdict()
            span = m.span("s0") if "s0" in named else m.span()
            found.append(("every", m.span(), _canon(named.get("noun") or ""), (span,)))
    return tuple(found)


def _doubtful(text, start, end):
    """Is the "every" word at text[start:end] negated, compared with, counted, limited to a place
    or about the "others"?"""
    before = _CLAUSE_END.split(text[max(0, start - 200):start])[-1]
    after = _CLAUSE_END.split(text[end:end + 200])[0]
    ahead = text[max(0, start - 40):start]
    return bool(_NOT_RX.search(before) or _COMPARE_RX.search(ahead) or _COUNT_BEFORE.search(ahead)
                or _LIMIT_RX.search(after) or _COUNT_AFTER.match(text, end)
                or re.search(r"\bothers?\b", text[start:end], re.I))


def scope_of(text):
    """(scope, words): "every", "group", "one" or ""; words are verbatim."""
    found = scope_matches(text)
    for scope in ("group", "one", "every"):
        spans = [span for kind, span, _, _ in found if kind == scope]
        if scope == "every" and spans:
            spans = [] if _KEPT_RX.search(text) else [s for s in spans if not _doubtful(text, *s)]
        if spans:
            start, end = min(spans)
            return scope, text[start:end]
    return "", ""


def scope_words(text):
    """Every scope word of a note, verbatim, in the order of the text."""
    spans = []
    for start, end in sorted(span for _, span, _, _ in scope_matches(text)):
        if spans and start < spans[-1][1]:
            spans[-1][1] = max(end, spans[-1][1])
        else:
            spans.append([start, end])
    return "; ".join(text[start:end] for start, end in spans)


def scope_key(text):
    """{scope: set of named places or nouns}; {} for a text with no scope word."""
    key = {}
    for scope, _, name, _ in scope_matches(text):
        key.setdefault(scope, set()).add(name)
    if "group" in key:
        key.pop("every", None)  # "typ. at level 3": "typ." belongs to the group
    return key


def scopes_differ(a, b):
    """True when both texts have a scope and the scopes are not the same. For "every"
    a word that names nothing ("typ.") agrees with any name. For "one" it ("here only")
    agrees with a kind of thing ("this bay only"), not with a named place or "these"."""
    ka, kb = scope_key(a), scope_key(b)
    if not ka or not kb:
        return False
    if set(ka) != set(kb):
        return True
    for scope in ka:
        x, y = ka[scope], kb[scope]
        if scope != "group":
            x, y = x - {""}, y - {""}
            if not x or not y:
                if scope == "every" or (x | y) <= _ONE_KINDS:
                    continue
        if x != y:
            return True
    return False


def strip_scope(text):
    spans = [span for match in scope_matches(text) for span in match[3]]
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + " " + text[end:]
    return text


def plain_words(text, singular=True):
    """The words of a note without its scope words: no case, punctuation or (singular) plural s."""
    s = strip_scope(text or "").lower()
    for pat, rep in ABBREV:
        s = re.sub(pat, rep, s)
    words = re.findall(r"[^\W\d_]+|\d+(?:\.\d+)?['\"]?|/", s)
    if singular:
        words = [_singular(w) for w in words]
    places = sorted((span, name) for scope, span, name, _ in scope_matches(text or "") if scope == "group")
    if len(places) > 1:  # "level 2 to level 3" is not "level 3 to level 2"
        words.extend(name for _, name in places)
    return words


def words_differ(a, b):
    """The safe rule under all the patterns: when a note has a scope (or "typ." names a
    drawing), another note is the same markup only when the other words are equal. When
    only one note has a scope, a plural counts ("remove door" / "remove all doors"), and
    a group limit, an exception or an "every" with a noun ("each door") never joins."""
    if not a or not b:
        return False
    ka, kb = scope_key(a), scope_key(b)
    if not (ka or kb or _DRAWING_REF.search(a) or _DRAWING_REF.search(b)):
        return False
    one_side = bool(ka) != bool(kb)
    if one_side and ("group" in (ka or kb) or any((ka or kb).get("every", ()))):
        return True
    return plain_words(a, not one_side) != plain_words(b, not one_side)


def similar(a, b):
    """Are the two texts alike, apart from their scope words?"""
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if scope_key(a) or scope_key(b):
        if plain_words(a) == plain_words(b):
            return True
        sa, sb = norm_text(strip_scope(a)), norm_text(strip_scope(b))
        if sa and sb:
            na, nb = sa, sb
    return difflib.SequenceMatcher(None, na, nb).ratio() >= SIM


def entities(*texts):
    found = {}
    for t in texts:
        for kind, rx in ENTITY_RES:
            for m in rx.finditer(t or ""):
                val = "%s/%s" % (m.group(1), m.group(2).upper()) if kind == "detail" else m.group(1).upper()
                found.setdefault(kind, set()).add(val)
    return found


def locations_compatible(a, b):
    ea, eb = entities(a.get("location"), a.get("text")), entities(b.get("location"), b.get("text"))
    for kind in set(ea) & set(eb):
        if not (ea[kind] & eb[kind]):
            return False
    la, lb = norm_text(a.get("location")), norm_text(b.get("location"))
    if la and lb and not (set(ea) & set(eb)) and la != lb:
        return difflib.SequenceMatcher(None, la, lb).ratio() >= 0.6
    return True


def rect_of(r):
    reg = r.get("region") or {}
    rect = reg.get("rect") if isinstance(reg, dict) else None
    if isinstance(rect, list) and len(rect) == 4:
        return [float(v) for v in rect]
    return None


def overlap(r1, r2):
    """Intersection area over the smaller area (0..1)."""
    if not r1 or not r2:
        return 0.0
    ix = max(0.0, min(r1[2], r2[2]) - max(r1[0], r2[0]))
    iy = max(0.0, min(r1[3], r2[3]) - max(r1[1], r2[1]))
    a1 = max(1e-9, (r1[2] - r1[0]) * (r1[3] - r1[1]))
    a2 = max(1e-9, (r2[2] - r2[0]) * (r2[3] - r2[1]))
    return (ix * iy) / min(a1, a2)


def same_page(a, b):
    return (a.get("sourceFile") or "") == (b.get("sourceFile") or "") and \
        str(a.get("page", "")) == str(b.get("page", "")) and bool(a.get("sourceFile"))


def classify_kind(r):
    k = (r.get("kind") or "").lower()
    if k in ("change", "question", "fyi"):
        return k
    t = r.get("text") or r.get("interpreted") or ""
    if FYI_START.search(t):
        return "fyi"
    if "?" in t or QUESTION_START.search(t):
        return "question"
    return "change"


# ---------------------------------------------------------------- core
def is_duplicate(item, rec):
    """Does record rec describe the same markup as the (merged) item?"""
    ma = rec.get("matchesAnnotation")
    if ma and any(ma == m.get("id") for m in item["members"]):
        return True
    t = rec.get("text")
    if any(scopes_differ(m.get("text"), t) or words_differ(m.get("text"), t) for m in item["members"]):
        return False  # "typ." and "this bay only" must stay two markups
    for m in item["members"]:
        if same_page(m, rec):
            ov = overlap(rect_of(m), rect_of(rec))
            if ov >= OVERLAP and (not m.get("text") or not rec.get("text")
                                  or similar(m.get("text"), rec.get("text"))):
                return True
    first = item["members"][0]
    if not rec.get("text") or not first.get("text"):
        return False
    if norm_sheet(first.get("sheet")) != norm_sheet(rec.get("sheet")) or not norm_sheet(rec.get("sheet")):
        return False
    if not similar(first.get("text"), rec.get("text")):
        return False
    if not locations_compatible(first, rec):
        return False
    for m in item["members"]:
        if same_page(m, rec) and rect_of(m) and rect_of(rec) and overlap(rect_of(m), rect_of(rec)) == 0:
            return False  # same words, different spot on the same page: two markups
    return True


def dedupe(records):
    items = []
    for rec in records:
        hit = None
        for it in items:
            if is_duplicate(it, rec):
                hit = it
                break
        if hit is None:
            items.append({"members": [rec]})
        else:
            hit["members"].append(rec)
    return items


def opposite(t1, t2):
    w1, w2 = set(norm_text(t1).split()), set(norm_text(t2).split())
    for left, right in OPPOSITES:
        if (w1 & left and w2 & right) or (w1 & right and w2 & left):
            return True
    return False


def content_words(t):
    return set(w for w in re.findall(r"[a-z]{4,}", norm_text(t)) if w not in STOP)


def _place(name):
    """(kind, ids) of a named place that can be compared with another one, else None."""
    m = re.match(r"(level|grid) ((?:(?!thru)[a-z0-9.]+(?: |$))+)$", name)
    if m:
        return m.group(1), set(i.lstrip("0") for i in m.group(2).split())
    m = re.match(r"(north|south|east|west) side$", name)
    return ("compass side", {m.group(1)}) if m else None


def different_places(a, b):
    """True when two group notes name places of one kind that do not overlap (level 3, level 4)."""
    ka, kb = scope_key(a), scope_key(b)
    if set(ka) != {"group"} or set(kb) != {"group"}:
        return False
    pa = [_place(n) for names in ka.values() for n in names]
    pb = [_place(n) for names in kb.values() for n in names]
    if None in pa or None in pb or len(set(kind for kind, _ in pa + pb)) != 1:
        return False
    return not set().union(*(i for _, i in pa)) & set().union(*(i for _, i in pb))


def conflict_reason(a, b):
    """a, b are merged items. Return a reason string or ''."""
    if norm_sheet(a["sheet"]) != norm_sheet(b["sheet"]) or not norm_sheet(a["sheet"]):
        return ""
    if not locations_compatible(a["members"][0], b["members"][0]):
        return ""
    for x in a["members"]:
        for y in b["members"]:
            tx, ty = x.get("text"), y.get("text")
            if scopes_differ(tx, ty) and similar(tx, ty) and not different_places(tx, ty):
                # also for one reviewer
                return "different scope (%s / %s)" % (scope_words(tx), scope_words(ty))
    if a["authors"] and b["authors"] and not (set(a["authors"]) ^ set(b["authors"])):
        return ""  # same reviewer(s) on both sides: a revision, not a conflict
    ta, tb = a.get("target", ""), b.get("target", "")
    if ta and tb and norm_text(ta) == norm_text(tb):
        if norm_text(a.get("value")) != norm_text(b.get("value")):
            return "same target '%s', different values" % ta
        return ""
    t1 = a["text"] or a["interpreted"]
    t2 = b["text"] or b["interpreted"]
    shared = content_words(t1) & content_words(t2)
    if not shared:
        return ""
    d1 = set(re.sub(r"\s", "", d) for d in DIM_RE.findall(t1))
    d2 = set(re.sub(r"\s", "", d) for d in DIM_RE.findall(t2))
    if d1 and d2 and d1 != d2:
        return "different values for %s (%s vs %s)" % (
            ", ".join(sorted(shared)), ", ".join(sorted(d1)), ", ".join(sorted(d2)))
    if opposite(t1, t2):
        return "opposite requests about %s" % ", ".join(sorted(shared))
    return ""


CHECK_IN_MODEL = "Check in model (read-only)"
SHEET_REF_RE = re.compile(r"\bsheets?\s*#?\s*([A-Z]{1,3}-?\d{2,4}(?:\.\d{1,2})?)\b", re.I)
MODEL_REF_KINDS = ("room", "door", "window", "grid", "detail")


def model_refs(item):
    """Model things a markup names in its own words: room/door/window/grid tags,
    detail callouts, or a "sheet A503" reference. The item's own sheet field
    does not count (every item has one)."""
    texts = [item.get("location"), item.get("text"), item.get("interpreted")] + list(item.get("textVariants") or [])
    ents = entities(*texts)
    refs = []
    for kind in MODEL_REF_KINDS:
        refs.extend("%s %s" % (kind, v) for v in sorted(ents.get(kind, [])))
    for t in texts:
        for m in SHEET_REF_RE.finditer(t or ""):
            refs.append("sheet %s" % m.group(1).upper())
    return refs


def next_step(item):
    k = item["kind"]
    disc = (item.get("discipline") or "").strip()
    arch = (not disc) or disc.lower().startswith("arch") or disc.upper() == "A"
    if item["conflictWith"]:
        return "Decide between reviewers first"
    if k == "fyi":
        return "No action. Keep as a note"
    if k == "question":
        if not arch:
            return "RFI to %s consultant" % disc
        # A question that names a door, room, grid, detail or sheet can be checked
        # with a read-only model query before anyone answers the reviewer.
        return CHECK_IN_MODEL if model_refs(item) else "Answer the reviewer"
    if not arch:
        return "Send to %s consultant" % disc
    body = " ".join([item["text"], item["interpreted"], item["markupType"]])
    if item["markupType"] == "strike-out" or DRAWING_WORDS.search(body):
        if MODEL_WORDS.search(body) and not DRAWING_WORDS.search(item["text"]):
            return "Model change -> am-safe-change"
        return "Drawing edit (notes, dimensions, details)"
    if MODEL_WORDS.search(body):
        return "Model change -> am-safe-change"
    return "Review and assign"


def build_items(records):
    replies = [r for r in records if r.get("inReplyTo")]
    roots = [r for r in records if not r.get("inReplyTo")]
    merged = dedupe(roots)
    items = []
    for n, m in enumerate(merged):
        mem = m["members"]
        texts = []
        for r in mem:
            t = r.get("text") or ""
            if t and t not in texts:
                texts.append(t)
        texts.sort(key=lambda t: not scope_of(t)[0])  # the summary prints "text": keep the scope in it
        interp = [r.get("interpreted") for r in mem if r.get("interpreted")]
        best = max(mem, key=lambda r: CONF_RANK.get((r.get("confidence") or "").lower(), 0))
        conf = (best.get("confidence") or "").lower()
        conf = "med" if conf == "medium" else conf
        authors = []
        for r in mem:
            if r.get("author") and r["author"] not in authors:
                authors.append(r["author"])
        sources = []
        for r in mem:
            s = "%s p.%s" % (r.get("sourceFile") or "?", r.get("page") or 1)
            if s not in sources:
                sources.append(s)
        loc = next((r.get("location") for r in mem if r.get("location")), "")
        scope, words = next((sc for sc in (scope_of(t) for t in texts) if sc[0]), ("", ""))
        item = {
            "scope": scope, "scopeWords": words,
            "key": n, "sheet": next((r.get("sheet") for r in mem if r.get("sheet")), ""),
            "location": loc, "text": texts[0] if texts else "",
            "textVariants": texts[1:], "interpreted": interp[0] if interp else "",
            "markupType": mem[0].get("markupType") or "",
            "kind": classify_kind(dict(mem[0], text=texts[0] if texts else "",
                                       interpreted=interp[0] if interp else "")),
            "discipline": next((r.get("discipline") for r in mem if r.get("discipline")), ""),
            "confidence": conf or "med", "authors": authors, "sources": sources,
            "target": next((r.get("target") for r in mem if r.get("target")), ""),
            "value": next((r.get("value") for r in mem if r.get("value")), ""),
            "memberIds": [r.get("id", "") for r in mem], "members": mem,
            "replies": [], "conflictWith": [], "conflictReason": [],
            "duplicates": len(mem) - 1,
        }
        if not item["text"]:
            item["text"] = "(drawn, no text)"
        items.append(item)
    by_member = {}
    for it in items:
        for mid in it["memberIds"]:
            if mid:
                by_member[mid] = it
    orphans = []
    for r in replies:
        parent = by_member.get(r.get("inReplyTo"))
        rep = {"author": r.get("author", ""), "text": r.get("text", ""), "id": r.get("id", "")}
        if parent is None:
            orphans.append(rep)
        else:
            parent["replies"].append(rep)
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            why = conflict_reason(items[i], items[j])
            if why:
                items[i]["conflictWith"].append(j)
                items[j]["conflictWith"].append(i)
                items[i]["conflictReason"].append(why)
                items[j]["conflictReason"].append(why)
    for it in items:
        body = " ".join([it["text"], it["interpreted"]] + it["textVariants"])
        if it["conflictWith"] or LIFE_SAFETY.search(body):
            it["priority"] = "high"
        elif it["kind"] == "fyi":
            it["priority"] = "low"
        else:
            it["priority"] = "medium"
        it["next"] = next_step(it)
    order = sorted(items, key=lambda it: (norm_sheet(it["sheet"]) or "~", PRIO_RANK[it["priority"]], it["key"]))
    num = {}
    for n, it in enumerate(order, 1):
        num[it["key"]] = n
    for it in order:
        it["n"] = num[it["key"]]
        it["conflictWith"] = [num[items[j]["key"]] for j in it["conflictWith"]]
    return order, orphans


# ---------------------------------------------------------------- model mapping
def map_to_model(items, model):
    sheets = dict((norm_sheet(s["number"]), s) for s in model.get("sheets", []))
    rooms = dict((r["number"].upper(), r) for r in model.get("rooms", []))
    doors = set(m.upper() for m in model.get("doorMarks", []))
    windows = set(m.upper() for m in model.get("windowMarks", []))
    unmatched = []
    for it in items:
        notes = []
        miss = []
        sh = sheets.get(norm_sheet(it["sheet"])) if it["sheet"] else None
        if not it["sheet"]:
            miss.append("no sheet number")
        elif sh:
            notes.append("Sheet %s found (%s)" % (sh["number"], sh["name"]))
        else:
            miss.append("sheet %s not in model" % it["sheet"])
        ents = entities(it["location"], it["text"], *it["textVariants"])
        for rn in sorted(ents.get("room", [])):
            if rn in rooms:
                notes.append("Room %s %s" % (rn, rooms[rn]["name"]))
            else:
                miss.append("room %s not in model" % rn)
        for d in sorted(ents.get("door", [])):
            (notes.append("Door %s" % d) if d in doors else miss.append("door %s not in model" % d))
        for w in sorted(ents.get("window", [])):
            (notes.append("Window %s" % w) if w in windows else miss.append("window %s not in model" % w))
        for ref in sorted(ents.get("detail", [])):
            det, sn = ref.split("/", 1)
            target = sheets.get(norm_sheet(sn))
            if target is None:
                miss.append("detail %s: sheet %s not in model" % (ref, sn))
            elif det not in [v.get("detail") for v in target.get("views", [])]:
                miss.append("detail %s: no view %s on %s" % (ref, det, sn))
            else:
                notes.append("Detail %s" % ref)
        it["modelCheck"] = "; ".join(notes + ["NOT FOUND: " + m for m in miss])
        if miss:
            unmatched.append({"n": it["n"], "sheet": it["sheet"], "missing": miss})
    return unmatched


# ---------------------------------------------------------------- output
COLUMNS = ["#", "Sheet", "Location", "Markup text (verbatim)", "Request (interpreted)", "Type",
           "Priority", "Confidence", "Source", "Next step", "Model check", "Flags"]


def flags(it):
    f = []
    if it["conflictWith"]:
        f.append("CONFLICT with #%s: %s" % (", #".join(str(c) for c in it["conflictWith"]),
                                            "; ".join(it["conflictReason"])))
    if it["scope"]:
        # A mark joined by matchesAnnotation can hold two scopes. Show each one.
        texts = [it["text"]] + it["textVariants"]
        first = next(t for t in texts if scope_of(t)[0])
        shown = [(it["scope"], scope_words(first))]
        for t in texts:
            other = (scope_of(t)[0], scope_words(t))
            if scopes_differ(first, t) and other not in shown:
                shown.append(other)
        f.extend('scope: %s ("%s")' % sc for sc in shown)
    if it["confidence"] == "low":
        f.append("LOW CONFIDENCE")
    if it["duplicates"]:
        f.append("merged %d duplicate(s)" % it["duplicates"])
    if it["textVariants"]:
        f.append("also written as: " + " | ".join(it["textVariants"]))
    if it["replies"]:
        f.append("replies: " + " | ".join("%s: %s" % (r["author"], r["text"]) for r in it["replies"]))
    if it["authors"]:
        f.append("by " + ", ".join(it["authors"]))
    return "; ".join(f)


def row(it):
    return [str(it["n"]), it["sheet"] or "(unknown)", it["location"], it["text"],
            ("[interpretation] " + it["interpreted"]) if it["interpreted"] else "",
            it["kind"], it["priority"], it["confidence"], ", ".join(it["sources"]), it["next"],
            it.get("modelCheck", ""), flags(it)]


def public_item(it):
    out = dict((k, v) for k, v in it.items() if k not in ("members", "key"))
    return out


def consolidate(records, model=None):
    items, orphans = build_items(records)
    unmatched = map_to_model(items, model) if model else None
    counts = {
        "records": len(records), "items": len(items),
        "duplicatesMerged": sum(it["duplicates"] for it in items),
        "replies": sum(len(it["replies"]) for it in items),
        "change": sum(1 for it in items if it["kind"] == "change"),
        "question": sum(1 for it in items if it["kind"] == "question"),
        "fyi": sum(1 for it in items if it["kind"] == "fyi"),
        "high": sum(1 for it in items if it["priority"] == "high"),
        "conflicts": sum(1 for it in items if it["conflictWith"]) // 2,
        "lowConfidence": sum(1 for it in items if it["confidence"] == "low"),
    }
    conflicts = []
    for it in items:
        for c in it["conflictWith"]:
            if it["n"] < c:
                conflicts.append({"a": it["n"], "b": c, "reason": "; ".join(it["conflictReason"])})
    if unmatched is not None:
        counts["unmatched"] = len(unmatched)
    tracker = {"kind": "markup-tracker", "counts": counts, "columns": COLUMNS,
               "items": [public_item(it) for it in items], "conflicts": conflicts,
               "orphanReplies": orphans}
    if unmatched is not None:
        tracker["unmatched"] = unmatched
        tracker["modelDocument"] = model.get("document", "")
    return tracker


def schedules_json(tracker):
    by_n = dict((it["n"], it) for it in tracker["items"])
    rows = [row(it) for it in tracker["items"]]
    scheds = [{"name": "Action tracker", "id": "", "category": "Markup tracker",
               "columns": COLUMNS, "rows": rows, "rowKinds": ["body"] * len(rows)}]
    crow = []
    for c in tracker["conflicts"]:
        a, b = by_n[c["a"]], by_n[c["b"]]
        crow.append(["#%d vs #%d" % (c["a"], c["b"]), a["sheet"], a["text"], ", ".join(a["authors"]),
                     b["text"], ", ".join(b["authors"]), c["reason"]])
    scheds.append({"name": "Conflicts", "id": "", "category": "Markup tracker",
                   "columns": ["Items", "Sheet", "Request A", "By A", "Request B", "By B", "Why"],
                   "rows": crow, "rowKinds": ["body"] * len(crow)})
    low = [row(it) for it in tracker["items"] if it["confidence"] == "low"]
    scheds.append({"name": "Low confidence", "id": "", "category": "Markup tracker",
                   "columns": COLUMNS, "rows": low, "rowKinds": ["body"] * len(low)})
    if "unmatched" in tracker:
        um = [[str(u["n"]), u["sheet"] or "(unknown)", "; ".join(u["missing"])] for u in tracker["unmatched"]]
        scheds.append({"name": "Not found in model", "id": "", "category": "Markup tracker",
                       "columns": ["#", "Sheet", "Not found"], "rows": um, "rowKinds": ["body"] * len(um)})
    return {"kind": "schedules", "schedules": scheds,
            "pageTitle": "Markup action tracker",
            "banner": "Read only. This list was built from review markups; nothing in Revit was changed."}


def write_csv(tracker, path):
    with io.open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for it in tracker["items"]:
            w.writerow(row(it))


def summary(tracker, top=10):
    c = tracker["counts"]
    lines = ["%d record(s) -> %d item(s): %d change, %d question, %d FYI. %d duplicate(s) merged, "
             "%d reply(ies) attached." % (c["records"], c["items"], c["change"], c["question"], c["fyi"],
                                         c["duplicatesMerged"], c["replies"]),
             "High priority: %d. Conflicts: %d. Low confidence: %d.%s" % (
                 c["high"], c["conflicts"], c["lowConfidence"],
                 (" Not found in model: %d." % c["unmatched"]) if "unmatched" in c else "")]
    lines.append("Top items:")
    for it in tracker["items"][:top]:
        lines.append("  #%d [%s] %s %s: \"%s\" -> %s" % (it["n"], it["priority"], it["sheet"] or "?",
                                                       it["location"], it["text"], it["next"]))
    for cf in tracker["conflicts"]:
        lines.append("CONFLICT #%d vs #%d: %s" % (cf["a"], cf["b"], cf["reason"]))
    return "\n".join(lines)


def safe_stdout():
    """A piped stdout on Windows uses the locale code page; a comment with an arrow or a
    CJK name would raise after the files are written. Print those as escapes instead."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="Consolidate markup records into an action tracker.")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model")
    ap.add_argument("--csv")
    ap.add_argument("--schedules")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    safe_stdout()
    try:
        records = load_records(a.inputs)
        model = load_model(a.model) if a.model else None
    except (IOError, OSError, ValueError) as e:
        print("FAIL: %s" % e)
        return 1
    if not records:
        print("FAIL: no records in the input files")
        return 1
    tracker = consolidate(records, model)
    base = os.path.splitext(a.out)[0]
    csv_path = a.csv or base + ".csv"
    sch_path = a.schedules or base + ".schedules.json"
    for p in (a.out, csv_path, sch_path):
        d = os.path.dirname(os.path.abspath(p))
        if not os.path.isdir(d):
            os.makedirs(d)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(tracker, indent=1, ensure_ascii=False) + "\n")
    write_csv(tracker, csv_path)
    with io.open(sch_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(schedules_json(tracker), indent=1, ensure_ascii=False) + "\n")
    print("OK: wrote %s, %s, %s" % (a.out, csv_path, sch_path))
    if not a.quiet:
        print(summary(tracker))
    return 0


if __name__ == "__main__":
    sys.exit(main())
