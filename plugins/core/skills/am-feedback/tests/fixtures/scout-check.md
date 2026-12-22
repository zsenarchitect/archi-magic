# Manual scout check (issue #661)

The scout is an LLM agent. CI cannot run it. `test_transcript_digest.py` checks only that the digest of these
two fixtures holds the evidence that the scout needs. Run this check by hand after you change the scout.

1. Make an empty folder `<temp>`. Make `<temp>/projects/demo/`.
2. Copy `rhino-session.jsonl` and `office-session.jsonl` into `<temp>/projects/demo/`. A copy gets a new
   file time, so the digest sees both as changed.
3. In a Claude Code session with the plugin of this branch, ask:
   "Dispatch am-feedback-scout with since=2026-11-18T10:00:00Z and projects folder <temp>/projects.
   This is a test run. Do not post."
4. Pass when all of these are true:
   - The envelope has at least one friction item and at least one method under "Methods worth packaging".
   - Each item has a draft file, and each draft file exists.
   - Each method has a target: a new skill, a recipe in a named skill, or a reference doc.
   - Each scan line says clean.
5. Delete the drafts of the test run from `%LOCALAPPDATA%\archi-magic\feedback-drafts\`.
