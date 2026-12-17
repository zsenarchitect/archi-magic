# -*- coding: utf-8 -*-
"""am-rhino-model-health: READ-ONLY check of material texture paths (issue #292).

Run with the rhino-mcp tool run_python (CPython 3 inside Rhino). The tool injects __rhino_doc__.
The result is ONE output line that starts with RESULT_PREFIX. It changes nothing.

Use it after a texture repath and save. With "path", it reads the SAVED file from disk
(File3dm.Read), not the open document, so it shows what Rhino finds on the next open:
  - texture count and unique image files
  - texture paths outside the new folder
  - texture files that do not exist
  - image names that come from two different folders (they clash when copied into one folder)
  - embedded file count (0 after "-_SaveAs SaveTextures=No"; None when this Rhino cannot tell)
  - stale path text in the saved file bytes: hits of "UnpackedFiles" and of old folder names,
    in ASCII and UTF-16. GetTextures() shows only the legacy texture table. The render-material
    data can still hold the old paths. Every hit is a problem.
With "paths" (several saved files, one for each model), it checks each file and also lists the
image names that more than one model uses. A worksession (several models attached together) can
merge textures by file name, so a shared name can show another model's image.

Inputs: put a line `INPUTS = {...}` before this script.
  path         full path of the saved .3dm to check (default: the open document's materials)
  paths        list of saved .3dm files to check together (one for each model); replaces "path"
  folder       the texture folder that every path must start with (optional; "path" only)
  stale_text   extra text to find in the saved file bytes, for example the old folder NAME.
               "UnpackedFiles" is always searched.
  max_items    cap on listed paths per list (default 50)

Limit: the path lists come from the texture slots of each material (Material.GetTextures). They do
not walk render-content-only textures. The byte scan is the check for those. The pure functions
have no Rhino imports, so tests/test_rhino_texture_check.py loads this file with plain Python.
"""
import json
import ntpath
import os

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "
STALE_DEFAULT = ["UnpackedFiles"]
CHUNK = 8 * 1024 * 1024


def norm(path):
    """Windows path compare: same case, same separators, no trailing separator."""
    return ntpath.normcase(ntpath.normpath(path or "")).rstrip("\\")


def in_folder(path, folder):
    f = norm(folder)
    return bool(f) and norm(path).startswith(f + "\\")


def name_clashes(paths):
    """Image names (case-insensitive) that come from more than one folder. Sorted."""
    dirs = {}
    for p in paths:
        if not p:
            continue
        dirs.setdefault(ntpath.basename(norm(p)), set()).add(ntpath.dirname(norm(p)))
    return sorted(n for n, d in dirs.items() if len(d) > 1)


def summarize_textures(entries, folder, exists, embedded_count, max_items=50):
    """entries: list of {"material": name, "path": texture file path}.
    exists: function(path) -> bool. embedded_count: int or None."""
    paths = [e["path"] for e in entries if e.get("path")]
    unique = sorted(set(paths), key=norm)
    outside = [p for p in unique if folder and not in_folder(p, folder)]
    missing = [p for p in unique if not exists(p)]
    clashes = name_clashes(unique)
    problems = []
    if outside:
        problems.append("%d texture file(s) outside the folder" % len(outside))
    if missing:
        problems.append("%d texture file(s) missing" % len(missing))
    if embedded_count:
        problems.append("%d embedded file(s): Rhino unpacks them on open and repoints the textures" % embedded_count)
    return {
        "texture_count": len(paths),
        "unique_files": len(unique),
        "folder": folder or None,
        "outside_folder": {"count": len(outside), "paths": outside[:max_items]},
        "missing": {"count": len(missing), "paths": missing[:max_items]},
        "name_clashes": {"count": len(clashes), "names": clashes[:max_items]},
        "embedded_files": embedded_count,
        "ok": not problems,
        "problems": problems,
    }


def _needles(texts):
    """(text, kind, needle bytes) for each text, in UTF-8 and in UTF-16LE.
    The needle gets the same byte-level lower() as the file bytes in count_text_hits.
    Text-level lower() before the encode would miss non-ASCII names: bytes.lower() also
    changes UTF-16 high bytes in the A-Z range (for example many CJK characters)."""
    out = []
    for text in texts:
        if not text:
            continue
        out.append((text, "ascii", text.encode("utf-8").lower()))
        out.append((text, "utf16", text.encode("utf-16-le").lower()))
    return out


def count_text_hits(stream, texts, chunk=CHUNK):
    """Count hits of each text in a binary stream, in UTF-8 and UTF-16LE. ASCII letters match
    in any case; other letters must match the case given.
    It reads in chunks, so a large .3dm does not need to fit in memory.
    Returns {text: {"ascii": n, "utf16": n}}."""
    needles = _needles(texts)
    counts = dict((t, {"ascii": 0, "utf16": 0}) for t in texts if t)
    if not needles:
        return counts
    keep = max(len(n[2]) for n in needles) - 1
    tail = b""
    while True:
        block = stream.read(chunk)
        if not block:
            break
        buf = tail + block.lower()
        for text, kind, needle in needles:
            start = buf.find(needle)
            while start != -1:
                # A hit that ends inside the kept tail was counted with the previous chunk.
                if start + len(needle) > len(tail):
                    counts[text][kind] += 1
                start = buf.find(needle, start + 1)
        tail = buf[-keep:] if keep > 0 else b""
    return counts


