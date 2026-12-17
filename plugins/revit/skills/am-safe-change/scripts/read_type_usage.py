# -*- coding: utf-8 -*-
"""READ step for the purge-unused-types recipe. Read-only (run_query). Not run in Revit.

inputs: {"categories": ["Floors"],            # Floors, Walls, Roofs, Ceilings
         "materials": ["Material A", "123"]}  # optional: always list these materials

result = {"document", "categories": [...], "escaped": bool, "families_complete": bool,
          "types": [{"id", "name", "category", "placed", "material_ids": [...]}],
          "materials": [{"id", "name",
                         "used_by": [{"id", "name", "category", "placed"}]}]}

`types` holds every type of the named categories, with the number of placed
instances. `materials` holds each material that one of these types uses, plus
the ones named in inputs. `used_by` lists EVERY type that uses the material:
types of all four host categories, and loaded family types with a material
parameter (`placed` is null for a family type). Instance material parameters
and view filters are not read.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # IronPython result encoder is ASCII-only (see read_sheets.py)
HOST = [("Floors", "OST_Floors"), ("Walls", "OST_Walls"), ("Roofs", "OST_Roofs"), ("Ceilings", "OST_Ceilings")]
FAMILY_BUDGET_MS = 20000


def txt(s):
    if s is None or not ESCAPE:
        return s
    out = []
    for c in s:
        if c == "\\":
            out.append("\\\\")
        elif ord(c) < 128:
            out.append(c)
        else:
            out.append("\\u%04x" % ord(c))
    return "".join(out)


def eid_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def element_name(e):
    p = e.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    if p is not None and p.AsString():
        return p.AsString()
    try:
        return e.Name
    except AttributeError:
        pass
    for getter in ("GetValue", "__get__"):
        try:
            return getattr(DB.Element.Name, getter)(e)
        except AttributeError:
            pass
    return None


def category_names(requested):
    names = {}
    for label, _ in HOST:
        names[label.lower()] = label
        names[label.lower()[:-1]] = label
    out = []
    for value in requested or []:
        label = names.get(str(value).strip().lower())
        if label is None:
            raise ValueError("Category \"%s\" is not supported. Use Floors, Walls, Roofs or Ceilings." % value)
        if label not in out:
            out.append(label)
    if not out:
        raise ValueError("Name at least one category.")
    return out


def placed_counts(document, bic_name):
    counts = {}
    bic = getattr(DB.BuiltInCategory, bic_name)
    for inst in DB.FilteredElementCollector(document).OfCategory(bic).WhereElementIsNotElementType():
        key = eid_int(inst.GetTypeId())
        counts[key] = counts.get(key, 0) + 1
    return counts


def layer_material_ids(element_type):
    ids = []
    getter = getattr(element_type, "GetCompoundStructure", None)
    structure = getter() if getter is not None else None
    if structure is not None:
        for layer in structure.GetLayers():
            value = eid_int(layer.MaterialId)
            if value > 0 and value not in ids:
                ids.append(value)
    return ids


def parameter_material_ids(element):
    """Material-typed type parameters (family types, and system types with one)."""
    ids = []
    material = getattr(getattr(DB, "SpecTypeId", None), "Reference", None)
    material = getattr(material, "Material", None)
    for p in element.Parameters:
        try:
            if p.StorageType != DB.StorageType.ElementId or material is None:
                continue
            if p.Definition.GetDataType() != material:
                continue
            value = eid_int(p.AsElementId())
            if value > 0 and value not in ids:
                ids.append(value)
        except Exception:
            continue
    return ids


def collect(document, categories, extra_materials):
    from System.Diagnostics import Stopwatch

    wanted = category_names(categories)
    types, users, placed_by_type = [], {}, {}
    for label, bic_name in HOST:
        counts = placed_counts(document, bic_name)
        bic = getattr(DB.BuiltInCategory, bic_name)
        for t in DB.FilteredElementCollector(document).OfCategory(bic).WhereElementIsElementType():
            tid = eid_int(t.Id)
            mats = layer_material_ids(t)
            for m in parameter_material_ids(t):
                if m not in mats:
                    mats.append(m)
            row = {"id": tid, "name": txt(element_name(t) or ""), "category": label,
                   "placed": int(counts.get(tid, 0)), "material_ids": mats}
            placed_by_type[tid] = row
            if label in wanted:
                types.append(row)
            for m in mats:
                users.setdefault(m, []).append({"id": tid, "name": row["name"], "category": label,
                                                "placed": row["placed"]})
    clock = Stopwatch.StartNew()
    complete = True
    for symbol in DB.FilteredElementCollector(document).OfClass(DB.FamilySymbol):
        if clock.ElapsedMilliseconds > FAMILY_BUDGET_MS:
            complete = False
            break
        sid = eid_int(symbol.Id)
        category = symbol.Category.Name if symbol.Category is not None else "Family type"
        for m in parameter_material_ids(symbol):
            users.setdefault(m, []).append({"id": sid, "name": txt(element_name(symbol) or ""),
                                            "category": txt(category), "placed": None})
    wanted_ids = set()
    for t in types:
        wanted_ids.update(t["material_ids"])
    by_name = {}
    materials = {}
    for mat in DB.FilteredElementCollector(document).OfClass(DB.Material):
        materials[eid_int(mat.Id)] = mat
        by_name.setdefault((mat.Name or "").lower(), []).append(eid_int(mat.Id))
    for token in extra_materials or []:
        text = str(token).strip()
        if text.isdigit() and int(text) in materials:
            wanted_ids.add(int(text))
        elif text.lower() in by_name:
            wanted_ids.update(by_name[text.lower()])
        else:
            raise ValueError("Material \"%s\" was not found." % text)
    out = []
    for mid in sorted(wanted_ids):
        mat = materials.get(mid)
        if mat is not None:
            out.append({"id": mid, "name": txt(mat.Name), "used_by": users.get(mid, [])})
    return {"document": txt(document.Title), "categories": wanted, "escaped": ESCAPE,
            "families_complete": complete, "types": types, "materials": out}


if "inputs" in globals():
    result = collect(doc, inputs.get("categories"), inputs.get("materials"))  # noqa: F821
