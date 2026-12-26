# -*- coding: utf-8 -*-
"""Private-data scan for am-feedback drafts (issue #273).

Scans draft files before they go to the public archi-magic repo. The built-in
patterns live in private-patterns.txt next to this script, so no agent copies a
backslash through a shell. scan-private.ps1 is the same scan for computers
without Python; both read that file.

Usage:
    py -3 -I scan_private.py [--term TEXT ...] [--terms FILE] [--terms-regex FILE]
                             [--no-local-terms] DRAFT [DRAFT ...]
    py -3 -I scan_private.py --self-test

Inputs:
    --term TEXT        a project or client name from the session (fixed text).
    --terms FILE       one fixed term per line (case-insensitive, not a regex).
    --terms-regex FILE one regular expression per line (the local deny list format).
    The local deny list (ARCHI_MAGIC_PRIVATE_TERMS, else
    %LOCALAPPDATA%\\archi-magic\\private-terms.txt) is read as regexes when it
    exists, unless --no-local-terms is given. In all term files, blank lines and
    lines that start with "#" are skipped.

Short fixed terms (issue #700):
    A fixed term of 1 to 4 plain ASCII characters that starts and ends with a letter or a
    digit is a hit only as a word of its own: "Lee", "Lee's", "Lees", "a.lee", "lee_plan",
    "Lee2" and "LeePlan". Inside a longer word ("sleeve", "leeplan") it is a NOTE, not a hit.
    A longer term, and a term with other characters, is a hit everywhere.

Output and exit code (not the grep convention):
    <file>:<line>: <pattern name>   one line for each hit
    NOTE <file>:<line>: ...         a short term inside a longer word; read the line
    SCAN CLEAN: ...   exit 0  read every file, self-test passed, no hit
    SCAN HITS: ...    exit 1  at least one hit; fix the draft and scan again
    SCAN ERROR: ...   exit 2  a file, a term file or a pattern could not be used
A run that printed SCAN ERROR, or no SCAN line at all, is never clean.
A draft that hides a match behind percent-escapes, fullwidth characters or lookalike letters
is SCAN ERROR: retype it in plain text. A path split across two lines is a hit on its first
line; a key with its value on the next line is a hit on the key line.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import io
import os
import re
import sys
import unicodedata
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERN_FILE = os.path.join(HERE, "private-patterns.txt")
LINE_SPLIT = re.compile(r"\r\n|\n|\r")
# Text that is not plain text. The scan refuses such a file; it never removes the characters and
# goes on (a detector must not grow a normaliser). Refused:
#   - NUL and the other C0 control characters except tab, line feed, carriage return, and DEL
#     (UTF-16 or UTF-32 without a BOM read as UTF-8 is full of NUL);
#   - any character of Unicode category Cc (so also C1 controls), Cf (soft hyphen, zero-width,
#     direction controls, BOM inside the file, tag characters), Cs, Co, Cn, Zl or Zp;
#   - the invisible characters that are not in those categories: combining grapheme joiner,
#     Hangul fillers, Khmer inherent vowels and the variation selectors.
# U+200D (joiner) and U+FE0F (emoji variation selector) are refused too, so some emoji sequences
# give an error: the reason is named and the draft can drop the emoji. A no-break space (Zs),
# emoji without a joiner, CJK, accented letters and typographic quotes and dashes are fine.
# The class is written from code points, so this source file holds no raw invisible character.
# scan-private.ps1 applies the same rule.
_C0_CONTROLS = re.compile("[" + "".join("\\x%02x" % c for c in [*range(0, 9), 11, 12, *range(14, 32), 127]) + "]")
_INVISIBLE_RANGES = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x3164, 0x3164),
                     (0xFFA0, 0xFFA0), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
_INVISIBLE = re.compile("[" + "".join(re.escape(chr(a)) + "-" + re.escape(chr(b)) for a, b in _INVISIBLE_RANGES) + "]")
_REFUSED_CATEGORIES = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


def not_plain_text(text: str) -> bool:
    """True when the text holds a character that the scan refuses (see above)."""
    if _C0_CONTROLS.search(text):
        return True
    if text.isascii():
        return False
    if _INVISIBLE.search(text):
        return True
    return any(unicodedata.category(ch) in _REFUSED_CATEGORIES for ch in text if ord(ch) > 127)

# Text that the scan refuses by comparison, never by normalising (TODO-9969). fold_text() spells
# a draft the way a reader would: percent-decoding, NFKC compatibility folding, and the
# Cyrillic, Greek and Latin letters that look exactly like ASCII letters. The scan runs on the
# draft as written; when the folded text matches a rule the raw text does not, the run is an
# error, so the draft is retyped in plain text. The class is written from code points, so this
# source file holds no raw non-ASCII character. scan-private.ps1 applies the same rule.
# The map is the IDN-confusable subset that can spell a path, an address or a credential word:
# Cyrillic A B E K M H O P C T X Y I J S V and Ze (looks like 3), Greek O P N v X I K u t e n,
# the long s and the dotless i. A Cyrillic U looks like Y, not U, so it maps to Y: "/Ysers" is
# not a user path, and the fold does not pretend it is.
_CONFUSABLES = {
    0x0410: "A", 0x0430: "a", 0x0412: "B", 0x0432: "b", 0x0415: "E", 0x0435: "e",
    0x041A: "K", 0x043A: "k", 0x041C: "M", 0x043C: "m", 0x041D: "H", 0x043D: "h",
    0x041E: "O", 0x043E: "o", 0x0420: "P", 0x0440: "p", 0x0421: "C", 0x0441: "c",
    0x0422: "T", 0x0442: "t", 0x0425: "X", 0x0445: "x", 0x0423: "Y", 0x0443: "y",
    0x0406: "I", 0x0456: "i", 0x0408: "J", 0x0458: "j", 0x0405: "S", 0x0455: "s",
    0x0474: "V", 0x0475: "v", 0x0417: "3", 0x0437: "3",
    0x039F: "O", 0x03BF: "o", 0x03A1: "P", 0x03C1: "p", 0x039D: "N", 0x03BD: "v",
    0x03A7: "X", 0x03C7: "x", 0x0399: "I", 0x03B9: "i", 0x039A: "K", 0x03BA: "k",
    0x03BC: "u", 0x03C4: "t", 0x03B5: "e", 0x0397: "n", 0x03B7: "n", 0x03C5: "u",
    0x017F: "s", 0x0131: "i",
}
_CONFUSABLE_TABLE = {cp: ch for cp, ch in _CONFUSABLES.items()}
_PCT_RUN = re.compile(r"(?:%[0-9A-Fa-f]{2})+")


def _percent_decode(text: str) -> str:
    """Decode %XX runs, up to three rounds, so %252F is caught too. A run that decodes to a
    control character loses that character: %0A never smuggles a line break into the folded text."""
    for _ in range(3):
        def _dec(m: "re.Match") -> str:
            raw = m.group(0)
            data = bytes(int(raw[i + 1:i + 3], 16) for i in range(0, len(raw), 3))
            return "".join(ch for ch in data.decode("utf-8", "replace") if ord(ch) >= 32 and ord(ch) != 127)
        new = _PCT_RUN.sub(_dec, text)
        if new == text:
            return new
        text = new
    return text


def fold_text(text: str) -> str:
    """The text spelled the way a reader would: percent-decoded, NFKC-folded, lookalikes mapped."""
    return unicodedata.normalize("NFKC", _percent_decode(text)).translate(_CONFUSABLE_TABLE)


# A draft line longer than this is an error. Patterns cost time for each character, so the limit bounds
# the work; an ordinary line, even a long paragraph, is far shorter. scan-private.ps1 uses the same number.
MAX_LINE = 5000

EXIT_CLEAN = 0
EXIT_HITS = 1
EXIT_ERROR = 2


class ScanError(Exception):
    """A problem that makes the scan result unusable."""


def _utf8_stdout() -> None:
    # Isolated mode (-I) ignores PYTHONIOENCODING; reconfigure the streams here.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def read_text(path: str) -> str:
    """Read a UTF-8 file (a byte-order mark is allowed). Raise ScanError on any problem."""
    if not os.path.isfile(path):
        raise ScanError("not a file: %s" % path)
    try:
        with io.open(path, "rb") as fh:
            raw = fh.read()
    except (IOError, OSError) as exc:
        raise ScanError("cannot read %s (%s)" % (path, exc.__class__.__name__))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ScanError("not UTF-8 text: %s" % path)
    if not_plain_text(text):
        # Name the file and the reason, never the text.
        raise ScanError("control or invisible characters (not plain text) in %s" % path)
    return text


def split_lines(text: str) -> List[str]:
    return LINE_SPLIT.split(text)


def _term_lines(text: str) -> List[Tuple[int, str]]:
    out = []
    for n, line in enumerate(split_lines(text), 1):
        s = line.strip()
        if s and not s.startswith("#"):
            out.append((n, s))
    return out


KINDS = ("deny", "allow", "multiline")
# The path rules also run over the draft with its line breaks removed, so a path split across two
# lines is a hit. They are the only rules that run there: joining lines can only join a path.
PATH_RULES = frozenset(("user-profile-path", "home-path"))


def _rule_hash(rx_text: str) -> str:
    """First 16 hex characters of the SHA-256 of the regex text, as written in the file."""
    return hashlib.sha256(rx_text.encode("utf-8")).hexdigest()[:16]


def _unescape_canary(canary: str) -> str:
    """A multiline canary writes \\n for a line break and \\t for a tab."""
    return canary.replace("\\n", "\n").replace("\\t", "\t")


def load_patterns(path: str = PATTERN_FILE) -> Dict[str, list]:
    """Read the built-in patterns. Return {"deny": [...], "allow": [...], "multiline": [...]},
    each item (name, regex, canary). A multiline rule runs over the whole draft, not one line."""
    text = read_text(path)
    result = {kind: [] for kind in KINDS}
    pins = {}
    for n, line in enumerate(split_lines(text), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) == 4 and parts[0] == "pin" and parts[1] in KINDS:
            if parts[1] in pins:
                raise ScanError("pattern file has more than one pin line for %s" % parts[1])
            pins[parts[1]] = (parts[2], parts[3])
            continue
        if len(parts) != 4 or parts[0] not in result:
            raise ScanError("pattern file line %d is not 'kind<TAB>name<TAB>regex<TAB>canary'" % n)
        kind, name, rx, canary = parts
        try:
            compiled = re.compile(rx, re.IGNORECASE)
        except re.error as exc:
            raise ScanError("pattern file line %d does not compile (%s)" % (n, exc))
        result[kind].append((name, compiled, canary))
    if not result["deny"]:
        raise ScanError("pattern file has no deny pattern")
    check_pin(pins, result)
    return result


def check_pin(pins: Dict[str, Tuple[str, str]], rules: Dict[str, list]) -> None:
    """Each pin line names every rule of its kind as name=hash. A file whose rules differ from the
    pin in name or in regex text is an error: a lost rule, a gained allow rule and a weakened deny
    regex are all caught, not just a renamed rule."""
    if not pins:
        raise ScanError("pattern file has no pin line")
    for kind, items in rules.items():
        if not items:
            if kind in pins:
                raise ScanError("pattern file pins a %s rule but has none" % kind)
            continue
        if kind not in pins:
            raise ScanError("pattern file has no pin line for %s" % kind)
        count, joined = pins[kind]
        entries = [x for x in joined.split(",") if x]
        if not count.isdigit() or int(count) != len(entries) or len(set(entries)) != len(entries):
            raise ScanError("pin count does not match its rule list")
        pinned = {}
        for entry in entries:
            if "=" not in entry:
                raise ScanError("pin line for %s is not name=hash pairs" % kind)
            name, digest = entry.split("=", 1)
            pinned[name] = digest
        actual = [(name, _rule_hash(rx.pattern)) for name, rx, _canary in items]
        if len(set(name for name, _digest in actual)) != len(actual):
            raise ScanError("pattern file has a rule name twice")
        lost = [name for name in pinned if name not in [n for n, _digest in actual]]
        if lost:
            raise ScanError("pattern file lost rule(s) named in its pin: %s" % ", ".join(lost))
        extra = [name for name, _digest in actual if name not in pinned]
        if extra:
            raise ScanError("pattern file has rule(s) that its pin does not name: %s" % ", ".join(extra))
        bad = [name for name, digest in actual if pinned[name] != digest]
        if bad:
            raise ScanError("pattern file rule(s) do not match their pin: %s" % ", ".join(bad))


def load_fixed_terms(path: str) -> List[Tuple[str, str]]:
    """Fixed terms from a file. Return [(label, term)]. A trailing backslash is plain text."""
    return [("term file line %d" % n, s) for n, s in _term_lines(read_text(path))]


def load_regex_terms(path: str, label: str) -> List[Tuple[str, "re.Pattern"]]:
    """Regex terms (local deny list format). A bad line is a ScanError that names the line, not the term."""
    out = []
    for n, s in _term_lines(read_text(path)):
        try:
            out.append(("%s line %d" % (label, n), re.compile(s, re.IGNORECASE)))
        except re.error:
            raise ScanError("%s line %d is not a valid regular expression" % (label, n))
    return out


SHORT_TERM = re.compile(r"[A-Za-z0-9](?:[\x20-\x7e]{0,2}[A-Za-z0-9])?\Z")


def _is_letter(ch: str) -> bool:
    """A letter with an upper and a lower case. A Chinese character next to a name is a word limit."""
    return ch.upper() != ch.lower()


def _own_word(text: str, start: int, end: int) -> bool:
    """True when text[start:end] is a word of its own, also as a plural or as a part of CamelCase."""
    before = text[start - 1] if start else ""
    left = not before or not _is_letter(before) or (
        before == before.lower() and text[start] != text[start].lower())
    if not left:
        return False
    def right(at: int) -> bool:
        after = text[at] if at < len(text) else ""
        return not after or not _is_letter(after) or (
            text[at - 1] == text[at - 1].lower() and after != after.lower())
    return right(end) or (text[end] in "sS" and right(end + 1))


def match_term(term: str, line: str) -> str:
    """"hit", "inside" (a short term that is only a part of longer words) or ""."""
    low, key = line.casefold(), term.casefold()
    if key not in low:
        return ""
    if not SHORT_TERM.match(term):
        return "hit"
    # The folded line too: casefold() spells the sharp s as "ss".
    for text in (line, low):
        for m in re.finditer("(?=(%s))" % re.escape(term), text, re.IGNORECASE):
            if _own_word(text, m.start(1), m.end(1)):
                return "hit"
    return "inside"


def scan_line(line: str, patterns: Dict[str, list], fixed: List[Tuple[str, str]], regexes: list) -> List[str]:
    """Return the names of everything that matches one line."""
    hits = []
    masked = line
    for _name, rx, _canary in patterns["allow"]:
        masked = rx.sub(lambda m: " " * len(m.group(0)), masked)
    for name, rx, _canary in patterns["deny"]:
        if rx.search(masked):
            hits.append(name)
    for label, term in fixed:
        if match_term(term, line) == "hit":
            hits.append(label)
    for label, rx in regexes:
        if rx.search(line):
            hits.append(label)
    return hits


def _masked(text: str, patterns: Dict[str, list]) -> str:
    """The text with every allow match blanked, at the same length, so text next to it is scanned."""
    masked = text
    for _name, rx, _canary in patterns["allow"]:
        masked = rx.sub(lambda m: " " * len(m.group(0)), masked)
    return masked


def _path_matches(text: str, patterns: Dict[str, list]) -> List[Tuple[str, int]]:
    """(rule name, match start offset) for every match of the path rules on the text. Offsets are
    the same as in the unmasked text: masking blanks at the same length. Every match, not just
    the first: a split path later in the draft must not hide behind an earlier one."""
    masked = _masked(text, patterns)
    out = []
    for name, rx, _canary in patterns["deny"]:
        if name in PATH_RULES:
            for m in rx.finditer(masked):
                out.append((name, m.start()))
    return out


def _line_starts(text: str) -> List[int]:
    """Offsets where each line starts, for mapping a match offset to a line number."""
    starts = [0]
    for m in re.finditer(r"\r\n|\n|\r", text):
        starts.append(m.end())
    return starts


def _line_of(starts: List[int], offset: int) -> int:
    return bisect.bisect_right(starts, offset)


def check_folded(texts: List[Tuple[str, str]], patterns: Dict[str, list],
                 fixed: List[Tuple[str, str]], regexes: list) -> None:
    """Refuse a draft whose folded spelling matches a rule the raw text does not. The scan never
    runs on the folded text as if it were the draft; a folded-only match is an error, so the
    draft is retyped in plain text. Raises ScanError."""
    for path, text in texts:
        lines = split_lines(text)
        for n, line in enumerate(lines, 1):
            folded = fold_text(line)
            if folded != line:
                raw = set(scan_line(line, patterns, fixed, regexes))
                extra = sorted(set(scan_line(folded, patterns, fixed, regexes)) - raw)
                if extra:
                    raise ScanError("line %d of %s holds encoded, fullwidth or lookalike characters "
                                    "that hide a match (%s)" % (n, path, ", ".join(extra)))
        # A path split across lines, spelled with lookalikes: fold the joined text and compare
        # only the path rules.
        joined = "".join(lines)
        folded_joined = fold_text(joined)
        if folded_joined != joined:
            raw = set(name for name, _off in _path_matches(joined, patterns))
            extra = sorted(set(name for name, _off in _path_matches(folded_joined, patterns)) - raw)
            if extra:
                raise ScanError("a path split across lines in %s holds encoded, fullwidth or lookalike "
                                "characters that hide a match (%s)" % (path, ", ".join(extra)))


def self_test(patterns: Dict[str, list], fixed=None, regexes=None) -> None:
    """Prove that each pattern works on a known line. Raise ScanError when one does not."""
    fixed = fixed or []
    regexes = regexes or []
    for name, _rx, canary in patterns["deny"]:
        if name not in scan_line(canary, patterns, [], []):
            raise ScanError("self-test: pattern '%s' missed its test line" % name)
    for name, _rx, canary in patterns["allow"]:
        found = scan_line(canary, patterns, [], [])
        if found:
            raise ScanError("self-test: allowed text '%s' still gives a hit (%s)" % (name, ", ".join(found)))
    for name, rx, canary in patterns["multiline"]:
        if not rx.search(_unescape_canary(canary)):
            raise ScanError("self-test: pattern '%s' missed its test line" % name)
    if scan_line("plain text with no private data", patterns, [], []):
        raise ScanError("self-test: a plain line gives a hit")
    for label, term in fixed:
        if label not in scan_line("x " + term + " x", patterns, fixed, []):
            raise ScanError("self-test: %s does not match itself" % label)
    for term, line, want in (("Lee", "a sleeve", "inside"), ("Lee", "see Lee's plan", "hit"),
                             ("Lee", "a.lee and lee_plan", "hit"), ("Leeds", "xleedsx", "hit")):
        if match_term(term, line) != want:
            raise ScanError("self-test: the short-term rule is wrong")


def default_local_terms() -> Optional[str]:
    env = os.environ.get("ARCHI_MAGIC_PRIVATE_TERMS")
    if env:
        return env
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return os.path.join(base, "archi-magic", "private-terms.txt")
    return None


def run(argv=None, out=None) -> int:
    """Run the scan. Any failure that is not a plain hit becomes SCAN ERROR (never SCAN CLEAN).

    The error line names only the exception class: its message could hold draft text.
    """
    out = out or sys.stdout
    try:
        return _run(argv, out)
    except SystemExit:
        raise
    except BaseException as exc:  # fail closed: a crash must never read as clean
        try:
            out.write("SCAN ERROR: internal error (%s). This is not a clean scan.\n" % exc.__class__.__name__)
        except Exception:
            pass
        return EXIT_ERROR


def _run(argv, out) -> int:
    ap = argparse.ArgumentParser(description="Scan am-feedback drafts for private data.")
    ap.add_argument("drafts", nargs="*", help="draft files to scan")
    ap.add_argument("--term", action="append", default=[], help="a fixed term, for example a project name")
    ap.add_argument("--terms", action="append", default=[], help="file with one fixed term per line")
    ap.add_argument("--terms-regex", action="append", default=[], help="file with one regex per line")
    ap.add_argument("--no-local-terms", action="store_true", help="do not read the local deny list")
    ap.add_argument("--self-test", action="store_true", help="only prove that the patterns work")
    args = ap.parse_args(argv)

    def say(text):
        out.write(text + "\n")

    try:
        patterns = load_patterns(PATTERN_FILE)
        fixed = [("term %d" % (i + 1), t.strip()) for i, t in enumerate(args.term) if t.strip()]
        for p in args.terms:
            fixed.extend(("%s (%s)" % (label, os.path.basename(p)), t) for label, t in load_fixed_terms(p))
        regexes = []
        for p in args.terms_regex:
            regexes.extend(load_regex_terms(p, "regex file %s" % os.path.basename(p)))
        local_note = "local deny list: not used"
        if not args.no_local_terms:
            local = default_local_terms()
            if local and os.path.isfile(local):
                found = load_regex_terms(local, "local deny list")
                regexes.extend(found)
                local_note = "local deny list: %d pattern(s)" % len(found)
            else:
                local_note = "local deny list: none"
        self_test(patterns, fixed, regexes)
        if args.self_test:
            say("SELF-TEST OK: %d built-in pattern(s), %d allow rule(s), %d multi-line rule(s)" % (
                len(patterns["deny"]), len(patterns["allow"]), len(patterns["multiline"])))
            return EXIT_CLEAN
        if not args.drafts:
            raise ScanError("no draft file given")
        texts = []
        for path in args.drafts:
            text = read_text(path)
            if not text.strip():
                raise ScanError("empty file: %s" % path)
            for n, line in enumerate(split_lines(text), 1):
                if len(line) > MAX_LINE:
                    # Never cut the line and scan the rest: the part that is not scanned could hold the secret.
                    raise ScanError("line %d of %s is longer than %d characters" % (n, path, MAX_LINE))
            texts.append((path, text))
        # Refuse a draft that hides a match behind an encoding or a lookalike, before any hit
        # is printed: a refused run prints only the error.
        check_folded(texts, patterns, fixed, regexes)
    except ScanError as exc:
        say("SCAN ERROR: %s. This is not a clean scan." % exc)
        return EXIT_ERROR

    hits = 0
    for path, text in texts:
        lines = split_lines(text)
        seen = set()
        for n, line in enumerate(lines, 1):
            for name in scan_line(line, patterns, fixed, regexes):
                if (n, name) in seen:
                    continue
                seen.add((n, name))
                say("%s:%d: %s" % (path, n, name))
                hits += 1
            for label, term in fixed:
                if match_term(term, line) == "inside":
                    say("NOTE %s:%d: %s is only inside a longer word (not counted)" % (path, n, label))
        # A path split across two lines: the joined text holds it, the lines do not. The hit is
        # reported on the line where the path starts; a path that already hit on its own line is
        # not reported twice.
        joined = "".join(lines)
        joined_starts = [0]
        for line in lines:
            joined_starts.append(joined_starts[-1] + len(line))
        for name, offset in _path_matches(joined, patterns):
            n = _line_of(joined_starts, offset)
            if (n, name) in seen:
                continue
            seen.add((n, name))
            say("%s:%d: %s" % (path, n, name))
            hits += 1
        # A key with its value on the next line: the rule runs over the whole draft.
        starts = _line_starts(text)
        for name, rx, _canary in patterns["multiline"]:
            for m in rx.finditer(text):
                n = _line_of(starts, m.start())
                if (n, name) in seen:
                    continue
                seen.add((n, name))
                say("%s:%d: %s" % (path, n, name))
                hits += 1
    summary = "%d file(s), %d built-in pattern(s), %d fixed term(s), %d regex term(s), %d multi-line rule(s), %s, self-test passed" % (
        len(texts), len(patterns["deny"]), len(fixed), len(regexes), len(patterns["multiline"]), local_note)
    if hits:
        say("SCAN HITS: %d hit(s) in %s. Fix the drafts and scan again." % (hits, summary))
        return EXIT_HITS
    say("SCAN CLEAN: %s" % summary)
    return EXIT_CLEAN


def main(argv=None) -> int:
    _utf8_stdout()
    try:
        return run(argv)
    except SystemExit as exc:  # argparse usage error
        if exc.code not in (0, None):
            sys.stdout.write("SCAN ERROR: bad arguments. This is not a clean scan.\n")
            return EXIT_ERROR
        return EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main())
