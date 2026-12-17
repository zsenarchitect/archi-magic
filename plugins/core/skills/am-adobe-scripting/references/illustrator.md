# Illustrator step (reference page for am-adobe-scripting)

Use this page for Illustrator 2026 (COM ProgID `Illustrator.Application`, version 30). Read `SKILL.md` first.

## Connect

1. Use the helper: `adobe-run.ps1 -App Illustrator -Probe`. It reads the version and the document count. It does not start the app.
2. By hand: `$app = New-Object -ComObject Illustrator.Application`. This **starts** Illustrator when it is not running. The helper checks the process first, and starts the app only with `-Start`.
3. Run ExtendScript: `$app.DoJavaScript($code)`. The signature is `DoJavaScript(code, arguments, executionMode)`. The helper passes data as a `var ARGS = [...]` line at the top of the script and uses only the first argument. Not verified in Illustrator.
4. The script returns one string. The helper adds a JSON writer (`lib-json.jsx`), because ExtendScript has no JSON object.

## Known blockers

- A first start can show a sign-in, a welcome or a "what's new" window, or a missing-font dialog on open. A dialog blocks COM. The helper then times out and ends only its own child process. Ask the user to answer the dialog.
- `Server execution failed (0x80080005)` means COM could not start the app. See "Verified" below. Ask the user to start Illustrator by hand, then attach.
- A document with missing links can show a dialog on open. The user opens the file, not the helper.

## Recipes

### Inventory (read only)

`-Jsx scripts/jsx/ai-inventory.jsx [-Arg <max text frames, default 300>]`

It returns, for the active document: artboards (name, size in points), layers and sub-layers, linked files (path, missing or not), the count of embedded raster images, fonts of the text frames (`installed` is true when the font is on this PC).

### Export each artboard to a new folder

`-Jsx scripts/jsx/ai-export-artboards.jsx -Arg "<new folder>|pdf|<range>|<png scale %>"`

- Arguments: output folder, `pdf` or `png`, artboard range such as `1-3,5` (empty means all), PNG scale (default 100).
- The folder must be new or empty, and not the source folder. File names: `<document>_<NN>_<artboard>.pdf`.
- PNG uses `exportFile` with artboard clipping. PDF uses `saveAs` with `PDFSaveOptions` (Illustrator has no PDF export call). After a PDF save, Illustrator points the open document at the new PDF. The source file is not touched. Tell the user to close the document without saving. The result reports `documentNameNow`.

## Verified

- On 2026-12-13, `-Start` with `-Probe` on Illustrator 2026 failed after 121 s with `0x80080005 Server execution failed`. No dialog was seen by the helper. The app was not running afterwards. Every Illustrator recipe is therefore **not verified live**.
- The JSX files pass the offline checks only (ASCII, no write call in the inventory, balanced braces).
- Not verified: `DoJavaScript` arguments, `PDFSaveOptions.artboardRange`, `ExportOptionsPNG24.artBoardClipping`, missing-link and missing-font reports, nested layers.
