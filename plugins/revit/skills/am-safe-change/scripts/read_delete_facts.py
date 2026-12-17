"""READ-ONLY facts about the deleted ids of a dry run (issue #428). Use with run_query.

A dry run of a detail item edit can list deleted elements that the script did not
delete. The record holds only ids. After the dry run, Revit has rolled back, so the
elements exist again. This script reads, for each id, the facts that
scripts/lib/side_effects.py label_deletes() needs.

inputs: {"ids": [123, 456]}      (changes.deleted ids of the dry run)

result = {"document": title,
          "facts": {"<id>": {"exists": bool, "class": str, "category": str or None,
                             "name": str or None, "is_symbol": bool,
                             "family": family name or None,
                             "instances": number of elements that use the type (symbols only),
                             "in_family_symbols": True when Family.GetFamilySymbolIds() lists
                                                  the id (symbols only, else None),
                             "host_id": id of the host element or None}}}
Pass result["facts"] to side_effects.label_deletes(). It changes nothing in the model.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
from pyrevit.api import DB

try:
    import System

    def make_id(n):
        return DB.ElementId(System.Int64(int(n)))
except ImportError:
    def make_id(n):
        return DB.ElementId(int(n))


def id_int(element_id):
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


def element_name(el):
    try:
        return DB.Element.Name.GetValue(el)
    except Exception:
        return None


def count_users(symbol):
    """Number of family instances that use the symbol."""
    n = 0
    for _ in DB.FilteredElementCollector(doc).WherePasses(  # noqa: F821
            DB.FamilyInstanceFilter(doc, symbol.Id)):  # noqa: F821
        n += 1
    return n


def host_id_of(el):
    host = getattr(el, "Host", None)
    return None if host is None else id_int(host.Id)


def read_one(i):
    el = doc.GetElement(make_id(i))  # noqa: F821
    if el is None:
        return {"exists": False, "class": None, "category": None, "name": None,
                "is_symbol": False, "family": None, "instances": None,
                "in_family_symbols": None, "host_id": None}
    row = {"exists": True, "class": type(el).__name__,
           "category": el.Category.Name if el.Category is not None else None,
           "name": element_name(el), "is_symbol": False, "family": None,
           "instances": None, "in_family_symbols": None, "host_id": None}
    if isinstance(el, DB.FamilySymbol):
        row["is_symbol"] = True
        family = el.Family
        row["family"] = family.Name
        row["instances"] = count_users(el)
        listed = set(id_int(x) for x in family.GetFamilySymbolIds())
        row["in_family_symbols"] = id_int(el.Id) in listed
    elif isinstance(el, DB.FamilyInstance):
        row["host_id"] = host_id_of(el)
    return row


def main():
    ids = [int(i) for i in inputs.get("ids") or []]  # noqa: F821
    return {"document": doc.Title,  # noqa: F821
            "facts": dict((str(i), read_one(i)) for i in ids)}


result = main()
