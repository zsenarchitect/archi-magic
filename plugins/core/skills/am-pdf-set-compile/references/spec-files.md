# Check a specification list against a folder of spec PDFs

Use this when the user has a list of specification sections in Excel and a folder of PDFs, one for each section (issue #691). Example: "Check this list, rename the files to our rule, and mark the rows that have a file."

`scripts/spec_files.py` does the steps. It needs `openpyxl`. Do not write your own version.

## Steps

1. Ask for the list file, the tab, the folder, and the empty column for the marks. Ask if `<number> - <title>.pdf` is the naming rule. The script knows only this rule.
2. **Make the plan.** It changes nothing:
   `python "<skill dir>\scripts\spec_files.py" plan "<list.xlsx>" "<pdf folder>" --tab "<tab>" --number-col A --title-col B --first-row 2 --out "<work>\plan.csv"`
3. **Show the whole table** to the user: list row, status, old name, new name.

| Status | Meaning |
|---|---|
| `match` | The file is there, and its name is right. |
| `rename` | The file is there. The new name is in the table. |
| `missing` | No file has this section number. |
| `two files` | Two or more files have this number. Ask the user which one is right. |
| `same number twice` | The list has this number in two rows. Ask the user. |
| `no number` | The row has no section number, for example a heading. |
| `extra file` | The file is not in the list. |

4. **Rename after a clear yes.** The script checks every name first. It overwrites nothing:
   `python "<skill dir>\scripts\spec_files.py" rename "<work>\plan.csv" --undo-csv "<work>\undo.csv"`
   A file that is open in another program is listed and stays as it is. Ask the user to close it. Then make a new plan and run again with a new undo file. `rename --undo "<work>\undo.csv"` puts the names back.
5. **Mark the list** in a new workbook. Ask for the output name first:
   `python "<skill dir>\scripts\spec_files.py" mark "<list.xlsx>" "<work>\plan.csv" --tab "<tab>" --col F --out "<new.xlsx>"`
   `match` and `rename` get a check. All other rows get a cross, also `two files`. Run it after the rename.
6. **Report** the counts, then each `missing`, `two files`, `same number twice` and `extra file` row.

## Writing to a workbook

- **Lock first.** A file `~$<name>.xlsx` next to the workbook means that it is open in Excel. Ask the user to save and close it. `mark` stops in this case. A workbook in a cloud folder can be open on another computer: ask.
- **No Excel automation.** `mark` changes the cells of one column inside the .xlsx package (a zip file with XML). It needs no Excel. In one field session, Excel automation failed with `0x800AC472` (Excel was busy).
- **Never end an EXCEL process that you did not start.** It can hold unsaved work of the user. A hidden EXCEL process is not proof that nobody uses it.
- **Why not openpyxl for writing:** it can drop parts that it does not know, for example some conditional formatting, slicers and charts. The script only reads with it.
- `mark` refuses a cell that is not empty, and an output file that exists. The source workbook does not change.

Not verified: a real office workbook with slicers or form controls. Open the new file in Excel once before you replace the old one.
