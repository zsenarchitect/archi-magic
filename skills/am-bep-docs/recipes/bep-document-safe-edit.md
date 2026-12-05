# Recipe: edit a BEP document safely in a synced cloud folder

Example request: "Update the BEP, the open-items workbook and the questionnaire for Project A."

A BIM Execution Plan (BEP) is often a Word file, an Excel open-items workbook and an online questionnaire. The files live in a cloud folder that a sync client copies to the local disk. Other firms read and edit them. This recipe edits them by script without losing other people's work.

This recipe changes files outside Revit. It does not change the Revit model. For model facts in the BEP, use "Compare a local BIM execution plan with Revit model facts" in the `am-markup-intake` skill (its `scripts/bep_document_cli.py`). For the search before and after the edit, use [change-sweep.md](change-sweep.md). For facts that come from project folders, use [sourcing-facts.md](sourcing-facts.md).

Run Python on your own computer. Keep the files private. Write each script to a file first. Do not send a long script on stdin.

## 1. Work on a copy

1. Copy the synced file to a local work folder. Never edit the synced file.
2. Keep the master copy of every helper file (for example the questionnaire page source) in a durable project folder. The session scratch folder can be cleared.
3. Use `C:/...` paths in Python on Windows. A Git Bash path such as `/c/...` does not work.
4. A large .docx on a synced path can take more than 2 minutes to open. Copy it to a local folder first, or run the script in the background.

## 2. Install the new file into the synced folder

Do these checks in this order. Stop at the first failure and tell the user.

1. Compare the synced file with the copy that you last installed (`cmp`, or a hash). If they differ, somebody else edited the file. Merge their change first.
2. Look for an Office lock file next to the file: `~$<name>`. If it exists, somebody has the file open. Stop. Never delete or override a lock.
3. Check the read-only attribute. If it is set, stop and ask.
4. Make sure the sync client is not writing the file now. If the file size or time changes during a 5 second wait, stop and try later.
5. Back up the synced file with a dated name, for example `<name>.backup-YYYYMMDD`.
6. Copy the new file in.
7. Run `cmp` again between the new file and the synced file. This proves the install.
8. Read the result back (section 6).

`scripts/safe_install.py` does steps 1 to 7. It refuses when a check fails and changes nothing then.

```powershell
python scripts/safe_install.py "C:/work/BEP.docx" "C:/synced/BEP.docx" --last-installed "C:/work/BEP.last-installed.docx" --dry-run
```

Run it with `--dry-run` first. Then run it again without `--dry-run`. It copies the file next to the target under a temp name, checks that it opens and has the same size and hash, keeps a dated backup, and replaces the target. Exit code 1 means a check refused the install. Read the `problems` list. Do not delete a lock file to get past it.

Each install makes a new version on the cloud platform. After each install, check the version number on the platform.

A file that is only a cloud placeholder (not downloaded yet) is not tested. Ask the user to download it first.

## 3. Edit Word files (python-docx)

- Edit leaf paragraphs only. A paragraph that contains `w:txbxContent` is a text-box anchor. If you rewrite its text, you delete the text box.
- Search `body.iter(qn('w:p'))`, not `doc.paragraphs`. Then you find paragraphs in table cells.
- When you write into a table cell, keep the format of the first run. Remove the character style, the color and the underline. For an empty cell, copy the run format from a neighbor cell. If you skip this step, new cells get a large default font.
- To replace table rows, clone a template row. Check the row count before and after. `scripts/docx_table_rows.py` does this. It needs python-docx. It writes a new file, copies the run format of the template row, copies the format from a neighbor cell for an empty cell, and refuses merged cells and text-box anchors.

```powershell
python scripts/docx_table_rows.py "work.docx" "work-new.docx" --table 3 --rows rows.json
```
- `table.columns[i]` fails with an IndexError on a table with merged cells. Use `row.cells[i]` and check the cell count of the first row.
- Text in text boxes, tracked changes and fields is not read by every script. State which parts you could not check.

