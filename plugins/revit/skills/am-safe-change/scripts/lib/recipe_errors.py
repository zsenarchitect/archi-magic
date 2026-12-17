# -*- coding: utf-8 -*-
"""Structured recipe errors for am-safe-change.

ArchLang's compiler returns one diagnostic per problem: a stable code,
a severity, a message, a source location, and a fix the agent can use
without a docs lookup (ChanMeng666/archlang, src/diagnostics.ts and
src/diagnostic-json.ts). Recipes here did the opposite: a plain-text
warning, or a bare ValueError, and the agent had to guess the fix.

This module is the shared shape. A recipe error is one dict:

    {"code": "E_REFERENCE_MISSING", "severity": "error",
     "message": "Reference viewport 999 is not on sheet A401.",
     "where": 999, "fix": "Pick a viewport that is on the sheet."}

- "code" is stable. An agent can match on it. Codes use the E_ prefix,
  as ArchLang does. A new code goes in CATALOG, with a cause and a fix.
- "severity" is "error" or "warning". An error blocks the preview.
- "message" is one plain sentence for the user.
- "where" names the thing the error is about: an element id, a name,
  or None when the error has no one place.
- "fix" is the next step, in one sentence. None when no fix is known.
- "hints" holds extra help, one line each. It is present only when
  the error carries hints.

The change preview keeps its "warnings" list (the renderer reads it).
A recipe that raises structured errors also adds an "errors" list with
the same dicts. The renderer ignores the extra key.

Pure computation. Runs under CPython 3 and IronPython 2.7: no f-strings,
no type annotations, no nonlocal. No Revit imports.
"""

# Every code this repo raises, with its cause and its fix. One source,
# as ArchLang's error catalog is one source for `arch explain <CODE>`.
# "fix" is the next step, not a description of the problem.
CATALOG = {
    "E_READ_MISSING": {
        "cause": "The read result has no section the compute step needs.",
        "fix": "Run the read script again and check its status and error."},
    "E_SHEET_MISSING": {
        "cause": "The sheet id is not in the read result.",
        "fix": "Read the sheet again, or pick a sheet that is in the read result."},
    "E_REFERENCE_MISSING": {
        "cause": "The reference viewport is not on the sheet.",
        "fix": "Pick a viewport that is on the sheet."},
    "E_REFERENCE_NO_LABEL": {
        "cause": "The reference viewport has no label settings to copy.",
        "fix": "Pick a viewport with label settings, or set them on this one first."},
    "E_REFERENCE_NO_TYPE": {
        "cause": "The reference viewport has no viewport type to copy.",
        "fix": "Pick a viewport with a viewport type, or set one on this one first."},
    "E_SOURCE_MISSING": {
        "cause": "The source section is not in the read result.",
        "fix": "Read the source section again, or pick a section that is in the read result."},
    "E_COPY_METHOD_UNKNOWN": {
        "cause": "The copy method name is not one the recipe knows.",
        "fix": "Use 'create_detail' or 'duplicate'."},
    "E_DETAIL_NUMBER_USED": {
        "cause": "The proposed detail number is already used on the sheet.",
        "fix": "Pick a free detail number, or let the recipe propose a new one."},
    "E_DETAIL_NUMBER_NOT_INTEGER": {
        "cause": "A detail number on the sheet is not an integer.",
        "fix": "Give the viewport an integer detail number, or leave it out of the pattern."},
    "E_REQUEST_KIND": {
        "cause": "The request kind is not the kind the recipe expects.",
        "fix": "Send the request from the panel, which copies the kind."},
    "E_REQUEST_EMPTY": {
        "cause": "The request has no changed rows.",
        "fix": "Change a value in the panel first, then send the request again."},
    "E_MATERIAL_NO_ID": {
        "cause": "A request row has no material id.",
        "fix": "Send the row again from the panel, which copies the id."},
    "E_MATERIAL_DUPLICATE": {
        "cause": "One material is listed twice in the request.",
        "fix": "Keep one row per material and send the request again."},
    "E_MATERIAL_NOT_FOUND": {
        "cause": "The material is not in the model (deleted, or a different model).",
        "fix": "Read the model again and pick a material that is in it."},
    "E_MATERIAL_BAD_RGB": {
        "cause": "A color is not an RGB list of three numbers from 0 to 255.",
        "fix": "Give three whole numbers from 0 to 255."},
    "E_MATERIAL_NO_CHANGE": {
        "cause": "The row changes nothing against the current colors.",
        "fix": "Change a color in the panel, or drop the row."},
    "E_REVIT_FAILURE": {
        "cause": "Revit reported a failure for the run.",
        "fix": "Read the failure text, fix its cause, then run again."},
}

