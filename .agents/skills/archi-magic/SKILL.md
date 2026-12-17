---
name: archi-magic
description: Use Archi Magic in Codex for am-* requests, pyRevit connection checks, Revit model health, BIM audits and Revit workflows in this checkout.
---

# Archi Magic in Codex

Resolve the repository root three directories above this file's folder. Use that root even when the working directory differs.
Read plugins/core/hooks/session-rules.md and HOUSE-RULES.md there before using a workflow. Codex does not run the Claude session hook.

## Select the workflow

- Accept $archi-magic followed by a task or an am-* name. Also recognize /am-* and /archi-magic:am-* in user text.
- List plugins/*/skills/am-*/SKILL.md under the root. Match an explicit name exactly against those directory names. Never run user text as a command.
- For orchestration preferences, load am-welcome. For other plain language, compare the frontmatter descriptions. Use am-doctor for connection problems, am-pyrevit7-setup for installation, and am-model-health for model checks.
- Read the selected SKILL.md in full. Resolve its relative scripts and references from that skill's directory. Resolve CLAUDE_PLUGIN_ROOT from the repository root.
- Load linked workflows the same way. If a workflow is missing, report that and show the closest available names.

## Adapt the client

Use Codex tools for file reads, searches, edits and shell commands. Ask questions with the available question tool or in chat.
Before substantial work, read the local orchestrator preference with `plugins/core/skills/am-welcome/scripts/orchestration.ps1 -Action get`. Apply the shared routing and fallback rules from HOUSE-RULES.md. Use Codex only with model or agent capability names returned by its available tools.
Run Revit operations in sequence.
Use the connected pyrevit MCP tools by operation name. Inspect their schemas before use.
Call get_context first. Confirm the active document before acting. Read get_skill("revit-scripting") before submitting scripts.
Use run_query for read-only checks. Preserve am-safe-change and all in-Revit approval steps for edits.
Report missing tools and any checks you could not run. Never simulate a successful query.

## Check a Windows connection

If pyrevit MCP tools are absent, check the Codex MCP list for pyrevit and run `pyrevit attached` and `pyrevit clones`.
Compare the attached clone to the running Revit year. Routes status alone proves only that the HTTP server responds.
Distinguish a missing Codex registration from a missing version 7 runtime. Do not infer that Revit crashed.
Skip Claude-specific registration, configuration edits, hooks and plugin commands. Do not run a combined installer that also changes Claude settings.
For Windows setup use scripts/setup-codex.ps1 from the repository root. Follow the installation guidance in README.md.
Run with -CheckOnly for diagnostics. For installation explain the data notice and let the user answer the script prompt directly.
Never supply YES on their behalf. Keep setup per user and preserve machine-wide files.
Start a new Codex session and verify get_context before claiming model access.
