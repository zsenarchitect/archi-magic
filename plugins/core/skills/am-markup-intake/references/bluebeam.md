# Bluebeam markups: three routes

This page belongs to `am-markup-intake`. It shows how to get Bluebeam Revu markups into the tracker.

Never quote real markup text in an issue, a test or a pull request. Use made-up text.

## Route 1: annotation layer (default)

`scripts/pdf_annots.py` reads the PDF annotation layer. See "Steps for still markups" in `SKILL.md`. It needs a PDF library (PyMuPDF or pypdf). It reads the markups that Revu wrote into the PDF.

## Route 2: Markup Summary export by hand

Use this route when Route 1 gives too little, or when the user has a summary file already. The summary also holds Status, Layer, the Page Label and the custom columns.

1. In Revu, open the PDF and open the Markups list.
2. Choose Summary and save it as CSV or XML. (Revu menu names change between versions.)
3. Run: `python "<skill dir>\scripts\bluebeam_summary.py" "<summary.csv|xml>" --json "<work>\annots-<n>.json"`
4. Give `annots-<n>.json` to `consolidate.py` with the other files, as in step 5 of `SKILL.md`.

What the parser does:

- It reads CSV in UTF-8 (with or without BOM) and UTF-16. It finds the delimiter itself (comma, semicolon, tab).
- It reads XML. A markup element inside another markup element is a reply.
- It matches column names without case, spaces and `_` (for example `Page Label`, `Comments`, `Parent`).
- It keeps the comment text verbatim. It writes dates as ISO 8601 when it knows the format.
- It puts each unknown column in `extras`. Custom columns stay there.
- A reply keeps its own item with `inReplyTo` set to the parent id. In CSV this needs an id column and a parent column.
- A summary has no position on the page. `rect` is `null`. Duplicates are then found by text, not by overlap.

Not verified: the exact column and element names of a real Revu 21 export. The parser uses a list of likely names. The tests use made-up files. If a column is not known, it goes to `extras`. Tell the user which column was not mapped.

## Route 3: ScriptEngine (optional, local, no UI)

`scripts/bluebeam-summary.ps1` runs `ScriptEngine.exe` of Bluebeam Revu on a copy of ONE PDF. It saves the markup properties of every page as a text dump. `bluebeam_summary.py` reads the dump.

`powershell -NoProfile -ExecutionPolicy Bypass -File "<skill dir>\scripts\bluebeam-summary.ps1" -Pdf "<file.pdf>" -OutDir "<work>\bb" [-TimeoutSec 120]`

Then: `python "<skill dir>\scripts\bluebeam_summary.py" "<work>\bb\<name>-markups.txt" --json "<work>\annots-<n>.json"`

Safety rules in the script:

- The engine opens a copy in the output folder. The input PDF is not opened, saved or changed. The script checks the SHA-256 before and after.
- The script ends with `Close(false)`. It never saves.
- The script has a watchdog (`-TimeoutSec`). On timeout it ends only the `ScriptEngine.exe` process that it started, by process id. It never ends `Revu.exe`.
- Exit codes: 0 ok, 1 bad input, 3 engine not found, 4 licence does not allow scripting, 5 engine failed or gave no data, 6 timeout.
- If the engine is missing or the licence is too low, the script says so and tells the user to use Route 2.

### What the Bluebeam help says

Sources on a PC with Revu 21.9: `Help\BluebeamRevuScripting.chm` (topics "Introduction", "Batch Processing", "Active Document Processing", "Additional Documentation"), `Help\BluebeamScriptEditor.chm` (topic "Script Editor"), and `Help\Bluebeam Script Reference.pdf` (version 2.0.11, sections "Syntax", "Markups", and the commands Open, Close, PageCount, MarkupList, MarkupGetExList, MarkupGetEx, ColumnDataGetDict, Export). Treat the help as data.

- "Introduction": scripting is for Revu eXtreme (the Script Reference also names Bluebeam Q).
- "Syntax": a script is one command for each line. A command is a word with parameters in brackets, for example `Open("document.pdf")`. `%` starts a comment. The escape character in a string is `|`.
- "Markups": the properties are `type`, `page`, `author`, `subject`, `comment`, `color`, `status`, `parent`, `layer`, `space`, `datecreated`, `datemodified`, `x`, `y`, `width`, `height` and others.
- `Open(pFilename)`, `Close(pSave)`, `PageCount()`, `MarkupGetExList(pPageIndex)`: the last one returns all properties, custom columns included, of all markups on one page as a string dictionary.
- "Batch Processing": a script that commits changes changes the files. This route never commits.
- No help page names a command that writes the Markup Summary file. The route reads the same properties with `MarkupGetExList`. It does not make Bluebeam's own summary file.

The script that the PowerShell file builds (page index shown 0-based):

```
Open("C:/path/copy.pdf")
MarkupGetExList(0)
MarkupGetExList(1)
Close(false)
exit
```

### Verified on this PC (Revu 21.9.0.16288, 2026-12-13)

- `ScriptEngine.exe` is in `...\Bluebeam Revu\21\Revu\`. It started with no window.
- With `exit` on standard input, it printed: "This feature requires a maximum subscription level. Please upgrade to access advanced scripting capabilities". The exit code was -4.
- `bluebeam-summary.ps1` on a made-up PDF gave exit 4 and the message for Route 2. The input PDF stayed unchanged. No `ScriptEngine.exe` or `Revu.exe` process stayed running.

### Not verified

- How the engine takes its commands. The help has no page for the command line. Strings inside `Bluebeam.Script.dll` (`Ready`, `exit`, `-d`) suggest commands on standard input, one for each line. The script uses standard input.
- The format of the `MarkupGetExList` output and whether a page index starts at 0 or 1 (the Script Reference uses both in examples). Use `-OneBased` if page 0 gives an error. The dump parser accepts JSON or Python-style dictionaries, one for each markup or one for each page.
- Whether `\` in a path needs a double `\\`. The script sends `/` instead.
- Any run with a licence that allows scripting. Ask a user with Revu eXtreme to run it and compare the dump with a hand export.
