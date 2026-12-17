# -*- coding: utf-8 -*-
"""Shared guard for the apply scripts that write geometry (split, room views, toposolid, level alignment).

Runs under IronPython 2.7 (inside Revit) and CPython 3 (tests). No f-strings, no nonlocal.
This module never imports Revit. The caller passes the `DB` namespace, so tests can pass a fake.

The guard runs one change like this:
    1. recheck()   -> list of problems. Any problem stops the run before a transaction starts.
    2. Start a TransactionGroup and ONE Transaction in it, call apply(), commit the transaction.
    3. verify(applied) -> list of problems, read from the model AFTER the commit.
       Revit events (added / modified / deleted ids) are compared with the reviewed effects.
    4. Any problem or any exception: roll the whole group back. Nothing stays in the model.
       No problem: assimilate the group, so the user sees one undo step and one Keep/Discard.

Outcome statuses: "applied", "stale", "rolled_back", "transaction_unresolved".
`raise_unless_applied(outcome)` raises ApplyStopped for every status except "applied".
"""

MAX_EVENT_IDS = 2000

APPLIED = "applied"
STALE = "stale"
ROLLED_BACK = "rolled_back"
UNRESOLVED = "transaction_unresolved"


class ApplyStopped(ValueError):
    """The change did not stay in the model. outcome says why."""

    def __init__(self, outcome):
        ValueError.__init__(self, "%s: %s" % (outcome.get("status"), "; ".join(outcome.get("problems") or [])[:900]))
        self.outcome = outcome


def id_text(item):
    """Decimal text of an ElementId. Revit 2024+ has .Value; older builds have .IntegerValue."""
    try:
        return str(item.Value)
    except AttributeError:
        return str(item.IntegerValue)


# Revit changes these housekeeping elements (plain Element, no category; one has an empty name) with almost any edit (seen live on Revit 2026 for a
# Toposolid vertex change). They are not model content, so the effect check ignores them.
BOOKKEEPING_NAMES = ("System Data", "AutoJoin Tracker Element", "")


def is_bookkeeping(document, item):
    try:
        element = document.GetElement(item)
        return (element is not None and element.Category is None and element.GetType().Name == "Element"
                and element.Name in BOOKKEEPING_NAMES)
    except Exception:
        return False


class EffectRecorder(object):
    """Collects the element ids that DocumentChanged reports for one document."""

    def __init__(self, document):
        self.document = document
        self.events = []
        self.faults = []

    def attach(self):
        self.document.Application.DocumentChanged += self.on_changed

    def detach(self):
        try:
            self.document.Application.DocumentChanged -= self.on_changed
        except Exception:
            self.faults.append("The change recorder could not be detached.")

    def on_changed(self, sender, event):
        try:
            if not event.GetDocument().Equals(self.document):
                self.faults.append("An event came from another document.")
                return
            row = {"operation": str(event.Operation)}
            for key, items in (("added", event.GetAddedElementIds()), ("modified", event.GetModifiedElementIds()),
                               ("deleted", event.GetDeletedElementIds())):
                found = set()
                for item in items:
                    if len(found) >= MAX_EVENT_IDS:
                        raise ValueError("too many ids")
                    if key == "modified" and is_bookkeeping(self.document, item):
                        continue
                    found.add(id_text(item))
                row[key] = found
            self.events.append(row)
        except Exception:
            self.faults.append("A change event could not be read.")

    def committed(self):
        """The effects of the one committed transaction, or None."""
        rows = [row for row in self.events if row["operation"] == "TransactionCommitted"]
        if len(rows) != 1:
            return None
        return rows[0]


def extra_added_problems(extras, describe, owner_ids, allowed_categories, limit):
    """Bounded check for added ids that the preview did not list (for example Revit's own helper elements).

    describe(id_text) returns (category_value, owner_view_value), or None when the element is gone.
    An extra passes only when a new view owns it, or it has no category, or its category is in
    allowed_categories. At most `limit` extras pass. Anything else is a problem.
    """
    problems = []
    if len(extras) > limit:
        problems.append("Revit reported %s extra added ids, the limit is %s." % (len(extras), limit))
    unexpected = 0
    for item in extras:
        facts = describe(item)
        if facts is None:
            unexpected += 1
            continue
        category, owner = facts
        if owner in owner_ids or category is None or category in allowed_categories:
            continue
        unexpected += 1
    if unexpected:
        problems.append("Revit added %s extra element(s) that no new view owns and that are not helper kinds." % unexpected)
    return problems


