# Recipe: change sweep across all deliverables

Example request: "Remove Person A from the BEP completely."

A BEP has several linked deliverables, for example a .docx, a workbook, a questionnaire page and a README. The same facts are in each one: people, dates, model names and decisions. After one edit, the other files can still hold the old value. This recipe finds every place before the edit and proves the result after it.

The helper is `scripts/change_sweep.py`. It reads files and changes nothing. It needs only Python 3. It reads `.docx` and `.xlsx` (zip and XML) and `.html`, `.md`, `.txt` and `.csv` (plain text).

## Steps

1. **List the deliverables.** Ask the user for every file that can hold the value. Include the README.
2. **Pick the terms.** Use each form of the old value: names, e-mail addresses, dates, model names, version strings. Pick one positive-control term. It must be a value that you know is in every file, for example the project name.
3. **Search before the edit.** Save the report.

```powershell
python scripts/change_sweep.py "BEP.docx" "Open items.xlsx" "questionnaire.html" "README.md" --term "Person A" --term "person.a@example.com" --control "Project A" --save before.json
```

4. **Edit** each place. Use [bep-document-safe-edit.md](bep-document-safe-edit.md) for the .docx and the workbook.
5. **Search again.** Use the same terms. Add `--before before.json` to get the result table.

```powershell
python scripts/change_sweep.py "BEP.docx" "Open items.xlsx" "questionnaire.html" "README.md" --term "Person A" --term "person.a@example.com" --control "Project A" --before before.json
```

6. **Report the table.** One row for each file and term: found before, changed, found after. Expect zero in "found after" for a removed value.

| File | Term | Found before | Changed | Found after |
|---|---|---|---|---|
| BEP.docx | Person A | 3 | 3 | 0 |
| Open items.xlsx | Person A | 1 | 1 | 0 |
| questionnaire.html | Person A | 0 | 0 | 0 |
| README.md | Person A | 0 | 0 | 0 |

## Rules

- Never say what a file contains without a fresh search. A claim from memory is not a result.
- Every "not found" result needs a positive-control hit in the same file. If the control is not found, the search is not trusted. The script then exits with code 1 and prints a warning. Find out why before you report.
- Exit code 2 means a file could not be read (wrong type, damaged, not found). Do not report that file as clean.
- The locations are a paragraph number (in a part such as `document`, `header1` or `comments`), a sheet and cell (`Sheet1!B3`) or a line number. Check them in the application before you edit by hand.
- The search covers the text of paragraphs, table cells and header, footer, note and comment parts. Text boxes count as their own paragraphs. It does not read pictures, tracked-change history, formulas or embedded files. Say so in the report.
- A live file can change between the two searches. If the "changed" number is not the number of edits that you made, find out why.
- In a README, use a wildcard such as `BEP-v*.docx` for a file name that is updated in place. Do not write a version number.
