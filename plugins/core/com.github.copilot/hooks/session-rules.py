#!/usr/bin/env python3
"""GitHub Copilot sessionStart hook for macOS and Linux. Same job as session-rules.ps1.

On any error: {} on stdout, one line on stderr, exit 0. Never blocks a session.
"""
import json
import os
import sys


def build(core):
    root = os.path.dirname(os.path.dirname(core))
    with open(os.path.join(core, "hooks", "session-rules.md"), encoding="utf-8") as f:
        rules = f.read()
    if not rules.strip():
        raise ValueError("session-rules.md is empty")
    # The usage guard file is in the core folder; the other paths start at the repository root.
    rules = rules.replace("{PLUGIN_ROOT}/hooks/", core + "/hooks/")
    if os.path.isfile(os.path.join(root, "providers", "shared", "portability.md")):
        rules = rules.replace("{PLUGIN_ROOT}", root)
        intro = ("Where a rule or an am-* skill names a Claude Code feature, use the substitute in "
                 + root + "/providers/shared/portability.md.")
    else:
        rules = rules.replace("{PLUGIN_ROOT}/plugins/revit/", "the archi-magic-revit plugin folder, ")
        intro = ("Where a rule or an am-* skill names a Claude Code feature, use the same feature of "
                 "this tool, or ask in chat with numbered options.")
    return json.dumps({"additionalContext": intro + "\n" + rules})


if __name__ == "__main__":
    try:
        here = os.path.dirname(os.path.realpath(__file__))
        out = build(os.path.dirname(os.path.dirname(here)))
    except Exception as e:
        sys.stderr.write("archi-magic: session rules not loaded: %s\n" % e)
        out = "{}"
    sys.stdout.write(out)