def stale_problems(counts):
    """One problem line for each text with any hit in count_text_hits."""
    problems = []
    for text in sorted(counts):
        total = counts[text]["ascii"] + counts[text]["utf16"]
        if total:
            problems.append("%d hit(s) of '%s' in the saved file bytes: old paths are still in the file" % (total, text))
    return problems


def shared_names(paths_by_model, max_items=50):
    """paths_by_model: {model: [texture paths]}. Image names (case-insensitive) that more than
    one model uses. A worksession can resolve them to another model's image."""
    seen = {}
    for model, paths in paths_by_model.items():
        for p in paths:
            if p:
                seen.setdefault(ntpath.basename(norm(p)), set()).add(model)
    names = sorted(n for n, models in seen.items() if len(models) > 1)
    return {"count": len(names), "names": names[:max_items]}


def material_textures(material):
    """File names of a material's texture slots. Works with Material from a doc or a File3dm."""
    texs = []
    get_all = getattr(material, "GetTextures", None)
    if get_all is not None:
        texs = list(get_all() or [])
    else:
        for name in ("GetBitmapTexture", "GetBumpTexture", "GetEnvironmentTexture", "GetTransparencyTexture"):
            fn = getattr(material, name, None)
            t = fn() if fn is not None else None
            if t is not None:
                texs.append(t)
    return [t.FileName for t in texs if t is not None and t.FileName]


def embedded_file_count(f3dm):
    table = getattr(f3dm, "EmbeddedFiles", None)
    if table is None:
        return None
    count = getattr(table, "Count", None)
    if count is not None:
        return int(count)
    try:
        return len(list(table))
    except TypeError:
        return None


def read_saved(path):
    """Texture entries and embedded file count of a saved .3dm. Needs Rhino."""
    import Rhino
    f3dm = Rhino.FileIO.File3dm.Read(path)
    if f3dm is None:
        return None, None
    entries = []
    try:
        for m in f3dm.Materials:
            for p in material_textures(m):
                entries.append({"material": m.Name, "path": p})
        embedded = embedded_file_count(f3dm)
    finally:
        f3dm.Dispose()
    return entries, embedded


def check_saved(path, folder, stale_text, max_items, reader=read_saved):
    """Check one saved file. Returns (result, texture paths)."""
    if not os.path.exists(path):
        return {"status": "error", "error": "File not found: %s" % path, "ok": False}, []
    entries, embedded = reader(path)
    if entries is None:
        return {"status": "error", "ok": False,
                "error": "File3dm.Read returned None. Make the file local (not cloud-only) and try once more."}, []
    out = summarize_textures(entries, folder, os.path.exists, embedded, max_items)
    texts = list(STALE_DEFAULT)
    for t in stale_text:
        if t and t.lower() not in [x.lower() for x in texts]:
            texts.append(t)
    with open(path, "rb") as fh:
        hits = count_text_hits(fh, texts)
    out["stale_text_hits"] = hits
    stale = stale_problems(hits)
    if stale:
        out["problems"].extend(stale)
        out["ok"] = False
    out["status"] = "ok"
    out["source"] = path
    return out, [e["path"] for e in entries]


def check_many(paths, stale_text, max_items, reader=read_saved):
    files, by_model = [], {}
    for p in paths:
        result, tex_paths = check_saved(p, "", stale_text, max_items, reader)
        by_model[p] = tex_paths
        files.append(result)
    shared = shared_names(by_model, max_items)
    problems = []
    if shared["count"]:
        problems.append("%d image name(s) used by more than one model: a worksession can merge them by name" % shared["count"])
    return {"status": "ok", "files": files, "shared_names": shared, "problems": problems,
            "ok": not problems and all(f.get("ok") for f in files)}


def main(doc):
    path = INPUTS.get("path") or ""
    paths = list(INPUTS.get("paths") or [])
    folder = INPUTS.get("folder") or ""
    stale_text = list(INPUTS.get("stale_text") or [])
    max_items = int(INPUTS.get("max_items") or 50)
    if paths:
        return check_many(paths, stale_text, max_items)
    if path:
        return check_saved(path, folder, stale_text, max_items)[0]
    entries = []
    for m in doc.Materials:
        if m.IsDeleted:
            continue
        for p in material_textures(m):
            entries.append({"material": m.Name, "path": p})
    out = summarize_textures(entries, folder, os.path.exists, None, max_items)
    out["status"] = "ok"
    out["source"] = "open document"
    return out


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))
    except Exception as ex:  # report, never crash silently
        import traceback
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex),
                          "traceback": traceback.format_exc()}))