# A Revit failure whose text names a known cause gets that cause's fix.
# The match is a substring of the lower-case failure text.
_KNOWN_FAILURE_FIXES = (
    ("reload latest",
     "Click Collaborate > Reload Latest, then start again at step 3."),
    ("out of date",
     "Click Collaborate > Reload Latest, then start again at step 3."),
)


def make(code, message, fix=None, where=None, severity="error", hints=None):
    """One structured error dict.

    code     : a stable code from CATALOG, for example "E_SHEET_MISSING".
    message  : one plain sentence for the user.
    fix      : the next step, in one sentence. When None and the code is
               in CATALOG, the catalog fix is used.
    where    : the element id or name the error is about, or None.
    severity : "error" (blocks) or "warning" (does not block).
    hints    : extra help, one line each, or None.
    """
    if severity not in ("error", "warning"):
        raise ValueError("severity must be 'error' or 'warning', not %r." % (severity,))
    if fix is None:
        entry = CATALOG.get(code)
        if entry is not None:
            fix = entry["fix"]
    err = {"code": code, "severity": severity, "message": message,
           "where": where, "fix": fix}
    if hints:
        err["hints"] = list(hints)
    return err


def text(err):
    """One line for chat: "[CODE] message. Fix: fix." """
    out = "[%s] %s" % (err["code"], err["message"])
    if err.get("fix"):
        out += " Fix: %s" % err["fix"]
    for hint in err.get("hints") or []:
        out += " Hint: %s" % hint
    return out


def to_warning(err, row=None):
    """The preview warning for a structured error.

    The renderer reads "warnings", so the text carries the code and the
    fix. "blocking" follows the severity: an error blocks, a warning
    does not. "row" defaults to "where".
    """
    if row is None:
        row = err.get("where")
    return {"row": "" if row is None else str(row),
            "text": text(err),
            "blocking": err.get("severity") == "error"}


class RecipeError(ValueError):
    """A ValueError that carries a structured error dict.

    It is a ValueError, so existing `except ValueError` code still
    catches it. Read `.error` for the dict, or `str()` for the one
    line that `text()` builds.
    """

    def __init__(self, error):
        self.error = error
        ValueError.__init__(self, text(error))


def fail(code, message, fix=None, where=None, severity="error", hints=None):
    """Raise a RecipeError for one structured error."""
    raise RecipeError(make(code, message, fix=fix, where=where,
                           severity=severity, hints=hints))


def from_failure(entry):
    """A bridge "failures" entry as a structured error (issue #255).

    The bridge gives only a severity and a text. The code is
    "E_REVIT_FAILURE", and a text that names a known cause gets that
    cause's fix. "text" and "severity" stay on the dict, as
    run_checks.failure_errors returned them before.
    """
    if isinstance(entry, dict):
        severity = entry.get("severity") or entry.get("Severity") or entry.get("level") or ""
        message = (entry.get("description") or entry.get("message") or entry.get("text")
                   or entry.get("Description") or "")
    else:
        severity, message = "", entry
    message = str(message)
    fix = None
    low = message.lower()
    for needle, known in _KNOWN_FAILURE_FIXES:
        if needle in low:
            fix = known
            break
    return {"code": "E_REVIT_FAILURE",
            "severity": "error" if str(severity).strip().lower() == "error" else "warning",
            "message": message, "where": None, "fix": fix,
            "text": message}