def effect_problems(actual, expected, exact=("added", "modified", "deleted")):
    """Compare Revit's reported effects with the reviewed effects.

    actual and expected map "added", "modified", "deleted" to sets of id text.
    A key in `exact` must match exactly. Other keys may only be a subset of expected.
    """
    problems = []
    if actual is None:
        return ["Revit did not report exactly one committed transaction."]
    missing = set(expected.get("added_includes") or ()) - set(actual.get("added") or ())
    if missing:
        problems.append("Revit did not report %s expected new ids as added." % len(missing))
    check = expected.get("added_extra_check")
    if check is not None:
        extras = set(actual.get("added") or ()) - set(expected.get("added_includes") or ())
        problems.extend(check(extras))
    for key in ("added", "modified", "deleted"):
        if expected.get(key) is None and key == "added" and "added_includes" in expected:
            continue  # the new ids are not known before the change (for example a floor and its sketch)
        want = set(expected.get(key) or ())
        got = set(actual.get(key) or ())
        if key in exact:
            if got != want:
                problems.append("Revit reported %s %s ids, the preview expects %s." % (len(got), key, len(want)))
        elif got - want:
            problems.append("Revit reported %s %s ids outside the preview." % (len(got - want), key))
    return problems


def run_group(document, DB, name, recheck, apply, verify, expected_effects=None, exact=("added", "modified", "deleted")):
    """Run one guarded change. Returns an outcome dict. Never raises for a model problem.

    expected_effects is a dict, or a function that returns one after apply() ran (new ids are known only then).
    """
    problems = list(recheck() or [])
    if problems:
        return {"status": STALE, "problems": problems, "committed": False}
    status = DB.TransactionStatus
    group = DB.TransactionGroup(document, name)
    transaction = DB.Transaction(document, name)
    recorder = EffectRecorder(document)
    recorder.attach()
    problems = []
    applied = None
    started = False
    try:
        try:
            if group.Start() != status.Started:
                raise ValueError("Revit did not start the change group.")
            started = True
            if transaction.Start() != status.Started:
                raise ValueError("Revit did not start the change transaction.")
            applied = apply()
            if transaction.Commit() != status.Committed or transaction.GetStatus() != status.Committed:
                raise ValueError("Revit did not commit the change transaction.")
            problems.extend(verify(applied) or [])
            wanted = expected_effects() if callable(expected_effects) else expected_effects
            if wanted is not None:
                problems.extend(effect_problems(recorder.committed(), wanted, exact))
            problems.extend(recorder.faults)
        except Exception as exc:
            problems.append("%s: %s" % (type(exc).__name__, exc))
        finally:
            try:
                if transaction.GetStatus() == status.Started:
                    transaction.RollBack()
            except Exception:
                problems.append("The transaction could not be rolled back.")
        if not started:
            return {"status": ROLLED_BACK, "problems": problems, "committed": False}
        if problems:
            try:
                done = group.RollBack() == status.RolledBack and group.GetStatus() == status.RolledBack
            except Exception:
                done = False
            if not done:
                return {"status": UNRESOLVED, "problems": problems + ["Revit did not confirm the rollback."],
                        "committed": True}
            return {"status": ROLLED_BACK, "problems": problems, "committed": False}
        try:
            kept = group.Assimilate() == status.Committed
        except Exception:
            kept = False
        if not kept:
            return {"status": UNRESOLVED, "problems": ["Revit did not close the change group."], "committed": True}
        return {"status": APPLIED, "problems": [], "committed": True, "applied": applied}
    finally:
        recorder.detach()


def raise_unless_applied(outcome):
    if outcome.get("status") != APPLIED:
        raise ApplyStopped(outcome)
    return outcome


def close(a, b, tolerance):
    return abs(a - b) <= tolerance


def points_close(first, second, tolerance):
    if len(first) != len(second):
        return False
    for i in range(len(first)):
        if abs(first[i] - second[i]) > tolerance:
            return False
    return True
