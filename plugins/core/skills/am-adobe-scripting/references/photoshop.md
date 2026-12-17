# Photoshop step (reference page for am-adobe-scripting)

Use this page for Photoshop 2026 (COM ProgID `Photoshop.Application`). Read `SKILL.md` first.

## Connect

1. Use the helper: `adobe-run.ps1 -App Photoshop -Probe`. It reads the version and the document count. It does not start the app. Add `-IncludeDocName` only when the user asks for the active document name.
2. By hand: `$app = New-Object -ComObject Photoshop.Application`. This **starts** Photoshop when it is not running.
3. Run ExtendScript: `$app.DoJavaScript($code)` with one argument works. The full signature is `DoJavaScript(code, arguments, executionMode)`. The helper passes data as a `var ARGS = [...]` line instead.
4. The script returns one string. The helper adds a JSON writer (`lib-json.jsx`).

## Known blockers

- A first start can show a sign-in, a home screen or a "what's new" window. A dialog blocks COM. The helper times out and ends only its own child process.
- Opening a file with a color profile that does not match can show a dialog. `ps-convert-folder.jsx` sets `app.displayDialogs = DialogModes.NO` during the run and restores the old value after it.

## Recipes

### Inventory (read only)

`-Jsx scripts/jsx/ps-inventory.jsx [-Arg <max layers, default 500>]`

It returns, for the active document: size in pixels, resolution, color mode, bits per channel, color profile, and the layer tree (name, type, kind, visible, opacity).

### Convert a folder to sRGB JPEG at a pixel size

`-Jsx scripts/jsx/ps-convert-folder.jsx -Arg "<source folder>|<new output folder>|<long edge px>|<quality 1-100>|<1 to allow upscale>"`

- Source files are opened, changed in memory, saved as a copy (`saveAs` with `asCopy`) and closed with `DONOTSAVECHANGES`. They are never saved. The source folder is not recursive.
- The output folder must be new or empty, not the source folder, not inside it.
- Each file: Grayscale and Indexed go to RGB; other modes and other profiles convert to `sRGB IEC61966-2.1` (relative colorimetric, black point compensation); 8 bits per channel; the long edge goes to the target (no upscale unless asked); JPEG with the profile embedded.
- Same stem twice gets `_2`. The result lists each output with its size in pixels, bytes, mode and profile. A file that fails goes to `skipped` with the reason.

## Verified

- Photoshop 27.10.0 (2026), 2026-12-13: `-Probe -Start` returned version and 0 documents in 25 s. `ps-inventory.jsx` on a scratch RGB document returned size, resolution, mode, profile and one layer. `ps-convert-folder.jsx` converted one scratch 1600x1000 PNG to a 800x500 sRGB JPEG in a new folder under the temp folder. The scratch documents closed without saving. The helper quit Photoshop, which it had started.
- Not verified: CMYK, Grayscale, 16-bit, layered PSD, files with a different profile, large folders, upscaling, nested layer groups, smart objects.
