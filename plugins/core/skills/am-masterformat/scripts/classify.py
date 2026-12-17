#!/usr/bin/env python3
"""Classify a work item into a MasterFormat division.

Input: one phrase per argument, or lines on stdin when no argument is
given. Optional --context adds words that help the context rules (for
example a schedule name). Optional --edition records the edition basis
in each result; the division level here follows the 2020 public lists.

Decision order (first rule that decides wins):
  1. An explicit section number in the text (DD LL SS, with an optional
     .suffix). A legacy five-digit number maps first (08710 -> 08 71 00).
  2. The longest keyword phrase that matches (longest-match), so
     "fire alarm" wins over "fire" and "manufactured casework" wins
     over "casework".
  3. A single keyword, corrected by its context rules.
  4. Abstain: no match, an ambiguous term, a tie, or a reserved
     division. The result then lists candidates and a question to ask.

A reserved division is never an output division. Output is JSON Lines:
one object per input line, with status classified, abstain, or warning.

Data: ../data/keyword-map.json (the single machine-readable source).
Standard library only. This script reads files; it writes nothing.
"""

import argparse
import json
import re
import sys
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "keyword-map.json"

SECTION_RE = re.compile(r"\b(\d{2})[ ]?(\d{2})[ ]?(\d{2})(\.[A-Za-z0-9]+)?\b")
LEGACY_RE = re.compile(r"\b(\d{2})(\d{2})(\d)\b")
DIVISION_RE = re.compile(r"\bdivision\s+(\d{1,2})\b", re.IGNORECASE)

# Pre-2004 sixteen-division numbers. A value is the one modern division,
# or the candidate list when the old division split into several.
LEGACY_MAP = {
    "01": "01", "02": ["02", "31", "32", "33"], "03": "03", "04": "04",
    "05": "05", "06": "06", "07": "07", "08": "08", "09": "09",
    "10": "10", "11": "11", "12": "12", "13": "13", "14": "14",
    "15": ["21", "22", "23"], "16": ["25", "26", "27", "28"],
}
LEGACY_ASK = {
    "02": "Old Division 2 split into 02, 31, 32, and 33. Is this existing "
          "conditions, earthwork, exterior improvements, or utilities?",
    "15": "Old Division 15 (Mechanical) split into 21, 22, and 23. Is this "
          "fire suppression, plumbing, or HVAC?",
    "16": "Old Division 16 (Electrical) split into 25, 26, 27, and 28. Is "
          "this automation, electrical, communications, or security?",
}


def load_data(path=DATA_PATH):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def normalize(text):
    text = text.lower().replace("-", " ").replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


def keyword_pattern(keyword):
    """Word-boundary pattern for English; substring for CJK keywords."""
    kw = normalize(keyword)
    if re.search(r"[^\x00-\x7f]", kw):
        return re.compile(re.escape(kw))
    body = r"\s+".join(re.escape(part) for part in kw.split(" "))
    return re.compile(r"\b" + body + r"(?:e?s)?\b")


