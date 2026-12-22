#!/usr/bin/env python3
"""Build the ChatGPT/Codex desktop plugin bundle from the skill sources.

The bundle is generated, never edited by hand, and never committed. That
is the anti-drift rule: skill text lives once, in
``plugins/core|revit|rhino/skills/``. This script copies the current
skills into the official plugin shape at build time:

    <out>/.codex-plugin/plugin.json   (from providers/chatgpt/)
    <out>/.mcp.json                   (one MCP server: the local shell)
    <out>/skills/<skill>/...          (every am-* skill, tests left out)
    <out>/mcp/archi_magic_mcp.py      (the local MCP server)
    <out>/BUILD-MANIFEST.json         (source commit, skill list, time)

Usage:
    py -3 providers/chatgpt/scripts/build_plugin.py --out <folder>
    py -3 providers/chatgpt/scripts/build_plugin.py --out <folder> --check

``--check`` builds into a temporary folder and verifies the shape only.
Python 3 standard library only. It writes only inside ``--out``.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PROVIDER_DIR = REPO_ROOT / "providers" / "chatgpt"
SKIP_DIRS = {"tests", "__pycache__", "node_modules", ".pytest_cache"}
SKIP_FILES = {"package-lock.json"}


def skill_sources(root=REPO_ROOT):
    """Every am-* skill folder, one entry per skill, sorted by name."""
    found = {}
    for part in ("core", "revit", "rhino"):
        skills_dir = root / "plugins" / part / "skills"
        if not skills_dir.is_dir():
            continue
        for folder in sorted(skills_dir.iterdir()):
            if folder.is_dir() and (folder / "SKILL.md").is_file():
                if folder.name in found:
                    raise SystemExit(
                        "Skill %s exists in two plugins. Keep it in one "
                        "place only." % folder.name)
                found[folder.name] = folder
    if not found:
        raise SystemExit("No skills found under plugins/*/skills/.")
    return found


def _ignore(_dir, names):
    return [n for n in names if n in SKIP_DIRS or n in SKIP_FILES
            or n.endswith(".pyc")]


def source_commit(root=REPO_ROOT):
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def build(out_dir, root=REPO_ROOT):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit("%s is not empty. Pick an empty or new folder; "
                         "the build never overwrites a folder with "
                         "content." % out)
    provider = root / "providers" / "chatgpt"
    skills = skill_sources(root)
    (out / ".codex-plugin").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(provider / ".codex-plugin" / "plugin.json",
                    out / ".codex-plugin" / "plugin.json")
    shutil.copyfile(provider / ".mcp.json", out / ".mcp.json")
    (out / "mcp").mkdir(exist_ok=True)
    shutil.copyfile(provider / "mcp" / "archi_magic_mcp.py",
                    out / "mcp" / "archi_magic_mcp.py")
    for name, folder in skills.items():
        shutil.copytree(folder, out / "skills" / name, ignore=_ignore)
    manifest = {
        "generated_by": "providers/chatgpt/scripts/build_plugin.py",
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "source_commit": source_commit(root),
        "skill_count": len(skills),
        "skills": sorted(skills),
        "note": "Generated bundle. Do not edit by hand and do not commit "
                "it. Edit the skill in plugins/*/skills/ and rebuild.",
    }
    with open(out / "BUILD-MANIFEST.json", "w", encoding="utf-8") as handle:
        handle.write(json.dumps(manifest, indent=2) + "\n")
    return manifest


def check_bundle(out_dir):
    out = Path(out_dir)
    problems = []
    plugin_json = out / ".codex-plugin" / "plugin.json"
    mcp_json = out / ".mcp.json"
    for path in (plugin_json, mcp_json, out / "mcp" / "archi_magic_mcp.py",
                 out / "BUILD-MANIFEST.json"):
        if not path.is_file():
            problems.append("missing %s" % path.relative_to(out))
    if problems:
        return problems
    with open(plugin_json, encoding="utf-8") as handle:
        plugin = json.load(handle)
    if plugin.get("name") != "archi-magic":
        problems.append("plugin.json name is not archi-magic")
    with open(mcp_json, encoding="utf-8") as handle:
        mcp = json.load(handle)
    servers = mcp.get("mcpServers") or {}
    if list(servers) != ["archi-magic"]:
        problems.append(".mcp.json must hold exactly one server, "
                        "archi-magic (one MCP server per plugin)")
    with open(out / "BUILD-MANIFEST.json", encoding="utf-8") as handle:
        manifest = json.load(handle)
    on_disk = sorted(p.name for p in (out / "skills").iterdir()
                     if (p / "SKILL.md").is_file())
    if on_disk != manifest["skills"]:
        problems.append("skills on disk differ from BUILD-MANIFEST.json")
    if "am-chatgpt-voice" not in on_disk:
        problems.append("the am-chatgpt-voice router skill is missing")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", help="output folder (new or empty)")
    parser.add_argument("--check", action="store_true",
                        help="build in a temp folder and verify the shape")
    args = parser.parse_args(argv)
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bundle"
            manifest = build(out)
            problems = check_bundle(out)
            if problems:
                for problem in problems:
                    print("FAIL: %s" % problem)
                return 1
            print("PASS: bundle shape ok, %d skills, source commit %s"
                  % (manifest["skill_count"], manifest["source_commit"]))
            return 0
    if not args.out:
        parser.error("give --out <folder> or --check")
    manifest = build(args.out)
    problems = check_bundle(args.out)
    if problems:
        for problem in problems:
            print("FAIL: %s" % problem)
        return 1
    print(json.dumps({"out": str(args.out),
                      "skill_count": manifest["skill_count"],
                      "source_commit": manifest["source_commit"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
