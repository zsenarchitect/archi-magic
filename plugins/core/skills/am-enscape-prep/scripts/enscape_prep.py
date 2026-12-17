#!/usr/bin/env python3
"""am-enscape-prep: host-side Enscape render preparation checks.

Enscape has no public API to start a render. This script never starts
Enscape and never talks to Revit or Rhino. It works on plain JSON
inventories that a host-side step exports, plus Settings Preset JSON
files that the user exports from Enscape by hand.

What it does:
  audit-materials   Material name keyword audit and texture path audit.
  audit-views       Render view list audit (names, hosts, preset links).
  audit-assets      Asset inventory audit (AssetID, placeholder counts).
  preset-validate   Structural check of one Settings Preset JSON file.
  preset-compare    Key-by-key difference of two preset JSON files.
  preset-make       New preset file from a real exported sample preset.
  preset-distribute Copy a checked preset file to target folders.
  checklist         Pre-batch-render checklist over all of the above.

Rules:
  - Output files are new files only. The script never overwrites.
  - A preset is made from a real exported sample only. The preset
    schema has no official documentation, so the script refuses to
    invent keys. It only changes leaf values that the sample has.
  - Texture paths are checked on this computer. An imported texture
    is not stored inside the host project file, so a path that does
    not resolve here is a render fault, not a detail.

Exit codes: 0 pass or done, 1 fail findings or preset difference,
2 bad input or arguments, 3 output file exists.

Python 3, standard library only.
"""

import argparse
import copy
import json
import os
import re
import shutil
import sys

SCRIPT_VERSION = "2026-12-16"

# Material name keywords. Enscape changes how a material renders when
# the material name holds one of these words. This is the documented
# example set this skill checks. It may not be the full vendor list.
KEYWORDS = {
    "Water": "renders as water",
    "Grass": "renders as grass",
    "Emissive": "renders as a light source surface",
    "Glass": "renders as glass",
    "Chrome": "renders as polished chrome metal",
}

SEVERITIES = ("BAD", "WARN", "INFO")
GUID_RE = re.compile(
    r"^\{?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}?$"
)
ABS_PATH_RE = re.compile(r"^([A-Za-z]:[\\/]|\\\\|/)")


class PrepError(Exception):
    """Bad input. The message names the bad value."""

    def __init__(self, message, code=2):
        Exception.__init__(self, message)
        self.code = code


def finding(check, severity, subject, detail):
    return {
        "check": check,
        "severity": severity,
        "count": 1,
        "subject": subject,
        "detail": detail,
    }


def status_of(findings):
    severities = [f["severity"] for f in findings]
    if "BAD" in severities:
        return "fail"
    if "WARN" in severities:
        return "warn"
    return "pass"


def counts_of(findings):
    counts = {"BAD": 0, "WARN": 0, "INFO": 0}
    for item in findings:
        counts[item["severity"]] += 1
    return counts


def report(command, findings, extra=None):
    out = {
        "skill": "am-enscape-prep",
        "script_version": SCRIPT_VERSION,
        "command": command,
        "status": status_of(findings),
        "counts": counts_of(findings),
        "findings": findings,
    }
    if extra:
        out.update(extra)
    return out


def load_json(path):
    """Read one JSON file. Return (data, duplicate_key_paths)."""
    duplicates = []

    def hook(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                duplicates.append(key)
            obj[key] = value
        return obj

    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise PrepError("cannot read %s: %s" % (path, exc))
    try:
        data = json.loads(text, object_pairs_hook=hook)
    except ValueError as exc:
        raise PrepError("%s is not valid JSON: %s" % (path, exc))
    return data, duplicates


def inventory_items(data, key, path):
    """Accept a JSON list, or an object that holds the list under key."""
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get(key), list):
        items = data[key]
    else:
        raise PrepError(
            "%s must be a JSON list, or an object with a '%s' list"
            % (path, key)
        )
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise PrepError("%s item %d is not an object" % (path, index))
    return items


def require_name(item, where):
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        raise PrepError("%s has no non-empty 'name' text" % where)
    return name.strip()


