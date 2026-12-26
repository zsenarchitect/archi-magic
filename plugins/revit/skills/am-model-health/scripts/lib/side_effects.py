# -*- coding: utf-8 -*-
"""Side-effect counts after a dry run for the am-safe-change skill.

Issue #28: a change to 10 materials reported modified_count 1143 (292
floors, 831 keynote tags, legend components). That is normal: dependent
elements regenerate. But the number is large and can alarm the user.

This module turns a change preview and a dry-run result into two
numbers: elements the script edited on purpose, and dependent elements
Revit regenerated. It also warns when a category appears that the
preview did not expect.

Pure computation. Runs under CPython 3 and IronPython 2.7: no f-strings,
no type annotations, no nonlocal. No Revit imports.

Dry-run result shape (what run_modify returns, bare or inside the run
envelope under "result"):
    {"modified_count": 1143,
     "modified_by_category": {"Floors": 292, "Keynote Tags": 831, ...}}
"modified_count" is the number of elements Revit lists as changed by
the transaction. "modified_by_category" groups that count by category.
The apply scripts return only the elements they touched, so these two
keys come from the agent runtime, not from the apply script.
"""


def _rows(changes, kind):
    """Element ids and categories listed in changes[kind]: ([id], [category])."""
    ids, cats = [], []
    for row in changes.get(kind) or []:
        if isinstance(row, dict):
            rid = row.get("id", row.get("element_id"))
            if rid is not None:
                ids.append(int(rid))
            cats.append(row.get("category") or "(no category)")
        else:
            ids.append(int(row))
    return ids, cats


def _changes_by_category(changes, listed_categories):
    """{category: count} from changes["by_category"], flat or nested by kind."""
    raw = changes.get("by_category") or {}
    nested = any(k in raw for k in ("added", "modified", "deleted")) and all(
        isinstance(v, dict) for v in raw.values())
    out = {}
    for part in (raw.values() if nested else [raw]):
        for cat, n in part.items():
            out[cat] = out.get(cat, 0) + int(n)
    if not out:
        for cat in listed_categories:
            out[cat] = out.get(cat, 0) + 1
    return out


def read_changes(record):
    """The "changes" block of a runtime run record, as one flat dict, or None.

    The pyRevit agent runtime saves each run as a record with a top-level
    "changes" block: added, added_count, modified, modified_count, deleted,
    deleted_count, by_category and transactions. "added", "modified" and
    "deleted" list element ids, or {"id", "category", "name"} rows. A
    list can be shorter than its count: the record may cut it.

    Returns {"added_ids", "modified_ids", "deleted_ids", "added_count",
    "modified_count", "deleted_count", "total_count", "by_category"}.
    A count that the record leaves out is the length of its list.
    total_count is added + modified + deleted. It is the number of
    elements the transaction changed, like the flat "modified_count".
    """
    if not isinstance(record, dict):
        return None
    if isinstance(record.get("response"), dict) and "changes" not in record:
        record = record["response"]
    changes = record.get("changes")
    if not isinstance(changes, dict):
        return None
    out = {}
    cats = []
    for kind in ("added", "modified", "deleted"):
        ids, kind_cats = _rows(changes, kind)
        cats.extend(kind_cats)
        out[kind + "_ids"] = ids
        count = changes.get(kind + "_count")
        out[kind + "_count"] = len(ids) if count is None else int(count)
    out["total_count"] = (out["added_count"] + out["modified_count"]
                          + out["deleted_count"])
    out["by_category"] = _changes_by_category(changes, cats)
    return out


def unwrap_dryrun(data):
    """The dry-run result dict, bare or inside the run envelope.

    A runtime run record (with a "changes" block) comes back as the flat
    shape: "modified_count" (all changed elements) and
    "modified_by_category". The flat shape stays as it was.
    """
    if isinstance(data, dict) and isinstance(data.get("response"), dict) \
            and "result" not in data and "changes" not in data:
        data = data["response"]
    if isinstance(data, dict) and "modified_count" not in data:
        ch = read_changes(data)
        if ch is not None:
            flat = dict(ch)
            flat["modified_count"] = ch["total_count"]
            flat["modified_by_category"] = ch["by_category"]
            return flat
    if "result" in data and "modified_count" not in data:
        data = data["result"]
    if data is None:
        raise ValueError("The dry run has no result (check status and error).")
    return data


