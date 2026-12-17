"""Find the source page for every listed sheet across many folders, including pages inside
combined (multi-page) PDFs. Writes a page plan that compile_set.py --plan builds from.

Usage:
  python find_sources.py --check
  python find_sources.py <sheets.json> --folder <dir> [--folder <dir> ...] --plan <plan.json>
         [--prefer <dir> [--prefer-prefix A,G,T | --prefer-prefix *]] [--skip-dir NAME ...]
         [--skip-file TEXT ...] [--max-mb N] [--cache <file> | --no-cache]
         [--no-combined] [--no-text] [--workers N] [--trust title-block|bookmark]
         [--source-map "<value>=<folder or file>" ...]
  python find_sources.py <sheets.json> --add-to-plan <plan.json> --folder <new dir> [...]

--source-map: sheets.json items with a "source" value (read_sheet_list.py --source-col) are taken
  only from the folder or file mapped to that value. Not there: MISSING plus NOT IN NAMED SOURCE.
  A value with no map stops the run (exit 2, SOURCE NOT MAPPED).
--add-to-plan: scan only the given folders and add the listed sheets that the plan does not have,
  at their list positions (ADDED TO PLAN). Old entries stay as they are. Writes back to the plan
  (or to --plan).

Rules (fixed, so every package is found the same way):
- Folders are scanned with all subfolders. Folder names that contain a --skip-dir word are left out
  (default: archive, superseded, superceded, combined, specification, __macosx).
- A file matches a sheet when its name holds the sheet number anywhere, for example
  "A-101 PLAN.pdf", "Firm_Project - Sheet - M-101 - PLAN.pdf", "FS1-0 PLAN.pdf" (for FS1.0),
  "P-900 PLAN.pdf" (for P-900.00), "TA-101M PLAN.pdf". Spaces, "-" and "." in numbers are ignored.
- A single-sheet PDF with no listed number in its name is matched only by its own bookmark.
- Two or more single-sheet PDFs with one sheet number in the name, in one folder or with different
  titles, are checked against their title blocks (needs pdfplumber). A title block that shows a
  different listed number moves the file to that number (NUMBER FROM TITLE BLOCK). A title block
  that cannot be read gives SAME NUMBER, CHECK. Title blocks that agree keep newest-wins.
- A multi-page PDF is a combined PDF. Each page gets a sheet from the PDF's own bookmarks and
  from its title block (bottom-right quarter, needs pdfplumber). A bookmark sheet that points to
  more than one page is a group label and is not used. The title block number is the listed
  number next to a "SHEET", "DRAWING" or "DWG" label; with no label, the biggest listed number
  (not sure when there are two or more: READ BY TITLE BLOCK (CHECK)). When a sure title block
  and the bookmark differ, the title block wins (--trust bookmark: the bookmark wins) and the
  script prints BOOKMARK MISMATCH. It also prints PAGE WITH TWO BOOKMARKS, BOOKMARK WITHOUT PAGE,
  SHEET ON TWO PAGES, and for each combined PDF that gives pages a COMBINED count line and an
  UNUSED line for each page that no listed sheet takes. A page between two pages that are
  consecutive in the list gets the missing sheet by position.
- A page from a combined PDF loses to any other source of that sheet in the combined PDF's own
  folder or its subfolders: a combined PDF there was made from those files later, so its date is
  the date it was combined, not the date the sheet changed.
- Then the newest file (modified time) wins. With --prefer, a sheet takes the newest single-sheet
  PDF in the --prefer folder (or its subfolders) first, when that folder has one. --prefer-prefix
  limits this to some prefixes; "*" or no --prefer-prefix means every prefix.
- Bookmark: "<SHEET> <TITLE>", upper case, single spaces. The title is the text after the sheet
  number in the file name (single PDFs) or in the source bookmark (combined pages). With neither,
  the title from the drawing list is used and title_from says "drawing list".
- Page counts, bookmarks and title block words are cached in a JSON file (default: next to the
  plan), keyed by path, size and modified time. A second run on the same folders is fast.
- --max-mb N leaves out PDFs bigger than N MB without opening them (NOT READ (over N MB)).
Exit codes: 0 ok, 2 bad arguments, 3 pypdf missing.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also under python -I


def isolated_hint(packages, no_user_site=None, user_site=None):
    """Issue #254: `python -I` (or -s) does not read the per-user packages folder, where
    `pip install --user` puts packages. If one of the packages is there, return a message
    that names the cause. Else return "". This function is in each script, not in a shared
    module, because -I also removes the script folder from sys.path. The arguments are for tests."""
    if no_user_site is None:
        no_user_site = bool(sys.flags.no_user_site)
    if not no_user_site:
        return ""
    if user_site is None:
        try:
            import site
            user_site = site.getusersitepackages()
        except Exception:  # no user site on this Python: there is nothing to name
            return ""
    if not user_site or not os.path.isdir(user_site):
        return ""
    found = [p for p in packages
             if os.path.isdir(os.path.join(user_site, p)) or os.path.isfile(os.path.join(user_site, p + ".py"))]
    if not found:
        return ""
    return ("ISOLATED-MODE: %s is installed for this user in %s, but Python runs in isolated mode "
            "(-I or -s), so it cannot see that folder.\n"
            "Run this script again without -I and -s. Give file paths as arguments, and do not run it "
            "from the folder that holds the input files." % (", ".join(found), user_site))


def missing_message(package):
    hint = isolated_hint([package])
    msg = "%s is missing. Install it with: python -m pip install --user %s" % (package, package)
    return msg + ("\n" + hint if hint else "")

SKIP_DIRS = ("archive", "superseded", "superceded", "combined", "specification", "__macosx")
TOK = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,3})\s?-?\s?(\d{1,4})(?:[.\-](\d{1,2}))?([A-Z])?(?![0-9A-Za-z])", re.I)
TITLE_TOK = re.compile(r"^([A-Z]{1,3})-?(\d{1,4})(?:[.\-](\d{1,2}))?([A-Z])?$", re.I)
LABEL_TOK = re.compile(r"^(SHEET|DRAWING|DWG)\b", re.I)
CACHE_NAME = "find_sources_cache.json"
CACHE_V = 2  # 2: bookmarks without a page are kept; title block words have a position and labels


def long_path(p):
    """Windows paths over 260 characters need the \\\\?\\ prefix."""
    p = os.path.abspath(p)
    if os.name == "nt" and not p.startswith("\\\\?\\"):
        return "\\\\?\\" + p
    return p


def norm(s):
    return re.sub(r"[\s\-\.]", "", s or "").upper()


def sheet_key(s):
    """The sheet number as it goes in the bookmark: list text without spaces, upper case."""
    return re.sub(r"\s+", "", s).upper()


def clean_title(t):
    t = re.sub(r"^[\s_\-]+", "", t or "")
    return re.sub(r"\s+", " ", t).strip().upper()


def find_sheet(text, want):
    """Return (listed sheet, title after the number) for the first listed sheet number in text.
    Pure logic, used by the tests."""
    sh, title, _ = find_sheet_raw(text, want)
    return sh, title


def find_sheet_raw(text, want):
    """As find_sheet, plus the number as the text writes it ("XX1-0" for the listed "XX1.0")."""
    for m in TOK.finditer(text):
        letters, digits, sub, suffix = m.group(1).upper(), m.group(2), m.group(3), (m.group(4) or "").upper()
        base = letters + digits
        options = []
        if sub:
            options.append(base + sub + suffix)
        options += [base + suffix, base] if suffix else [base]
        options.append(base + "00")
        for k in options:
            if k in want:
                return want[k], clean_title(text[m.end():]), re.sub(r"\s+", "", m.group(0)).upper()
    return None, None, None


class Cache(object):
    """Page counts, bookmarks and title block words per file, keyed by path, size and mtime."""

    def __init__(self, path=None):
        self.path, self.data, self.hits, self.misses, self.seen = path, {}, 0, 0, set()
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.data = json.load(fh)
            except Exception:
                self.data = {}

    @staticmethod
    def key(path):
        st = os.stat(long_path(path))
        return "%s|%d|%d" % (os.path.normcase(os.path.abspath(path)), st.st_size, int(st.st_mtime))

    def entry(self, path):
        e = self.data.setdefault(self.key(path), {})
        if e and e.get("v") != CACHE_V:
            e.clear()  # an entry from an older version of this script: read the file again
        return e

    def save(self):
        if not self.path:
            return
        live = {k: v for k, v in self.data.items() if v}
        tmp = self.path + ".partial"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(live, fh, ensure_ascii=False)
        os.replace(tmp, self.path)


def read_pdf(path, cache):
    """Return (page count, [[bookmark title, page index], ...]). -1 pages = not readable. A
    bookmark with no page has page index -1. Cached."""
    e = cache.entry(path)
    first = path not in cache.seen
    cache.seen.add(path)
    if "pages" in e:
        cache.hits += first
        return e["pages"], e.get("outline", [])
    cache.misses += 1
    from pypdf import PdfReader
    outline = []
    try:
        r = PdfReader(long_path(path))
        n = len(r.pages)
    except Exception:
        e["pages"], e["v"] = -1, CACHE_V
        return -1, []

    def walk(ol):
        for o in ol:
            if isinstance(o, list):
                walk(o)
                continue
            try:
                pg = r.get_destination_page_number(o)
            except Exception:
                pg = None
            outline.append([getattr(o, "title", "") or "", -1 if pg is None else pg])
    try:
        walk(r.outline)
    except Exception:
        pass
    e["pages"], e["outline"], e["v"] = n, outline, CACHE_V
    return n, outline


def match_outline(n, outline, want):
    """Pure logic: map page index -> (sheet, title) from bookmarks (group labels removed)."""
    got = {}
    for title, pg in outline:
        sh, t = find_sheet(title, want)
        if sh and 0 <= pg < n:
            got.setdefault(pg, (sh, t))
    count = collections.Counter(v[0] for v in got.values())
    return {k: v for k, v in got.items() if count[v[0]] == 1}


def outline_by_page(n, outline, want):
    """Pure logic for combined PDFs. Returns ({page: [(sheet, title, number as written), ...]},
    {sheet: (title, number as written)} for every sheet bookmark, including ones with no page).
    A sheet whose bookmarks point to two or more pages is a group label and is not used."""
    pages_of, first = collections.defaultdict(set), {}
    rows = []
    for title, pg in outline:
        sh, t, raw = find_sheet_raw(title, want)
        if not sh:
            continue
        first.setdefault(sh, (t, raw))
        if 0 <= pg < n:
            pages_of[sh].add(pg)
            rows.append((pg, sh, t, raw))
    by_page = collections.defaultdict(list)
    for pg, sh, t, raw in rows:
        if len(pages_of[sh]) == 1 and sh not in [b[0] for b in by_page[pg]]:
            by_page[pg].append((sh, t, raw))
    named = {sh: v for sh, v in first.items() if len(pages_of.get(sh, ())) <= 1}
    return dict(by_page), named


def resolve_page(bms, tb_sheet, sure, trust="title-block"):
    """Pure logic: the sheet of one page in a combined PDF. bms: [(sheet, ...)] bookmarks on the
    page. tb_sheet, sure: the title block read. Returns (sheet or None, how, check)."""
    names = [b[0] for b in bms]
    if tb_sheet and sure and trust == "title-block":
        return tb_sheet, ("bookmark" if tb_sheet in names else "title block"), False
    if names:
        return (tb_sheet if tb_sheet in names else names[0]), "bookmark", False
    if tb_sheet:
        return tb_sheet, "title block", not sure
    return None, None, False


def title_block_tokens(args):
    """Words that look like a sheet number in the bottom-right quarter of one page, with their font
    size and position, plus label words ("SHEET", "DRAWING", "DWG"). Runs in a worker. Returns
    (path, index, [[text, size, x0, top] or [text, size, x0, top, "label"], ...]) or (path, index, None)."""
    path, index = args[0], args[1]
    try:
        import logging
        logging.disable(logging.CRITICAL)
        import pdfplumber
        with pdfplumber.open(long_path(path), pages=[index + 1]) as pdf:
            pg = pdf.pages[0]
            x0, top, x1, bottom = pg.bbox
            box = (x0 + (x1 - x0) * 0.6, top + (bottom - top) * 0.5, x1, bottom)
            words = pg.within_bbox(box).extract_words(extra_attrs=["size"])
    except Exception:
        return path, index, None
    out = []
    for w in words:
        t = w["text"].strip().strip(",;:()")
        pos = [float(w["size"]), round(float(w["x0"]), 1), round(float(w["top"]), 1)]
        if TITLE_TOK.match(t):
            out.append([t] + pos)
        elif LABEL_TOK.match(t):
            out.append([t] + pos + ["label"])
    return path, index, out


def pick_title_block_ex(tokens, want):
    """Pure logic. Returns (listed sheet or None, sure). A listed number next to a "SHEET",
    "DRAWING" or "DWG" label wins, also over a bigger number (for example in a key plan). With no
    label, one listed number is sure; with two or more, the biggest wins but is not sure.
    Tokens from an old cache have no position: [text, size]."""
    cands, labels = [], []
    for tok in tokens or []:
        if len(tok) > 4 and tok[4] == "label":
            labels.append((tok[2], tok[3]))
            continue
        sh, _ = find_sheet(tok[0], want)
        if sh:
            cands.append((sh, tok[1], tok[2] if len(tok) > 3 else None, tok[3] if len(tok) > 3 else None))
    if not cands:
        return None, False
    near = []
    for sh, size, x, top in cands:
        if x is None:
            continue
        for lx, ltop in labels:
            d = ((x - lx) ** 2 + (top - ltop) ** 2) ** 0.5
            if d <= 5 * max(size, 8):
                near.append((d, -size, sh))
    if near:
        return min(near)[2], True
    best = max(cands, key=lambda c: c[1])
    return best[0], len({c[0] for c in cands}) == 1


def pick_title_block(tokens, want):
    """Pure logic: the listed sheet number of the title block (see pick_title_block_ex)."""
    return pick_title_block_ex(tokens, want)[0]


def biggest_number(tokens):
    """Pure logic: the biggest sheet-number-like text on the page, listed or not, or None."""
    nums = [t for t in tokens or [] if not (len(t) > 4 and t[4] == "label")]
    return max(nums, key=lambda t: t[1])[0].upper() if nums else None


def read_title_blocks(todo, cache, workers=0):
    """todo: [(path, page index)]. Returns {(path, index): tokens or None}. Uses the cache first.
    Raises ImportError when pdfplumber is missing and something must be read."""
    got, need = {}, []
    for path, i in todo:
        tb = cache.entry(path).get("tb", {})
        if str(i) in tb:
            got[(path, i)] = tb[str(i)]
        else:
            need.append((path, i))
    if not need:
        return got
    import pdfplumber  # noqa: F401
    if len(need) == 1 or workers == 1:
        results = map(title_block_tokens, need)
    else:
        from concurrent.futures import ProcessPoolExecutor
        ex = ProcessPoolExecutor(max_workers=workers or min(12, os.cpu_count() or 1))
        results = list(ex.map(title_block_tokens, need, chunksize=2))
        ex.shutdown()
    for path, i, toks in results:
        got[(path, i)] = toks
        if toks is not None:
            cache.entry(path).setdefault("tb", {})[str(i)] = toks
    return got


def fill_by_position(pages, order):
    """Pure logic. pages: {index: sheet or None}. A page with no sheet between two pages whose
    sheets are two apart in the list order gets the sheet in between. Returns {index: sheet}."""
    pos = {s: i for i, s in enumerate(order)}
    added = {}
    for i in sorted(pages):
        if pages[i]:
            continue
        a, b = pages.get(i - 1), pages.get(i + 1)
        if a in pos and b in pos and pos[b] - pos[a] == 2:
            added[i] = order[pos[a] + 1]
    return added


def keep_dir(path, skip_dirs, keep=()):
    """Pure logic: False for a folder whose name holds a --skip-dir word, unless the folder is, holds
    or is inside a folder in keep (a --source-map folder: the user named it, so it is never skipped)."""
    name = os.path.basename(path.rstrip("\\/")).lower()
    if not any(s in name for s in skip_dirs):
        return True
    return any(inside(k, path) or inside(path, k) for k in keep)


def scan(folders, want, skip_dirs, skip_files, cache=None, max_mb=0, keep=()):
    """Return single-sheet candidates {sheet: [..]}, combined PDF paths, names not read, names with
    no number (bookmark only) and files over --max-mb. keep: folders never skipped."""
    cache = cache or Cache()
    single, combined, unread, bookmark_only, too_big = collections.defaultdict(list), [], [], [], []
    keep = [k if os.path.isdir(k) else os.path.dirname(k) for k in keep]
    seen = set()
    for root in folders:
        walk = [(os.path.dirname(root), [], [os.path.basename(root)])] if os.path.isfile(root) else os.walk(root)
        for dp, dn, fn in walk:
            dn[:] = [d for d in dn if keep_dir(os.path.join(dp, d), skip_dirs, keep)]
            for f in fn:
                if not f.lower().endswith(".pdf") or any(s.lower() in f.lower() for s in skip_files):
                    continue
                full = os.path.join(dp, f)
                if os.path.normcase(os.path.abspath(full)) in seen:
                    continue  # reached from two folders
                seen.add(os.path.normcase(os.path.abspath(full)))
                if max_mb and os.path.getsize(long_path(full)) > max_mb * 1e6:
                    too_big.append(full)
                    continue
                n, _ = read_pdf(full, cache)
                if n > 1:
                    combined.append(full)
                    continue
                if n != 1:
                    unread.append(full)
                    continue
                sh, title, raw = find_sheet_raw(f[:-4], want)
                if not sh:
                    bookmark_only.append(full)  # no number in the name: trust only its own bookmark
                    continue
                single[sh].append({"kind": "single", "file": full, "page": 0, "title": title, "number": raw,
                                   "mtime": os.path.getmtime(long_path(full)), "how": "file name"})
    return single, combined, unread, bookmark_only, too_big


def same_number_groups(single):
    """Pure logic: files to check by title block. A sheet number with two or more single PDFs in one
    folder, or with different titles, is checked; plain versions in other folders are not."""
    todo = []
    for sh, cands in single.items():
        if len(cands) < 2:
            continue
        dirs = collections.Counter(os.path.normcase(os.path.dirname(c["file"])) for c in cands)
        titles = {c.get("title") or "" for c in cands}
        if max(dirs.values()) > 1 or len(titles) > 1:
            todo += [c["file"] for c in cands]
    return todo


def renumber_by_title_block(single, tb):
    """Pure logic. single: {sheet: [cand]}. tb: {file: sheet from its title block, or None when it
    could not be read}, only for files that were checked. A file whose title block shows another
    listed sheet moves to that sheet. Returns (single, moved [(file, from, to)], check [(sheet, files)])."""
    out, moved, check = collections.defaultdict(list), [], []
    for sh, cands in single.items():
        unknown = []
        for c in cands:
            if c["file"] not in tb:
                out[sh].append(c)
                continue
            t = tb[c["file"]]
            if t and t != sh:
                out[t].append(dict(c, how="title block", name_sheet=sheet_key(sh),
                                   note="file name says %s, title block says %s" % (sheet_key(sh), sheet_key(t))))
                moved.append((c["file"], sheet_key(sh), sheet_key(t)))
                continue
            if not t:
                unknown.append(c["file"])
            out[sh].append(c)
        if unknown:
            check.append((sheet_key(sh), [c["file"] for c in cands if c["file"] in tb]))
    return out, moved, check


def inside(child_dir, parent_dir):
    c = os.path.normcase(os.path.abspath(child_dir))
    p = os.path.normcase(os.path.abspath(parent_dir))
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def drop_compiled(cands):
    """Pure logic: remove combined-PDF pages that have another source in their own folder tree."""
    keep = []
    for c in cands:
        if c["kind"] == "page":
            home = os.path.dirname(c["file"])
            if any(o["file"] != c["file"] and inside(os.path.dirname(o["file"]), home) for o in cands):
                continue
        keep.append(c)
    return keep


def parse_prefixes(text):
    """'A,G' -> {'A', 'G'}. '*' or '' -> None (every prefix)."""
    got = {p.strip().upper() for p in (text or "").split(",") if p.strip()}
    return None if not got or "*" in got else got


def prefix_of(sheet):
    m = re.match(r"[A-Za-z]+", sheet.strip())
    return m.group().upper() if m else ""


def in_source(path, source):
    """True when path is the source file, or is in the source folder or its subfolders."""
    if os.path.splitext(source)[1].lower() == ".pdf":
        return os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(source))
    return inside(os.path.dirname(path), source)


def parse_source_map(items):
    """'CD #3=C:\\x' -> {'CD #3': 'C:\\x'}. Keys compare without case and outer spaces."""
    out = {}
    for it in items or []:
        if "=" not in it:
            raise ValueError("a --source-map is VALUE=FOLDER or VALUE=FILE: " + it)
        k, v = it.split("=", 1)
        from winpath import windows_path
        out[k.strip().upper()] = windows_path(v.strip().strip('"'))
    return out


def choose(sheets, single, pages, prefer, prefer_prefix, sources=None):
    """Pure logic: pick one source per listed sheet. prefer_prefix None = every prefix.
    sources: {SOURCE VALUE: folder or file}. A sheet with a "source" value in the list is taken
    only from that source, never from another one. Returns (plan, missing)."""
    plan, missing = [], []
    for s in sheets:
        sh = s["sheet"]
        everything = single.get(sh, []) + pages.get(sh, [])
        named = (s.get("source") or "").strip()
        if named and sources is not None:
            where = sources[named.upper()]
            others = [c for c in everything if not in_source(c["file"], where)]
            everything = [c for c in everything if in_source(c["file"], where)]
            if not everything:
                missing.append({"sheet": sheet_key(sh), "list_title": (s.get("title") or "").strip(),
                                "group": s.get("group", ""),
                                "not_in_named_source": {"source": named, "path": where,
                                                        "found_in": sorted({c["file"] for c in others})}})
                continue
        kept = drop_compiled(everything)
        # dropped compiled pages stay at the end, only for the "not used" list
        cands = sorted(kept, key=lambda c: -c["mtime"]) + sorted([c for c in everything if c not in kept], key=lambda c: -c["mtime"])
        if prefer and not named and (prefer_prefix is None or prefix_of(sh) in prefer_prefix):
            first = [c for c in cands if c["kind"] == "single" and inside(os.path.dirname(c["file"]), prefer)]
            cands = first[:1] + [c for c in cands if c not in first[:1]]
        if not cands:
            missing.append({"sheet": sheet_key(sh), "list_title": (s.get("title") or "").strip(), "group": s.get("group", "")})
            continue
        pick = cands[0]
        title, frm = pick.get("title"), "file name" if pick["kind"] == "single" else "source bookmark"
        if not title:
            title, frm = clean_title(s.get("title", "")), "drawing list"
        entry = {"sheet": sheet_key(sh), "list_title": (s.get("title") or "").strip(), "group": s.get("group", ""),
                 "bookmark": (sheet_key(sh) + " " + title).strip(), "title_from": frm,
                 "kind": pick["kind"], "how": pick["how"], "file": pick["file"], "page": pick["page"],
                 "mtime": datetime.datetime.fromtimestamp(pick["mtime"]).strftime("%Y-%m-%d %H:%M"),
                 "not_used": [{"file": c["file"], "page": c["page"],
                               "mtime": datetime.datetime.fromtimestamp(c["mtime"]).strftime("%Y-%m-%d %H:%M")}
                              for c in cands[1:]]}
        if pick.get("note"):
            entry["note"] = pick["note"]
        if pick.get("check"):
            entry["check"] = True
        if pick.get("number") and pick["number"] != sheet_key(sh):
            entry["number_in_source"] = pick["number"]
        if named and sources is not None:
            entry["source_from_list"] = named
        if (s.get("list_name") or "").strip():
            entry["list_name"] = s["list_name"].strip()
        plan.append(entry)
    return plan, missing


def merge_plan(old_plan, new_entries, order):
    """Pure logic for --add-to-plan. Old entries stay as they are. Entries go in list order
    (order: sheet numbers). An old entry whose sheet is no longer listed stays after the entry
    that came before it. Returns (plan, [old entries not in the list])."""
    old_by = {norm(p["sheet"]): p for p in old_plan}
    new_by = {norm(p["sheet"]): p for p in new_entries}
    out, seen = [], set()
    for s in order:
        k = norm(s)
        if k in seen:
            continue
        p = old_by.get(k) or new_by.get(k)
        if p:
            out.append(p)
            seen.add(k)
    orphans = [p for p in old_plan if norm(p["sheet"]) not in seen]
    for p in orphans:
        prev = old_plan.index(p) - 1
        while prev >= 0 and old_plan[prev] not in out:
            prev -= 1
        out.insert(out.index(old_plan[prev]) + 1 if prev >= 0 else 0, p)
    return out, orphans


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("sheets", nargs="?")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--folder", action="append", default=[])
    ap.add_argument("--plan")
    ap.add_argument("--add-to-plan", help="existing plan: keep its entries, add only sheets it does not have")
    ap.add_argument("--prefer")
    ap.add_argument("--prefer-prefix", default="", help="A,G,T or * (default with --prefer: every prefix)")
    ap.add_argument("--source-map", action="append", default=[],
                    help='"<source value in the list>=<folder or file>" (repeat for each value)')
    ap.add_argument("--trust", choices=("title-block", "bookmark"), default=None,
                    help="which one wins on a combined PDF page when they differ (default: title-block)")
    ap.add_argument("--skip-dir", action="append", default=[])
    ap.add_argument("--skip-file", action="append", default=[])
    ap.add_argument("--max-mb", type=float, default=0, help="leave out PDFs bigger than this, unopened")
    ap.add_argument("--cache", help="cache file (default: %s next to the plan)" % CACHE_NAME)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--no-combined", action="store_true")
    ap.add_argument("--no-text", action="store_true")
    ap.add_argument("--workers", type=int, default=0)
    a = ap.parse_args(argv)
    from winpath import fix_args  # Git Bash /c/... paths on Windows
    fix_args(a, ("sheets", "folder", "plan", "add_to_plan", "prefer", "cache"))
    for stream in (sys.stdout, sys.stderr):  # file names can hold characters the Windows console code page lacks
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        import pypdf  # noqa: F401
    except ImportError:
        print(missing_message("pypdf"))
        return 3
    if a.check:
        import pypdf
        print("pypdf", pypdf.__version__)
        try:
            import pdfplumber
            print("pdfplumber", pdfplumber.__version__)
        except ImportError:
            print("pdfplumber missing (optional: reads sheet numbers from title blocks)")
            hint = isolated_hint(["pdfplumber"])
            if hint:
                print(hint)
        return 0
    a.plan = a.plan or a.add_to_plan
    try:
        sources = parse_source_map(a.source_map)
    except ValueError as e:
        print(e)
        return 2
    if not (a.sheets and (a.folder or sources) and a.plan):
        ap.print_usage()
        return 2
    import logging
    logging.disable(logging.CRITICAL)
    with open(a.sheets, encoding="utf-8") as fh:
        sheets = json.load(fh)
    old = None
    new_sources = dict(sources)
    if a.add_to_plan:
        with open(a.add_to_plan, encoding="utf-8") as fh:
            old = json.load(fh)
        # The options of the first scan stay, unless this run gives new ones.
        sources = dict(old.get("source_map") or {}, **new_sources)
        a.prefer = a.prefer or old.get("prefer") or None
        if not a.prefer_prefix and old.get("prefer_prefix"):
            a.prefer_prefix = ",".join(old["prefer_prefix"])
        a.trust = a.trust or old.get("trust")
    a.trust = a.trust or "title-block"
    values = collections.Counter((s.get("source") or "").strip() for s in sheets if (s.get("source") or "").strip())
    unmapped = sorted(v for v in values if v.upper() not in sources)
    if values and unmapped:
        for v in unmapped:
            print("SOURCE NOT MAPPED  %s  (%d sheets). Add --source-map \"%s=<folder or file>\"." % (v, values[v], v))
        return 2
    folders = list(a.folder)
    for p in new_sources.values():  # with --add-to-plan, only the new map entries are scanned
        if not any(inside(p if os.path.isdir(p) else os.path.dirname(p), f) for f in a.folder):
            folders.append(p)
    want = {norm(s["sheet"]): s["sheet"] for s in sheets}
    order = [s["sheet"] for s in sheets]
    skip_dirs = tuple(SKIP_DIRS) + tuple(x.lower() for x in a.skip_dir)
    cache = Cache(None if a.no_cache else (a.cache or os.path.join(os.path.dirname(os.path.abspath(a.plan)), CACHE_NAME)))
    single, combined, unread, bookmark_only, too_big = scan(folders, want, skip_dirs, a.skip_file, cache, a.max_mb,
                                                            keep=list(sources.values()))

    found, todo, named_bm = {}, [], {}
    if not a.no_combined:
        for path in combined + bookmark_only:
            n, outline = read_pdf(path, cache)
            if path in combined:
                found[path], named_bm[path] = outline_by_page(n, outline, want)
                todo += [(path, i) for i in range(n)]
            else:
                bm = match_outline(n, outline, want)
                found[path] = {i: [bm[i] + (None,)] for i in bm}
    same = same_number_groups(single)
    todo += [(f, 0) for f in same]
    tokens = {}
    if todo and not a.no_text:
        try:
            tokens = read_title_blocks(todo, cache, a.workers)
        except ImportError:
            print("NOTE      pdfplumber missing: title blocks are not read; bookmarks are not checked")
    single, moved, check = renumber_by_title_block(
        single, {f: pick_title_block(tokens.get((f, 0)), want) for f in same})

    pages = collections.defaultdict(list)
    resolved, mismatch, two, no_page, twice_in_file = {}, [], [], [], []
    for path, by_page in found.items():
        mt = os.path.getmtime(long_path(path))
        if path not in combined:  # one-page PDF with no number in its name: its own bookmark only
            for i, bms in by_page.items():
                sh, t, raw = bms[0]
                pages[sh].append({"kind": "page", "file": path, "page": i, "title": t, "mtime": mt, "how": "bookmark"})
            continue
        n = read_pdf(path, cache)[0]
        res = {}
        for i in range(n):
            bms = by_page.get(i, [])
            tsh, sure = pick_title_block_ex(tokens.get((path, i)), want)
            names = [b[0] for b in bms]
            if len(names) > 1:
                two.append((path, i, names))
            for nm in names:  # every bookmark on the page that the title block contradicts
                if tsh and nm != tsh and (sure or tsh not in names):
                    mismatch.append((path, i, nm, tsh, sure))
            sh, how, chk = resolve_page(bms, tsh, sure, a.trust)
            res[i] = (sh, how, chk)
        for i, sh in fill_by_position({i: v[0] for i, v in res.items()}, order).items():
            res[i] = (sh, "position", False)
        resolved[path] = res
        on_pages = collections.defaultdict(list)
        for i, (sh, how, chk) in res.items():
            if sh:
                on_pages[sh].append(i)
        for sh, idx in on_pages.items():
            if len(idx) > 1:
                twice_in_file.append((path, sh, idx))
        for sh in named_bm[path]:
            if sh not in on_pages:
                no_page.append((path, sh))
        for i, (sh, how, chk) in res.items():
            if not sh:
                continue
            t, raw = named_bm[path].get(sh, (None, None))
            c = {"kind": "page", "file": path, "page": i, "title": t, "mtime": mt, "how": how, "number": raw}
            if chk:
                c["check"] = True
            pages[sh].append(c)

    prefixes = parse_prefixes(a.prefer_prefix)
    use = sheets
    if old is not None:
        have = {norm(p["sheet"]) for p in old["plan"]}
        use = [s for s in sheets if norm(s["sheet"]) not in have]
    plan, missing = choose(use, single, pages, a.prefer, prefixes, sources if values else None)
    added, orphans = [], []
    if old is not None:
        added = plan
        plan, orphans = merge_plan(old["plan"], added, order)
        folders = list(dict.fromkeys(list(old.get("folders", [])) + folders))
        unread = list(dict.fromkeys(list(old.get("unread", [])) + unread))
        too_big = list(dict.fromkeys(list(old.get("too_big", [])) + too_big))
    used = collections.Counter((p["file"], p["page"]) for p in plan)
    twice = [k for k, v in used.items() if v > 1]
    try:
        cache.save()
    except OSError as e:
        print("NOTE      cache not saved: %s" % e)
    with open(a.plan, "w", encoding="utf-8") as fh:
        json.dump({"plan": plan, "missing": missing, "order": [sheet_key(s["sheet"]) for s in sheets],
                   "folders": folders, "unread": unread, "too_big": too_big, "prefer": a.prefer or "",
                   "prefer_prefix": sorted(prefixes) if prefixes is not None else ["*"],
                   "trust": a.trust, "source_map": {k: v for k, v in sources.items()}},
                  fh, indent=1, ensure_ascii=False)

    new = added if old is not None else plan
    print("LISTED    %d" % len(sheets))
    print("FOUND     %d  (single PDFs %d, pages from combined PDFs %d)" % (
        len(plan), sum(p["kind"] == "single" for p in plan), sum(p["kind"] == "page" for p in plan)))
    by = collections.Counter((p["kind"], os.path.dirname(p["file"]) if p["kind"] == "single" else p["file"]) for p in new)
    for (kind, where), n in sorted(by.items(), key=lambda x: -x[1]):
        print("SOURCE    %4d  %-6s %s" % (n, kind, where))
    for v in sorted(values, key=str.upper):
        print("SOURCE FROM LIST  %s -> %s: %d sheets" % (v, sources[v.upper()], values[v]))
    for p in added:
        print("ADDED TO PLAN  %s <- %s p%d" % (p["sheet"], os.path.basename(p["file"]), p["page"] + 1))
    for p in orphans:
        print("IN PLAN NOT IN LIST  %s (kept)" % p["sheet"])
    for p in new:
        if p["how"] in ("title block", "position") and p["kind"] == "page":
            tag = p["how"].upper() + (" (CHECK)" if p.get("check") else "")
            print("READ BY %-11s %s  %s p%d" % (tag, p["sheet"], os.path.basename(p["file"]), p["page"] + 1))
    for p in new:
        if p.get("number_in_source"):
            print("NUMBER FORMAT DIFFERS  %s: source says %s" % (p["sheet"], p["number_in_source"]))
    for path, i, bm, tsh, sure in mismatch:
        print("BOOKMARK MISMATCH  %s p%d: bookmark %s, title block %s%s" % (
            os.path.basename(path), i + 1, sheet_key(bm), sheet_key(tsh), "" if sure else " (title block not sure)"))
    for path, i, names in two:
        print("PAGE WITH TWO BOOKMARKS  %s p%d: %s" % (os.path.basename(path), i + 1, ", ".join(sheet_key(x) for x in names)))
    for path, sh in no_page:
        print("BOOKMARK WITHOUT PAGE  %s: %s" % (os.path.basename(path), sheet_key(sh)))
    for path, sh, idx in twice_in_file:
        print("SHEET ON TWO PAGES  %s: %s on %s" % (os.path.basename(path), sheet_key(sh), ", ".join("p%d" % (i + 1) for i in idx)))
    for f, frm, to in moved:
        print("NUMBER FROM TITLE BLOCK  %s -> %s (file name says %s)" % (os.path.basename(f), to, frm))
    for sh, files in check:
        print("SAME NUMBER, CHECK  %s: title block not read in %s; newest used" % (
            sh, ", ".join(os.path.basename(f) for f in files)))
    for m in missing:
        print("MISSING   %s %s" % (m["sheet"], m["list_title"]))
        nn = m.get("not_in_named_source")
        if nn:
            print("NOT IN NAMED SOURCE  %s (%s); found in: %s" % (
                m["sheet"], nn["source"], ", ".join(nn["found_in"]) or "no other folder"))
    plan_files = collections.defaultdict(set)
    for p in plan:
        if p["kind"] == "page":
            plan_files[p["file"]].add(p["page"])
    plan_sheets = {p["sheet"]: p["file"] for p in plan}
    for path in combined:
        if path not in plan_files or path not in resolved:
            continue
        res, mine = resolved[path], plan_files[path]
        other = [i for i, v in res.items() if i not in mine and v[0] and plan_sheets.get(sheet_key(v[0])) not in (None, path)]
        unused = [i for i in sorted(res) if i not in mine and i not in other]
        print("COMBINED  %s: %d pages, %d used, %d from other sources, %d unused" % (
            os.path.basename(path), len(res), len(mine), len(other), len(unused)))
        for i in unused:
            sh = res[i][0]
            label = sheet_key(sh) if sh else (biggest_number(tokens.get((path, i))) or "-")
            print("UNUSED    %s p%d %s" % (os.path.basename(path), i + 1, label))
    for k in twice:
        print("PAGE USED TWICE  %s p%d" % (k[0], k[1] + 1))
    for u in unread:
        print("NOT READ  " + u)
    for u in too_big:
        print("NOT READ (over %g MB)  %s" % (a.max_mb, u))
    if cache.path:
        print("CACHE     %d files reused, %d read  (%s)" % (cache.hits, cache.misses, cache.path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
