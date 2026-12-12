# Steps 5 and 6: preview and confirm

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

5. **Preview.** Show the preview to the user two ways:
   - Render it as a web page with the schedule viewer, then open the page:
     `powershell -NoProfile -ExecutionPolicy Bypass -File "<this skill dir>\..\am-schedule-view\scripts\render-table.ps1" -Json <preview.json> -Out <preview.html>`
     If that script is missing or fails, say so in one line, and continue with the chat table.
     - Open the page as `am-schedule-view` step 7 says ("Show the page"). Read that step before you open the page.
     - The Browser pane shows a local file outside the project folder as a static snapshot. A static snapshot runs no page scripts. The page then shows its plain view: the same rows as plain tables, with no sort, filter or export. It is not empty.
     - For the full page, copy the file into the project folder, or serve the folder on `127.0.0.1` and open that URL.
     - Page tools cannot read a local-file tab. To check the page yourself, run `am-schedule-view/scripts/screenshot-html.ps1 -Page <page.html> -Out <file.png>` (see `am-schedule-view` step 7), then read the PNG. `OK` from `render-table.ps1` does not prove that the page shows rows.
   - Always also print a compact table in chat: the first 10 and last 10 changed rows, the counts (changed, unchanged, warnings) and every warning. Always show the ownership line from step 4 and, when it is not 0, the table of owners. The recipe's compute command prints this table. The preview table shows the planned change. The dry run in step 7 adds the side-effect counts: elements edited on purpose, and dependent elements Revit regenerated.
   - For a deletion, add one `deletions` entry per element. Include dependent elements and annotation. Run `python scripts/delete_approval.py <preview.json>`. Record the printed preview SHA-256 with the approval. Show its full **Delete** list in chat and render the same preview in the viewer. Keep every deletion visible when the edit table is shortened.
6. **Confirm.** Ask with AskUserQuestion: **Apply (Recommended)** / **Change scope** / **Cancel**. If the preview has a blocking warning, do not offer Apply. Explain the warning and offer Change scope or Cancel.
   - Ask one decision per question, including when you coordinate child sessions. Ask separately about deleting a parameter and editing a table. Ask a separate question for each deletion the user did not name. Include its ID, category, and name. Relay the exact choices and IDs to the child.
   - If the user refers to an unclear prior approval, show the complete pending Delete list and ask which deletion they mean. Wait for the answer. Invalidate approval when the delete list changes.
   - When another user owns some targets, ask this question in place of the one above: **Leave them out (Recommended)** / **Wait for the owner** / **Cancel**. Name each owner. "Leave them out" means compute again without those elements, for example with the recipe's skip option, then do step 4 again. Offer it only if the recipe can drop elements and the new compute does not block. A sheet shift often cannot drop a sheet in the middle of a chain. "Wait for the owner" means the owner synchronizes and relinquishes, then you start again at step 3. Never ask the user to take an element from its owner.
   - When central has updated a target, tell the user to click **Collaborate > Reload Latest**. Then start again at step 3.
