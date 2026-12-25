# -*- coding: utf-8 -*-
"""Read one plan area from several closed models in one run, and save it (issue #683).

Run with run_query (read-only), IronPython or CPython. The open project (doc)
sets the coordinates. Give and read all values in feet, in the plan axes of doc.

inputs:
  models      1 to 6 rows {"name": "MEP", "path": "<full path of the .rvt>"}
  min_xy      [x, y] of one corner
  max_xy      [x, y] of the other corner
  min_z,max_z lowest and highest elevation to read
  out_path    full path of a new .json file. An existing file is refused.
  categories  optional list of BuiltInCategory names
  max_rows    optional, rows per model (default 2000, max 10000)

The script opens each model detached, with all worksets open, reads it once and
closes it with Close(False). It starts no transaction.
Answer later questions from the saved file.
"""

import datetime
import io
import json
import math
import os

DEFAULT_CATEGORIES = (
    "OST_Walls", "OST_StructuralFraming", "OST_StructuralColumns", "OST_Columns",
    "OST_Floors", "OST_Doors", "OST_MechanicalEquipment", "OST_ElectricalEquipment",
    "OST_PlumbingFixtures", "OST_DuctCurves", "OST_PipeCurves", "OST_CableTray", "OST_Conduit")
MAX_MODELS = 6
MAX_ROWS = 10000


class PlanFrame(object):
    """A flat turn and a shift: internal coordinates of one model to shared coordinates."""

    def __init__(self, origin, x_axis):
        self.origin = tuple(origin)
        self.x_axis = tuple(x_axis)

    def to_shared(self, p):
        c, s = self.x_axis
        return (self.origin[0] + c * p[0] - s * p[1],
                self.origin[1] + s * p[0] + c * p[1],
                self.origin[2] + p[2])

    def from_shared(self, p):
        c, s = self.x_axis
        x, y = p[0] - self.origin[0], p[1] - self.origin[1]
        return (c * x + s * y, c * y - s * x, p[2] - self.origin[2])


def frame_from_points(origin, x_point):
    """Measure the turn from two points. No rule about the sign of an angle is needed."""
    dx, dy = x_point[0] - origin[0], x_point[1] - origin[1]
    if abs(math.hypot(dx, dy) - 1.0) > 1e-6:
        raise ValueError("The shared coordinates of a model could not be measured.")
    return PlanFrame(origin, (dx, dy))


def move_box(low, high, source, target):
    """The box around a moved box. It can be larger than the element when the plans are turned."""
    points = [target.from_shared(source.to_shared((x, y, z)))
              for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))


def overlaps(low_a, high_a, low_b, high_b):
    return all(low_a[i] <= high_b[i] and low_b[i] <= high_a[i] for i in range(3))


def number(value):
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        raise ValueError("Every limit of the area must be a finite number.")
    return value


def check_inputs(args):
    models = args.get("models")
    if not isinstance(models, list) or not 1 <= len(models) <= MAX_MODELS:
        raise ValueError("Give 1 to %d models." % MAX_MODELS)
    names = [m["name"] for m in models]
    if len(set(names)) != len(names):
        raise ValueError("Each model needs its own name.")
    for m in models:
        if not os.path.isabs(m["path"]) or not os.path.isfile(m["path"]):
            raise ValueError("No file at the path for model %s." % m["name"])
    first = [number(v) for v in args["min_xy"]] + [number(args["min_z"])]
    second = [number(v) for v in args["max_xy"]] + [number(args["max_z"])]
    if len(first) != 3 or len(second) != 3 or any(a >= b for a, b in zip(first, second)):
        raise ValueError("Each lower limit of the area must be less than its upper limit.")
    out_path = args["out_path"]
    if not os.path.isabs(out_path) or not out_path.lower().endswith(".json"):
        raise ValueError("Give the full path of a new .json file.")
    if os.path.exists(out_path):
        raise ValueError("The output file exists. Use a new name.")
    if not os.path.isdir(os.path.dirname(out_path)):
        raise ValueError("The folder of the output file does not exist.")
    limit = int(args.get("max_rows", 2000))
    if not 1 <= limit <= MAX_ROWS:
        raise ValueError("max_rows must be 1 to %d." % MAX_ROWS)
    return models, tuple(first), tuple(second), out_path, limit


def model_frame(DB, document):
    location = document.ActiveProjectLocation

    def shared(point):
        position = location.GetProjectPosition(point)
        return (position.EastWest, position.NorthSouth, position.Elevation)

    return frame_from_points(shared(DB.XYZ.Zero), shared(DB.XYZ.BasisX))


