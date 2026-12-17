# AutoCAD Core Console reference

Sources: Autodesk Developer Blog, "Getting started with AccoreConsole" (https://blog.autodesk.io/getting-started-with-accoreconsole/); AutoCAD 2025 Developer and ObjectARX Help, "AutoCAD Core Console" (https://help.autodesk.com/view/OARX/2025/ENU/?guid=AUTOCAD_CORE_CONSOLE, page needs a browser). Facts marked (not verified) were not tested on this PC.

## Command line

`accoreconsole.exe [/i <dwg>] /s <script> [/product <product>] [/l <language>] [/isolate <userid> <userDataFolder>] [/readonly] [/p <profile>] [/loadmodule <module>]`

| Switch | Meaning |
|---|---|
| `/i` | The drawing to open. Quote a path with spaces |
| `/s` | The script (`.scr`) to run |
| `/l` | Language, for example `en-US` |
| `/product` | Product or toolset, for example `ACAD` or `C3D` |
| `/isolate` | Keep system variable changes apart from the normal AutoCAD profile. Newer versions need a user id and a data folder; a bare `/isolate` gave an error in 2022 (user comment on the blog, not confirmed by Autodesk) |
| `/readonly` | Open the drawing read-only (from the Autodesk syntax line; not verified here) |

Autodesk says the utility is not officially supported (blog). Output to a redirected stdout is UTF-16 with a BOM.

## .scr rules

- One token per line is the safe form. A space ends an argument, so quote any path with a space: `"C:/My Dir/a.dwg"`.
- Use forward slashes in paths. In LISP a backslash must be doubled.
- Save the file in the ANSI code page, not UTF-8 with BOM. `acad-batch.ps1` does this. Non-ASCII paths are not verified.
- An open parenthesis continues on the next line, so a multi-line `(defun ...)` works (not verified).
- Start commands with `_.` so a redefined command and the language do not matter.
- Finish with `_.QUIT`. A drawing with changes asks `Discard changes?`, so the next line is `_Y`.

## LISP

- Plain AutoLISP works. `vla-*`, `vlax-*` and COM do not (blog comment).
- `acad-batch.ps1 -Inventory` puts the LISP inline in the `.scr`. It does not `load` a file, so SECURELOAD and trusted paths cannot block it. If you must load a file, put it in a trusted path (the `TRUSTEDPATHS` variable) (not verified).

## Traps

- `ASC initialization failed` at start: the Autodesk sign-in or licence component did not start. Seen on AutoCAD 2027 on this PC, run from a non-interactive shell. Sign in to AutoCAD once as the user, then try again (not verified that this fixes it). Do not work around it.
- FILEDIA and CMDDIA: file dialogs and the dialog form of commands. A script that sets them changes the user profile unless `/isolate` is used. `acad-batch.ps1` does not change them. Give file names in the script.
- SECURELOAD: blocks loading LISP or ARX from outside trusted paths. A blog comment suggests setting it to 0 in the script (a suggestion for one case).
- Xrefs of a copy: a relative xref path no longer resolves from the output folder.
- A hung console: the script ends only its own child with `taskkill /PID <pid> /T /F`. Never end `acad.exe`.
- A `MessageBox` line in the log means a dialog was auto-answered. The script lists these as `log_problems`.

## Official AutoCAD MCP server

Autodesk lists an "AutoCAD and Civil 3D MCP Server" in the Autodesk MCP Server Help (https://help.autodesk.com/view/ADSKMCP/ENU/, checked 2026-12-13): local, Windows only, status "Tech Preview (Public Beta)", client Autodesk Assistant only. AutoCAD gets read and analysis tools; Civil 3D adds write tools. It works on the open drawing of a running AutoCAD. It is not installed or used here. It does not list Claude Code as a client.
