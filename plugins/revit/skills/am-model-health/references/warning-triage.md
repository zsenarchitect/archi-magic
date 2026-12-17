# Warning triage by type and creator

Read this file from [SKILL.md](../SKILL.md) when the user wants Revit warnings grouped by type and by creator (`warning_triage` input). The core rules in SKILL.md still apply to everything here.

### Warning triage by type and creator

Call `run_query` with `scripts/model_health.py` and inputs `{"warning_triage": true}`. Use the same document check as the standard audit.

- Read `groups` in count order. Use the failure ID to distinguish warning types with the same displayed text.
- Count one warning per creator of a failing element. A warning can count for more than one creator.
- Report warnings with unknown creators. Revit provides worksharing creator data only in a workshared model.
- Use the selected instances' `failing_ids` to locate their elements. Use `additional_ids` for related references.
- With user approval, select the failing elements with `show_elements` in the verified active project. Choose **Temporary Hide/Isolate → Isolate Element** on the Revit View Control Bar. Reset Temporary Hide/Isolate after review.
- Use [the issue-board warning handoff](../../am-issue-board/SKILL.md#hand-off-revit-warnings-issue-139) for types that need follow-up.
- Keep the creator names and model references in the local review. The query returns a stopped result if it cannot read the complete inventory.