def summarize(preview, dryrun, edited_categories):
    """Two numbers plus a warning list for one dry run.

    preview            : the change-preview dict (has "steps" and the
                         optional "expected_dependent_categories").
    dryrun             : the dry-run result dict (see module docstring).
    edited_categories  : categories of the elements the preview edits
                         on purpose (for example ["Sheets"]).

    Returns a dict with keys: available, edited, modified_count,
    regenerated, by_category ([(category, count, kind)] sorted by
    count, largest first), unexpected ([category, ...]),
    explanation (one sentence), warnings ([text, ...]).
    kind is "edited", "expected" or "unexpected".
    """
    edited = len(preview.get("steps") or [])
    expected = set(preview.get("expected_dependent_categories") or [])
    edited_cats = set(edited_categories or [])
    dry = unwrap_dryrun(dryrun)
    modified = dry.get("modified_count")
    if modified is None:
        return {"available": False, "edited": edited, "modified_count": None,
                "regenerated": None, "by_category": [], "unexpected": [],
                "explanation": "",
                "warnings": ["The dry-run result has no modified_count, "
                             "so the regenerated count is unknown."]}
    by_cat = dry.get("modified_by_category") or {}
    regenerated = modified - edited
    warnings = []
    if regenerated < 0:
        warnings.append("The dry run reports %d changed elements, fewer "
                        "than the %d preview steps. Treat the dry run as "
                        "stale and read the model again." % (modified, edited))
        regenerated = 0
    rows = []
    for cat in sorted(by_cat, key=lambda c: -by_cat[c]):
        if cat in edited_cats:
            kind = "edited"
        elif cat in expected:
            kind = "expected"
        else:
            kind = "unexpected"
        rows.append((cat, by_cat[cat], kind))
    unexpected = [cat for cat, _n, kind in rows if kind == "unexpected"]
    for cat in unexpected:
        warnings.append("Unexpected category in the dry run: %s (%d). The "
                        "change does not target it. Check it before you "
                        "apply." % (cat, by_cat[cat]))
    dependents = [cat for cat, _n, kind in rows if kind in ("expected", "unexpected")]
    if dependents:
        explanation = ("%s use or show the changed elements, so Revit "
                       "redraws them when the change applies."
                       % _join_names(dependents))
    else:
        explanation = "No dependent elements changed."
    return {"available": True, "edited": edited, "modified_count": modified,
            "regenerated": regenerated, "by_category": rows,
            "unexpected": unexpected, "explanation": explanation,
            "warnings": warnings}


def _join_names(names):
    """'A, B and C' for a short list of names."""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return "%s and %s" % (names[0], names[1])
    return "%s and %s" % (", ".join(names[:-1]), names[-1])


def text_table(summary):
    """Compact text of the side-effect counts, for chat."""
    if not summary["available"]:
        return "Side effects: unknown. " + " ".join(summary["warnings"])
    out = ["Side effects of this dry run:",
           "Edited on purpose: %d." % summary["edited"],
           "Regenerated by Revit: %d of %d changed in total."
           % (summary["regenerated"], summary["modified_count"])]
    if summary["by_category"]:
        parts = ["%s %d%s" % (cat, n, " (edited)" if kind == "edited"
                              else (" (expected)" if kind == "expected"
                                    else " (unexpected)"))
                 for cat, n, kind in summary["by_category"]]
        out.append("By category: %s." % ", ".join(parts))
    out.append("Why: %s" % summary["explanation"])
    for w in summary["warnings"]:
        out.append("WARN: %s" % w)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Deleted elements in a dry run (issue #428)
#
# A dry run can list deleted elements that the script did not delete. After
# a type-driving edit of a detail item family, Revit can drop a cached type
# variant: a FamilySymbol of the edited family that no element uses and that
# GetFamilySymbolIds() does not list. Elements hosted on an edited element
# can also be listed. The dry-run record names only the ids. A read-only
# query gives the facts for each deleted id. This function labels them.
# Not verified in Revit: why Revit drops the variant. The label only states
# what the facts show.

HIDDEN_VARIANT = "hidden family type variant, no users"
HOSTED_DEPENDENT = "hosted on an edited element"
UNEXPLAINED = "unexplained delete"


def label_deletes(deleted_ids, facts, edited_families=None, edited_ids=None):
    """Label each deleted id of a dry run.

    deleted_ids     : ids from changes.deleted.
    facts           : {id: {"is_symbol": bool, "family": name, "instances": int,
                      "in_family_symbols": bool, "host_id": id or None}} from a
                      read-only query. "instances" is the number of elements
                      that use the type. "in_family_symbols" is True when
                      Family.GetFamilySymbolIds() lists the id. An id with
                      no facts stays unexplained.
    edited_families : names of the families that the change edits.
    edited_ids      : ids of the elements that the change edits.

    Returns [{"id", "kind", "reason"}], kind one of HIDDEN_VARIANT,
    HOSTED_DEPENDENT, UNEXPLAINED. Only the first two are expected.
    Never report an UNEXPLAINED id as expected: show it to the user.
    """
    families = set(edited_families or [])
    edited = set(int(i) for i in (edited_ids or []))
    facts = facts or {}
    out = []
    for raw in deleted_ids or []:
        i = int(raw)
        f = facts.get(i) or facts.get(str(i)) or {}
        if (f.get("is_symbol") and f.get("family") in families
                and f.get("instances") == 0 and f.get("in_family_symbols") is False):
            out.append({"id": i, "kind": HIDDEN_VARIANT,
                        "reason": "A type of the edited family %s with no "
                                  "users. Family.GetFamilySymbolIds() does not "
                                  "list it." % f.get("family")})
        elif f.get("host_id") is not None and int(f["host_id"]) in edited:
            out.append({"id": i, "kind": HOSTED_DEPENDENT,
                        "reason": "Its host %d is edited by this change."
                                  % int(f["host_id"])})
        else:
            out.append({"id": i, "kind": UNEXPLAINED,
                        "reason": "No fact explains this delete. Read the "
                                  "element before you apply."})
    return out


def deletes_text(labels):
    """Chat lines for label_deletes(): one line per kind, ids listed."""
    if not labels:
        return "No deleted elements."
    out = []
    for kind in (HIDDEN_VARIANT, HOSTED_DEPENDENT, UNEXPLAINED):
        rows = [r for r in labels if r["kind"] == kind]
        if not rows:
            continue
        ids = ", ".join(str(r["id"]) for r in rows[:10])
        if len(rows) > 10:
            ids += ", and %d more" % (len(rows) - 10)
        line = "Deleted, %s (%d): %s. %s" % (kind, len(rows), ids, rows[0]["reason"])
        out.append(("WARN: " if kind == UNEXPLAINED else "") + line)
    return "\n".join(out)
