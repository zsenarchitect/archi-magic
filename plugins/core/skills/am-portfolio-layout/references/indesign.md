# InDesign step (reference page for am-portfolio-layout)

Use this page for step 6 of `SKILL.md`, after the user approved the HTML mockup.

**Source of the gotchas below:** they were seen in one session with InDesign 2026. They are **not verified on other versions**. Treat each one as a thing to check, not as a rule.

## Read-only look first

Connect and read. Write nothing.

1. Connect through Windows COM. Use the year of the installed version:
   `New-Object -ComObject InDesign.Application.<year>`
   For example `InDesign.Application.2026`. If the connection fails, ask the user to open InDesign and a document. Do not start a second copy.
   Do not use `GetActiveObject` to attach to a running copy. It can fail with "Operation unavailable (Exception from HRESULT: 0x800401E3 (MK_E_UNAVAILABLE))" while InDesign runs. Use `New-Object -ComObject` as above.
2. Run JavaScript (ExtendScript) with `DoScript(<js>, 1246973031)`. The number is the constant for JavaScript.
3. List these and show them to the user as a table:
   - the document name, its `saved` state and its page count;
   - the page size and the margins of each master page;
   - paragraph styles, character styles and object styles (with `basedOn`);
   - the fonts of the document, and which ones are missing;
   - the links, and which ones are missing or out of date.
4. Compare the list with the template facts from step 1 of `SKILL.md`. Tell the user about each difference.

## Write only after approval

1. Show the plan first: which page gets which frame, image and style. Ask the user to approve it.
2. Save the document as a **new file version** (for example `name_v2`) before the first write. Do not overwrite the original.
3. Write one page at a time. After each page, export a PDF or a JPEG and compare it with the mockup page. Show the user.
4. Do not change a style that the template owns, unless the user agrees. Add a new style instead.

## How to run a script

- ExtendScript has no JSON object. To pass data in, put it at the top of the script as a JavaScript literal (`var data = {...};`).
- Wrap the whole body in `try { ... } catch (e) { ... }` and return the error text. A bare error through COM gives no usable message.
- A null-reference error at `DoScript` usually means a syntax error in the script. The error text is "Object reference not set to an instance of an object." One cause is a string with real line breaks in it. Write the script with a file tool. Return the error text from the `try`/`catch` body.
- Return one string. Parse it on the PowerShell side.
- Write the script to a file with a file tool, then read it into `DoScript`. Do not build a long script from many quoted pieces.

## Gotchas

Each item was seen in one session with InDesign 2026. Not verified on other versions.

- **Gradient feather.** The feather length has a maximum of 1000. A larger value fails with "Data is out of range". Set `gradientFillStart` and `gradientFillLength` explicitly.
- **Stroke weight.** `strokeWeight = 0` brings back the stroke of the object style. To hide a stroke, set only `strokeColor = None`.
- **Based-on styles.** A change to a parent paragraph style changes every style based on it. Read `basedOn` before you change a style.
- **Font width.** The same font from a different source can set 1 to 2 percent wider. For example, the desktop font service against a web font in the mockup. Text can wrap differently. Measure the width of a long line in both, and correct the tracking for each style.
- **Long paths.** A path over 260 characters may not place. Copy the file to a shorter path and place that copy.
- **CMYK black.** A CMYK black tint looks lighter than screen black. Compare with the exported PDF, and calibrate the tint against it.
- **Package for print.** The fifth argument of `packageForPrint` (updatingGraphics) must be `true`. With `false`, the package still links to the original paths. To check, open the packaged file with `app.open(f, false)` and read `links[i].filePath`.
- **Unsaved document.** `documents[i].fullName` throws an error on a document that was never saved. Test `.saved` first.
- **PDF export.** Exporting a PDF sets `modified = true`. The user will see a save prompt on close. Tell the user.

## Finish

1. Export a PDF of the finished layout. Compare each page with the approved mockup.
2. Run the checks of the award text again: page count, file size, fonts embedded, links.
3. Tell the user the name of the new file version, and what you did not check.