def name_tokens(name):
    """Split a material name into words, camelCase parts included."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    return [t for t in re.split(r"[^A-Za-z]+", spaced) if t]


def keyword_hits(name):
    """Return (exact keyword words, keywords hidden inside a word)."""
    tokens = [t.lower() for t in name_tokens(name)]
    exact = []
    hidden = []
    for keyword in KEYWORDS:
        low = keyword.lower()
        if low in tokens:
            exact.append(keyword)
        elif low in name.lower():
            hidden.append(keyword)
    return exact, hidden


def texture_paths_of(material):
    """Collect texture paths from the shapes host exports use."""
    paths = []
    for key in ("textures", "texture_paths"):
        value = material.get(key)
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, str):
                    paths.append(entry)
                elif isinstance(entry, dict):
                    paths.append(entry.get("path", ""))
    single = material.get("texture")
    if isinstance(single, str):
        paths.append(single)
    slots = material.get("slots")
    if isinstance(slots, list):
        for slot in slots:
            if isinstance(slot, dict) and "path" in slot:
                paths.append(slot.get("path") or "")
    return paths


def path_resolves(path, texture_roots, exists_fn):
    if os.path.isabs(path):
        return bool(exists_fn(path))
    candidates = [path]
    for root in texture_roots:
        candidates.append(os.path.join(root, path))
    return any(exists_fn(candidate) for candidate in candidates)


def is_temp_path(path):
    segments = [s.lower() for s in re.split(r"[\\/]+", path) if s]
    return "temp" in segments or "tmp" in segments


def audit_materials(materials, texture_roots=(), exists_fn=os.path.exists):
    findings = []
    seen = {}
    texture_total = 0
    for index, material in enumerate(materials):
        name = require_name(material, "material %d" % index)
        if name.lower() in seen:
            findings.append(finding(
                "duplicate-material-name", "WARN", name,
                "Two materials share this name. Keyword and texture "
                "results cannot tell them apart."))
        seen[name.lower()] = True
        exact, hidden = keyword_hits(name)
        for keyword in exact:
            findings.append(finding(
                "keyword-material", "WARN", name,
                "The name holds the keyword '%s'. Enscape %s. "
                "Confirm that this effect is wanted."
                % (keyword, KEYWORDS[keyword])))
        for keyword in hidden:
            findings.append(finding(
                "possible-keyword-material", "WARN", name,
                "The name holds '%s' inside a longer word. Enscape "
                "may still apply the keyword effect. Confirm the "
                "render result in Enscape." % keyword))
        for raw in texture_paths_of(material):
            texture_total += 1
            path = raw.strip() if isinstance(raw, str) else ""
            if not path:
                findings.append(finding(
                    "empty-texture-path", "BAD", name,
                    "A texture slot has no path. The texture is not "
                    "stored in the project file, so it cannot render."))
                continue
            if is_temp_path(path):
                findings.append(finding(
                    "temp-texture-path", "WARN", name,
                    "Texture path '%s' sits in a temp folder. Temp "
                    "files get deleted, and the texture then breaks."
                    % path))
            if not path_resolves(path, texture_roots, exists_fn):
                findings.append(finding(
                    "missing-texture", "BAD", name,
                    "Texture path '%s' does not resolve on this "
                    "computer. Imported textures are not stored in "
                    "the project file. Fix the path or the shared "
                    "texture folder first." % path))
    extra = {
        "materials_checked": len(materials),
        "textures_checked": texture_total,
        "keywords_checked": sorted(KEYWORDS),
        "note": "The keyword set is the documented example set. "
                "It may not be the full vendor list.",
    }
    return findings, extra


def audit_views(views, prefix=None):
    findings = []
    if not views:
        findings.append(finding(
            "no-render-views", "BAD", "views",
            "The view list is empty. Batch Render has nothing to do."))
    seen = {}
    linked = 0
    for index, view in enumerate(views):
        name = require_name(view, "view %d" % index)
        if name.lower() in seen:
            findings.append(finding(
                "duplicate-view-name", "BAD", name,
                "Two render views share this name. Batch output "
                "files can overwrite each other."))
        seen[name.lower()] = True
        host = view.get("host")
        if host is not None and host not in ("revit", "rhino", "sketchup"):
            findings.append(finding(
                "unknown-view-host", "WARN", name,
                "Host '%s' is not revit, rhino or sketchup." % host))
        if prefix and not name.startswith(prefix):
            findings.append(finding(
                "view-name-prefix", "WARN", name,
                "The view name does not start with '%s'." % prefix))
        preset = view.get("preset")
        if isinstance(preset, str) and preset.strip():
            linked += 1
        focal = view.get("focal_length_mm")
        if focal is not None:
            if not isinstance(focal, (int, float)) or focal <= 0:
                findings.append(finding(
                    "bad-focal-length", "WARN", name,
                    "focal_length_mm '%s' is not a positive number."
                    % focal))
    if views and 0 < linked < len(views):
        findings.append(finding(
            "mixed-preset-links", "WARN", "views",
            "%d of %d views link a Settings Preset. The rest use "
            "the global settings. Confirm that this mix is wanted."
            % (linked, len(views))))
    elif views and linked == 0:
        findings.append(finding(
            "no-preset-links", "INFO", "views",
            "No view links a Settings Preset. Batch Render uses "
            "the global settings for every view."))
    extra = {
        "views_checked": len(views),
        "views_with_preset_link": linked,
    }
    return findings, extra


def asset_id_of(asset):
    for key in ("asset_id", "AssetID", "enscape_asset_id"):
        value = asset.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def placeholder_count_of(asset):
    for key in ("placeholder_count", "instances", "count"):
        value = asset.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def audit_assets(assets):
    findings = []
    by_id = {}
    placeholder_total = 0
    for index, asset in enumerate(assets):
        name = require_name(asset, "asset %d" % index)
        host = asset.get("host") or "revit"
        asset_id = asset_id_of(asset)
        if not asset_id:
            if host == "rhino":
                findings.append(finding(
                    "asset-id-not-exposed", "WARN", name,
                    "No AssetID is listed. In Rhino the asset GUID "
                    "is not exposed in block user text, so this "
                    "inventory can only use the block name."))
            else:
                findings.append(finding(
                    "missing-asset-id", "BAD", name,
                    "No Enscape AssetID is listed. In Revit the "
                    "asset family carries a readable AssetID "
                    "parameter. Read it again in the host."))
        else:
            if not GUID_RE.match(asset_id):
                findings.append(finding(
                    "asset-id-not-guid", "WARN", name,
                    "AssetID '%s' is not GUID-shaped. Confirm the "
                    "value in the host." % asset_id))
            by_id.setdefault(asset_id.lower(), []).append(name)
        count = placeholder_count_of(asset)
        if count is None:
            findings.append(finding(
                "placeholder-count-unknown", "WARN", name,
                "No placeholder instance count is listed."))
        elif count <= 0:
            findings.append(finding(
                "no-placeholder-instance", "WARN", name,
                "The placeholder count is %d. The asset is in the "
                "inventory but no instance sits in the model."
                % count))
        else:
            placeholder_total += count
    for asset_id, names in sorted(by_id.items()):
        unique = sorted(set(names))
        if len(unique) > 1:
            findings.append(finding(
                "shared-asset-id", "WARN", ", ".join(unique),
                "One AssetID is listed for more than one asset "
                "name. Confirm which name is right."))
    extra = {
        "assets_checked": len(assets),
        "assets_with_id": sum(1 for a in assets if asset_id_of(a)),
        "placeholder_instances": placeholder_total,
    }
    return findings, extra


def preset_leaves(data, prefix=""):
    """Flatten a preset into {dotted key path: leaf value}."""
    leaves = {}
    if isinstance(data, dict):
        for key in sorted(data):
            path = "%s.%s" % (prefix, key) if prefix else key
            leaves.update(preset_leaves(data[key], path))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            leaves.update(preset_leaves(value, "%s[%d]" % (prefix, index)))
    else:
        leaves[prefix] = data
    return leaves


def validate_preset(data, duplicates=()):
    findings = []
    for key in duplicates:
        findings.append(finding(
            "preset-duplicate-key", "BAD", key,
            "The preset JSON holds the key '%s' more than once. "
            "Only one value can win, and tools disagree on which."
            % key))
    if not isinstance(data, dict):
        findings.append(finding(
            "preset-not-object", "BAD", "preset",
            "A Settings Preset file must hold one JSON object at "
            "the top level. This file does not."))
        return findings, {"top_keys": [], "leaf_count": 0}
    if not data:
        findings.append(finding(
            "preset-empty", "BAD", "preset",
            "The preset object is empty. It sets nothing."))
    leaves = preset_leaves(data)
    for path, value in sorted(leaves.items()):
        if isinstance(value, str) and ABS_PATH_RE.match(value.strip()):
            findings.append(finding(
                "preset-absolute-path", "WARN", path,
                "The value '%s' is an absolute path. It breaks on "
                "another computer. Confirm that Enscape needs it."
                % value.strip()))
    extra = {
        "top_keys": sorted(data.keys()),
        "leaf_count": len(leaves),
        "note": "Structural check only. The preset schema has no "
                "official documentation. A real exported sample "
                "from the same Enscape version is the reference. "
                "A version upgrade can change the format.",
    }
    return findings, extra


def compare_presets(first, second):
    leaves_a = preset_leaves(first)
    leaves_b = preset_leaves(second)
    differences = []
    for path in sorted(set(leaves_a) | set(leaves_b)):
        if path not in leaves_b:
            differences.append({"path": path, "kind": "removed",
                                "a": leaves_a[path], "b": None})
        elif path not in leaves_a:
            differences.append({"path": path, "kind": "added",
                                "a": None, "b": leaves_b[path]})
        elif leaves_a[path] != leaves_b[path]:
            differences.append({"path": path, "kind": "changed",
                                "a": leaves_a[path], "b": leaves_b[path]})
    return differences


def coerce_value(text, current, path):
    if isinstance(current, bool):
        low = text.strip().lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no"):
            return False
        raise PrepError(
            "value for '%s' must be true or false, not '%s'"
            % (path, text))
    if isinstance(current, int):
        try:
            return int(text)
        except ValueError:
            raise PrepError(
                "value for '%s' must be a whole number, not '%s'"
                % (path, text))
    if isinstance(current, float):
        try:
            return float(text)
        except ValueError:
            raise PrepError(
                "value for '%s' must be a number, not '%s'"
                % (path, text))
    if current is None:
        raise PrepError(
            "'%s' is null in the sample. Its type is unknown, so "
            "this script does not change it." % path)
    return text


def apply_sets(sample, sets):
    """Return a new preset dict. sets is a list of 'path=value'."""
    if not isinstance(sample, dict) or not sample:
        raise PrepError(
            "the sample preset must be a non-empty JSON object. "
            "Export a real preset from Enscape first.")
    result = copy.deepcopy(sample)
    applied = []
    for entry in sets:
        if "=" not in entry:
            raise PrepError("--set needs path=value, not '%s'" % entry)
        path, text = entry.split("=", 1)
        keys = [k for k in path.split(".") if k]
        if not keys:
            raise PrepError("--set path is empty in '%s'" % entry)
        node = result
        for key in keys[:-1]:
            if not isinstance(node, dict) or key not in node:
                raise PrepError(
                    "key path '%s' is not in the sample preset. "
                    "This script does not invent preset keys, "
                    "because the schema is not documented." % path)
            node = node[key]
        leaf = keys[-1]
        if not isinstance(node, dict) or leaf not in node:
            raise PrepError(
                "key path '%s' is not in the sample preset. "
                "This script does not invent preset keys, "
                "because the schema is not documented." % path)
        current = node[leaf]
        if isinstance(current, (dict, list)):
            raise PrepError(
                "'%s' holds a group of values in the sample. "
                "Set one leaf value at a time." % path)
        node[leaf] = coerce_value(text, current, path)
        applied.append({"path": path, "old": current, "new": node[leaf]})
    return result, applied


def write_new_json(path, data):
    if os.path.exists(path):
        raise PrepError(
            "output file '%s' already exists. Use a new name. "
            "This script never overwrites." % path, code=3)
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise PrepError("output folder '%s' does not exist" % folder)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def emit(result, out_path):
    if out_path and os.path.exists(out_path):
        raise PrepError(
            "output file '%s' already exists. Use a new name. "
            "This script never overwrites." % out_path, code=3)
    text = json.dumps(result, indent=2, sort_keys=True)
    print(text)
    if out_path:
        write_new_json(out_path, result)


def exit_for(result):
    return 1 if result["status"] == "fail" else 0


def cmd_audit_materials(args):
    data, _ = load_json(args.materials)
    materials = inventory_items(data, "materials", args.materials)
    findings, extra = audit_materials(materials, args.texture_root)
    result = report("audit-materials", findings, extra)
    emit(result, args.out)
    return exit_for(result)


def cmd_audit_views(args):
    data, _ = load_json(args.views)
    views = inventory_items(data, "views", args.views)
    findings, extra = audit_views(views, args.prefix)
    result = report("audit-views", findings, extra)
    emit(result, args.out)
    return exit_for(result)


def cmd_audit_assets(args):
    data, _ = load_json(args.assets)
    assets = inventory_items(data, "assets", args.assets)
    findings, extra = audit_assets(assets)
    result = report("audit-assets", findings, extra)
    emit(result, args.out)
    return exit_for(result)


def cmd_preset_validate(args):
    data, duplicates = load_json(args.preset)
    findings, extra = validate_preset(data, duplicates)
    result = report("preset-validate", findings, extra)
    emit(result, args.out)
    return exit_for(result)


def cmd_preset_compare(args):
    first, dup_a = load_json(args.a)
    second, dup_b = load_json(args.b)
    findings = []
    for label, data, duplicates in (("a", first, dup_a),
                                    ("b", second, dup_b)):
        sub, _ = validate_preset(data, duplicates)
        for item in sub:
            item = dict(item)
            item["subject"] = "%s: %s" % (label, item["subject"])
            findings.append(item)
    differences = compare_presets(first, second)
    result = report("preset-compare", findings, {
        "same": not differences,
        "differences": differences,
    })
    emit(result, args.out)
    if result["status"] == "fail":
        return 1
    return 1 if differences else 0


def cmd_preset_make(args):
    if args.report and os.path.exists(args.report):
        raise PrepError(
            "output file '%s' already exists. Use a new name. "
            "This script never overwrites." % args.report, code=3)
    sample, duplicates = load_json(args.from_sample)
    findings, _ = validate_preset(sample, duplicates)
    if status_of(findings) == "fail":
        result = report("preset-make", findings, {
            "note": "The sample preset failed its structural check. "
                    "No new preset was written."})
        emit(result, args.report)
        return 1
    if os.path.exists(args.out):
        raise PrepError(
            "output file '%s' already exists. Use a new name. "
            "This script never overwrites." % args.out, code=3)
    new_preset, applied = apply_sets(sample, args.sets)
    check, extra = validate_preset(new_preset)
    if status_of(check) == "fail":
        result = report("preset-make", check)
        emit(result, args.report)
        return 1
    write_new_json(args.out, new_preset)
    result = report("preset-make", findings + check, {
        "written": args.out,
        "applied": applied,
        "leaf_count": extra["leaf_count"],
        "note": "Made from the sample preset. Import it in "
                "Enscape and confirm the settings by eye before "
                "you rely on it."})
    emit(result, args.report)
    return 0


def cmd_preset_distribute(args):
    data, duplicates = load_json(args.preset)
    findings, _ = validate_preset(data, duplicates)
    if status_of(findings) == "fail":
        result = report("preset-distribute", findings, {
            "note": "The preset failed its structural check. "
                    "Nothing was copied."})
        emit(result, args.out)
        return 1
    base = os.path.basename(args.preset)
    targets = []
    for folder in args.to:
        if not os.path.isdir(folder):
            raise PrepError("target folder '%s' does not exist" % folder)
        target = os.path.join(folder, base)
        if os.path.exists(target):
            raise PrepError(
                "target file '%s' already exists. Nothing was "
                "copied. This script never overwrites." % target,
                code=3)
        targets.append(target)
    for target in targets:
        shutil.copyfile(args.preset, target)
    result = report("preset-distribute", findings, {
        "copied_to": targets})
    emit(result, args.out)
    return 0


def checklist_rows(findings, assets_given, views_extra):
    def row(item, checks, ok_detail, bad_detail):
        hits = [f for f in findings if f["check"] in checks]
        if any(f["severity"] == "BAD" for f in hits):
            return {"item": item, "status": "fail", "detail": bad_detail}
        if any(f["severity"] == "WARN" for f in hits):
            return {"item": item, "status": "warn", "detail": bad_detail}
        return {"item": item, "status": "pass", "detail": ok_detail}

    rows = [
        row("render views present and unique",
            ("no-render-views", "duplicate-view-name"),
            "%d view(s) listed." % views_extra["views_checked"],
            "Fix the view list first."),
        row("preset links settled",
            ("mixed-preset-links",),
            "%d of %d view(s) link a preset. The rest use the "
            "global settings."
            % (views_extra["views_with_preset_link"],
               views_extra["views_checked"]),
            "Some views link a preset and some do not."),
        row("texture paths resolve",
            ("missing-texture", "empty-texture-path",
             "temp-texture-path"),
            "Every listed texture path resolves here.",
            "A texture path is missing, empty, or in a temp folder."),
        row("material keyword effects confirmed",
            ("keyword-material", "possible-keyword-material"),
            "No keyword material names were found.",
            "A material name holds a keyword. Confirm the effect."),
        row("preset file structure sound",
            ("preset-not-object", "preset-empty",
             "preset-duplicate-key", "preset-absolute-path"),
            "The preset file is one non-empty JSON object.",
            "The preset file has a structural problem."),
    ]
    if assets_given:
        rows.append(row(
            "asset placeholders present",
            ("missing-asset-id", "no-placeholder-instance",
             "placeholder-count-unknown", "asset-id-not-exposed"),
            "Every listed asset has an ID and a placeholder.",
            "An asset has no ID, or no placeholder instance."))
    else:
        rows.append({
            "item": "asset placeholders present",
            "status": "warn",
            "detail": "No asset inventory was given. This item "
                      "was not checked."})
    rows.append({
        "item": "start Batch Render by hand",
        "status": "warn",
        "detail": "Enscape has no public API to start a render. "
                  "A person clicks Batch Render in Enscape. "
                  "This checklist only prepares that click."})
    return rows


def cmd_checklist(args):
    views_data, _ = load_json(args.views)
    views = inventory_items(views_data, "views", args.views)
    materials_data, _ = load_json(args.materials)
    materials = inventory_items(materials_data, "materials",
                                args.materials)
    preset_data, duplicates = load_json(args.preset)

    view_findings, views_extra = audit_views(views, args.prefix)
    material_findings, materials_extra = audit_materials(
        materials, args.texture_root)
    preset_findings, preset_extra = validate_preset(
        preset_data, duplicates)
    findings = view_findings + material_findings + preset_findings
    assets_extra = None
    if args.assets:
        assets_data, _ = load_json(args.assets)
        assets = inventory_items(assets_data, "assets", args.assets)
        asset_findings, assets_extra = audit_assets(assets)
        findings += asset_findings
    rows = checklist_rows(findings, bool(args.assets), views_extra)
    result = report("checklist", findings, {
        "checklist": rows,
        "views": views_extra,
        "materials": materials_extra,
        "preset": preset_extra,
        "assets": assets_extra,
    })
    emit(result, args.out)
    return exit_for(result)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Host-side Enscape render preparation checks. "
                    "This tool never starts a render.")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func):
        child = sub.add_parser(name)
        child.set_defaults(func=func)
        return child

    child = add("audit-materials", cmd_audit_materials)
    child.add_argument("--materials", required=True)
    child.add_argument("--texture-root", action="append", default=[])
    child.add_argument("--out")

    child = add("audit-views", cmd_audit_views)
    child.add_argument("--views", required=True)
    child.add_argument("--prefix")
    child.add_argument("--out")

    child = add("audit-assets", cmd_audit_assets)
    child.add_argument("--assets", required=True)
    child.add_argument("--out")

    child = add("preset-validate", cmd_preset_validate)
    child.add_argument("--preset", required=True)
    child.add_argument("--out")

    child = add("preset-compare", cmd_preset_compare)
    child.add_argument("--a", required=True)
    child.add_argument("--b", required=True)
    child.add_argument("--out")

    child = add("preset-make", cmd_preset_make)
    child.add_argument("--from", dest="from_sample", required=True)
    child.add_argument("--set", dest="sets", action="append",
                      default=[])
    child.add_argument("--out", required=True)
    child.add_argument("--report")

    child = add("preset-distribute", cmd_preset_distribute)
    child.add_argument("--preset", required=True)
    child.add_argument("--to", action="append", required=True)
    child.add_argument("--out")

    child = add("checklist", cmd_checklist)
    child.add_argument("--views", required=True)
    child.add_argument("--materials", required=True)
    child.add_argument("--preset", required=True)
    child.add_argument("--assets")
    child.add_argument("--texture-root", action="append", default=[])
    child.add_argument("--prefix")
    child.add_argument("--out")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except PrepError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