## 4. Refresh the Word file and check the PDF

1. Open the document in Word through COM. Update every table of contents. Save.
2. Export a PDF. `scripts/refresh-export-word.ps1` does both on a local copy. It needs desktop Word. It stops with "Word not found" (exit 3) when Word is missing.
3. Check the PDF with `scripts/pdf_toc_check.py` (needs pypdf). It compares the page that the table of contents gives with the page where each heading really is.

```powershell
python scripts/pdf_toc_check.py "work.docx" "work.pdf" --expect-pages 24
```
4. Run the COM script through the PowerShell tool. If the execution policy blocks `powershell -File`, tell the user. Do not change the policy.

A Word save after your script makes a new version on the platform. Check the version number.

## 5. Excel open-items workbook

The answers column belongs to the reviewers. Never change it.

1. Before the edit, read the whole answers column into memory.
2. Make the edit on the copy.
3. After the edit, read the column again. If any value differs, stop. Do not install the file. `scripts/column_guard.py` does this check on two copies. Exit code 1 means the column changed.

```powershell
python scripts/column_guard.py "before.xlsx" "after.xlsx" --sheet "Open items" --header "Answer"
```
4. Before you write a cell, assert its old value. A stale row map then fails loudly.

## 6. Read back after the edit

1. Open the installed file again. Do not use the copy in memory.
2. Run the change sweep ([change-sweep.md](change-sweep.md)).
3. Check that Word comments are not lost: `word/comments.xml` and the `w:ins` and `w:del` elements must still be there if they were there before.

## 7. Member list and contact directory

When you merge a contact directory into the BEP member list, use these rules. Ask the user to agree to them first.

- Keep project roles from the org chart. Do not replace them with job titles from the directory.
- Fill blank roles and blank phone numbers from the directory.
- Replace a firm main-line number with a direct line.
- If two numbers differ, keep both as `A / B`. Do not pick one.
- Do not add people who are not members of the platform. Report them in a list.
- Source lists from other firms can have typos, for example a broken e-mail domain or a doubled letter in a name. Do not fix them in silence. List each doubtful item for the user to confirm.

## 8. Did anyone comment on the BEP?

Run four checks. Report each result. Say which checks you could not run, for example when no sign-in is available.

1. Word comments (`word/comments.xml`) and tracked changes (`w:ins`, `w:del`) in the current file.
2. Markups and issues on the platform file list. This needs a browser and a sign-in by the user.
3. Version history. List every version that another person uploaded.
4. For each such version, compare its text with the version before it. Use a paragraph-level comparison that includes table cells. Then check that each edit is still in the current version.

The report names each outside version, what it changed, and whether the change survived. Do not match a version to a local copy by file size alone.

## 9. Online questionnaire for open questions

Use a form page. A checklist in a shared document editor can draw a ticked item as crossed-out text, so a chosen option looks rejected.

Checklist for the first build:

- Give every question an "Other (free text)" option.
- Give every question a source pop-up on hover or tap. Show the source lines of the BEP, with the key words highlighted. Then the reviewer does not need to open the document.
- Make answered questions visibly dimmer.
- Use one group for each audience, for example "Questions for the owner" and "Questions for consultants". Give each group a distinct color that people can tell apart. Do not use two tints of one color for text and background.
- Keep the option labels stable. The saved answers are stored by label. If you change a label, you lose answers.
- Offer a step that clears the test answers before real use.
- Give the user the sharing steps: who needs edit access, and who needs a sign-in. You cannot change sharing yourself.
- Save a short link file next to the source document, so the team can find the page later.

## 10. Sync client or cloud API

For a desktop session, read and write through the synced folder. Use the cloud data-management API only for a headless or server run. It needs a 3-legged sign-in, a registered integration, a download of a version and an upload of a new version. Neither way edits a .docx in place in the cloud. Both make a new version.

## Rules

- Never edit the synced file in place.
- Never override an Office lock.
- Never change the answers column.
- Never say what a file contains without a fresh search.
