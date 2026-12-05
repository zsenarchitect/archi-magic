# Recipe: source facts that you mine from project folders

Example request: "Find the design start date and the model owner in the project folder and fill the BEP."

Project folders hold old files: several schedule versions, and BEPs of earlier projects. A wrong date or a wrong requirement in a BEP costs the team time. This recipe makes each fact traceable.

This recipe reads files only. Read-only helper agents can search the folders in parallel. Each one must return the source file, the file date and a status for every fact.

## Steps

1. **Search.** Find candidate files for each open question. Do not stop at the first hit.
2. **Record each fact** with these four items:
   - the source file (name and folder);
   - the file date (the date inside the file if it has one, and the modified date of the file);
   - the status: `live`, `superseded` or `precedent only`;
   - the fact itself, as written in the source.
3. **Choose the newest file.** Prefer the newest file for the same subject. Set an age limit with the user, for example 90 days. If the newest file is older than the limit, say so.
4. **Mark the status.**
   - `live`: the newest file of this project and this owner. Or the live source itself (see step 6).
   - `superseded`: a newer file of the same subject exists.
   - `precedent only`: the file is from an earlier project or from another owner. Use it for format and wording ideas. Never write it into the document as a requirement.
5. **Show a source table** and ask the user to confirm the key facts (dates, owners, deadlines, model names). Wait for the answer. Do not write a key fact that the user has not confirmed.

| Fact | Value | Source file | File date | Status | Confirmed |
|---|---|---|---|---|---|
| Design start | 2026-01-15 | schedule-v3.xlsx | 2026-02-01 | live | ask |
| Naming rule | Prefix and discipline code | Project B BEP.docx | 2024-06-10 | precedent only | not used as requirement |

6. **Link, do not copy, a live source.** If a fact has a live home, such as a schedule board or a team whiteboard, write a link to it. Do not copy it into the document. A copy gets old. For example, do not draw a project timeline in the BEP. Link to the live board.
7. **Keep the table.** Save the source table next to the work files, so the user can check it later.

## Rules

- Every fact has a source file, a file date and a status. A fact without them is not written.
- A fact from an earlier project or another owner is `precedent only`. It is never a requirement.
- If two files disagree, show both rows in the table. Do not pick one in silence. The user decides.
- Say when you could not find a newer source. The user may know a date that is in no file.
- Before you use a file, check that you have the right folder. A folder can hold old copies.