class Classifier:
    def __init__(self, data):
        self.divisions = {d["division"]: d for d in data["divisions"]}
        self.reserved = {d for d, v in self.divisions.items()
                         if v["status"] == "reserved"}
        self.entries = data["keywords"]
        self.ambiguous = data.get("ambiguous_terms", [])
        self.patterns = []
        for entry in self.entries:
            for kw in entry["keywords"]:
                self.patterns.append((len(normalize(kw)), kw, entry,
                                      keyword_pattern(kw)))
        self.patterns.sort(key=lambda item: -item[0])

    def result(self, text, status, division=None, section_hint=None,
               confidence="low", method="abstain", matched=None,
               alternates=None, candidates=None, ask=None, note=None,
               edition="2020"):
        return {
            "input": text,
            "status": status,
            "division": division,
            "division_name": (self.divisions[division]["name_en"]
                              if division in self.divisions else None),
            "section_hint": section_hint,
            "confidence": confidence,
            "method": method,
            "matched": matched or [],
            "alternates": alternates or [],
            "candidates": candidates or [],
            "ask": ask,
            "note": note,
            "edition_basis": edition,
        }

    def classify(self, text, context="", edition="2020"):
        haystack = normalize(text + " " + context)
        explicit = self._explicit(text, edition)
        if explicit is not None:
            return explicit
        return self._by_keyword(text, haystack, edition)

    def _explicit(self, text, edition):
        match = SECTION_RE.search(text)
        if match:
            div = match.group(1)
            section = "%s %s %s" % match.groups()[:3]
            if div in self.reserved:
                return self.result(
                    text, "warning", method="explicit-section-reserved",
                    ask="Division %s is reserved. Check the number and the "
                        "project edition." % div,
                    note="A reserved division is never an output.",
                    edition=edition)
            if div not in self.divisions:
                return self.result(
                    text, "warning", method="explicit-section-unknown",
                    ask="Division %s is not a MasterFormat division. Check "
                        "the number." % div, edition=edition)
            return self.result(text, "classified", division=div,
                               section_hint=section, confidence="high",
                               method="explicit-section", edition=edition)
        match = LEGACY_RE.search(text)
        if match and match.group(1) in LEGACY_MAP:
            old = match.group(1)
            mapped = LEGACY_MAP[old]
            section = "%s %s %s0" % match.groups()
            if isinstance(mapped, list):
                return self.result(
                    text, "abstain", method="legacy-16div",
                    candidates=mapped, ask=LEGACY_ASK[old],
                    note="Legacy number %s maps near %s; the old division "
                         "split, so no single division is safe."
                         % (match.group(0), section),
                    edition=edition)
            return self.result(
                text, "classified", division=mapped, section_hint=section,
                confidence="high", method="legacy-16div",
                note="Legacy five-digit number %s read as %s."
                     % (match.group(0), section),
                edition=edition)
        match = DIVISION_RE.search(text)
        if match:
            div = "%02d" % int(match.group(1))
            if div in self.reserved:
                return self.result(
                    text, "warning", method="explicit-division-reserved",
                    ask="Division %s is reserved. Check the number and the "
                        "project edition." % div,
                    note="A reserved division is never an output.",
                    edition=edition)
            if div in self.divisions:
                return self.result(text, "classified", division=div,
                                   confidence="high",
                                   method="explicit-division",
                                   edition=edition)
        return None

    def _by_keyword(self, text, haystack, edition):
        hits = []
        for length, kw, entry, pattern in self.patterns:
            if pattern.search(haystack):
                hits.append((length, kw, entry))
        if hits:
            best_len = hits[0][0]
            best = [h for h in hits if h[0] == best_len]
            best_divisions = {h[2]["division"] for h in best}
            if len(best_divisions) == 1:
                entry = best[0][2]
                return self._entry_result(text, haystack, entry, best,
                                          edition)
            # Same-length phrases in two divisions: a context rule of one
            # of them can still decide; else abstain with candidates.
            for _, _, entry in best:
                ruled = self._context_division(entry, haystack)
                if ruled is not None:
                    return self._entry_result(text, haystack, entry, best,
                                              edition)
            return self.result(
                text, "abstain", method="tie",
                matched=sorted({h[2]["id"] for h in best}),
                candidates=sorted(best_divisions),
                ask="Two divisions match with equal strength. Which work "
                    "result is it? See references/boundaries.md.",
                edition=edition)
        for term in self.ambiguous:
            if keyword_pattern(term["term"]).search(haystack):
                return self.result(
                    text, "abstain", method="ambiguous-term",
                    candidates=term["candidates"], ask=term["ask"],
                    note="The term alone does not decide a division.",
                    edition=edition)
        return self.result(
            text, "abstain", method="no-match",
            ask="No keyword matched. Add the product or system name, or a "
                "section number, and classify again.",
            edition=edition)

    def _context_division(self, entry, haystack):
        for rule in entry.get("context_rules", []):
            for word in rule["if_contains"]:
                if keyword_pattern(word).search(haystack):
                    return rule
        return None

    def _entry_result(self, text, haystack, entry, hits, edition):
        division = entry["division"]
        method = ("phrase" if any(" " in normalize(h[1]) for h in hits)
                  else "keyword")
        note = entry.get("note_en") or None
        rule = self._context_division(entry, haystack)
        if rule is not None and rule["division"] != division:
            division = rule["division"]
            method += "+context"
            note = rule["note"]
        elif rule is not None:
            method += "+context"
            note = rule["note"]
        if division in self.reserved:  # data guard; must not happen
            return self.result(text, "warning", method="reserved-guard",
                               ask="Matched data points at a reserved "
                                   "division. Check the keyword map.",
                               edition=edition)
        alternates = [a for a in entry.get("alternates", [])
                      if a["division"] != division
                      and a["division"] not in self.reserved]
        return self.result(
            text, "classified", division=division,
            section_hint=(entry.get("section_hint")
                          if division == entry["division"] else None),
            confidence=entry.get("confidence", "high"), method=method,
            matched=[entry["id"]], alternates=alternates,
            ask=entry.get("ask"), note=note, edition=edition)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Classify work items into MasterFormat divisions. "
                    "One phrase per argument, or lines on stdin.")
    parser.add_argument("items", nargs="*",
                        help="phrases to classify; stdin lines if empty")
    parser.add_argument("--context", default="",
                        help="extra words for the context rules, for "
                             "example a schedule name")
    parser.add_argument("--edition", default="2020",
                        help="edition basis recorded in each result")
    args = parser.parse_args(argv)
    items = args.items
    if not items:
        items = [line.strip() for line in sys.stdin if line.strip()]
    classifier = Classifier(load_data())
    for item in items:
        row = classifier.classify(item, context=args.context,
                                  edition=args.edition)
        sys.stdout.write(json.dumps(row, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