def text_parameter(DB, element, name):
    parameter = element.get_Parameter(getattr(DB.BuiltInParameter, name))
    return parameter.AsString() if parameter is not None else None


def level_name(DB, document, element):
    level = document.GetElement(element.LevelId) if element.LevelId is not None else None
    return text_parameter(DB, level, "DATUM_TEXT") if level is not None else None


def type_name(DB, document, element):
    kind = document.GetElement(element.GetTypeId())
    return text_parameter(DB, kind, "ALL_MODEL_TYPE_NAME") if kind is not None else None


def read_elements(DB, document, categories, area, host, limit):
    """Rows in the area. The filter finds candidates. Then each box is checked in the axes of doc."""
    frame = model_frame(DB, document)
    low, high = move_box(area[0], area[1], host, frame)
    near = DB.BoundingBoxIntersectsFilter(DB.Outline(DB.XYZ(*low), DB.XYZ(*high)))
    rows = []
    for category in categories:
        collector = DB.FilteredElementCollector(document)
        found = (collector.OfCategory(getattr(DB.BuiltInCategory, category))
                 .WhereElementIsNotElementType().WherePasses(near))
        for element in found:
            box = element.get_BoundingBox(None)
            if box is None:
                continue
            box_low, box_high = move_box((box.Min.X, box.Min.Y, box.Min.Z),
                                         (box.Max.X, box.Max.Y, box.Max.Z), frame, host)
            if not overlaps(box_low, box_high, area[0], area[1]):
                continue
            if len(rows) == limit:
                return rows, True
            rows.append({"category": category, "id": str(element.Id.Value),
                         "type": type_name(DB, document, element),
                         "level": level_name(DB, document, element),
                         "min_ft": [round(v, 4) for v in box_low],
                         "max_ft": [round(v, 4) for v in box_high]})
    return rows, False


def is_open(app, path):
    wanted = os.path.normcase(os.path.normpath(path))
    return any(d.PathName and os.path.normcase(os.path.normpath(d.PathName)) == wanted
               for d in app.Documents)


def open_options(DB, path):
    options = DB.OpenOptions()
    if DB.BasicFileInfo.Extract(path).IsWorkshared:
        options.DetachFromCentralOption = DB.DetachFromCentralOption.DetachAndPreserveWorksets
        options.SetOpenWorksetsConfiguration(
            DB.WorksetConfiguration(DB.WorksetConfigurationOption.OpenAllWorksets))
    return options


def file_date(path):
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S")


def read_model(DB, app, model, categories, area, host, limit):
    path = model["path"]
    row = {"name": model["name"], "file": os.path.basename(path), "file_date": file_date(path)}
    if is_open(app, path):
        row.update(status="skipped", reason="This model is open in Revit. Read it there.")
        return row
    document = None
    try:
        document = app.OpenDocumentFile(
            DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(path), open_options(DB, path))
        elements, cut = read_elements(DB, document, categories, area, host, limit)
        row.update(status="incomplete" if cut else "read", count=len(elements), elements=elements)
        if cut:
            row["reason"] = "The row limit was reached. Use a smaller area or fewer categories."
    except Exception as error:
        row.update(status="failed", reason="%s: %s" % (type(error).__name__, error))
    finally:
        if document is not None and not document.Close(False):
            row.update(status="failed", reason="Revit did not close this model. Tell the user.")
    return row


def read_areas(DB, app, document, args):
    models, low, high, out_path, limit = check_inputs(args)
    categories = list(args.get("categories") or DEFAULT_CATEGORIES)
    for category in categories:
        if not hasattr(DB.BuiltInCategory, category):
            raise ValueError("Unknown category: %s" % category)
    host = model_frame(DB, document)
    rows = [read_model(DB, app, m, categories, (low, high), host, limit) for m in models]
    saved = {"read_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "coordinates": "feet, plan axes of the open project",
             "area": {"min_ft": list(low), "max_ft": list(high)},
             "categories": categories, "models": rows}
    text = json.dumps(saved, indent=1, sort_keys=True)
    with io.open(out_path, "w", encoding="utf-8") as stream:
        stream.write(text if isinstance(text, type(u"")) else text.decode("utf-8"))
    summary = [dict((k, v) for k, v in row.items() if k != "elements") for row in rows]
    done = all(row["status"] == "read" for row in rows)
    return {"status": "read" if done else "incomplete", "out_path": out_path, "models": summary}


if "doc" in globals() and "inputs" in globals():
    from pyrevit.api import DB as REVIT_DB
    try:
        result = read_areas(REVIT_DB, doc.Application, doc, inputs)  # noqa: F821
    except (ValueError, KeyError, TypeError) as problem:
        result = {"status": "blocked", "reason": str(problem)}
