"""Offline checks for read_model_areas.py. Small fakes replace the Revit API."""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import read_model_areas as areas  # noqa: E402


class XYZ:
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


XYZ.Zero, XYZ.BasisX = XYZ(0, 0, 0), XYZ(1, 0, 0)


class Location:
    """Internal to shared: turn by `degrees`, then shift."""

    def __init__(self, degrees=0, shift=(0, 0, 0)):
        self.angle, self.shift = math.radians(degrees), shift

    def GetProjectPosition(self, p):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return NS(EastWest=c * p.X - s * p.Y + self.shift[0],
                  NorthSouth=s * p.X + c * p.Y + self.shift[1], Elevation=p.Z + self.shift[2])


class Collector:
    def __init__(self, document):
        self.rows = document.rows

    def OfCategory(self, category):
        self.rows = [r for r in self.rows if r.category == category]
        return self

    def WhereElementIsNotElementType(self):
        return self

    def WherePasses(self, box):
        return [r for r in self.rows if areas.overlaps(
            (r.box.Min.X, r.box.Min.Y, r.box.Min.Z), (r.box.Max.X, r.box.Max.Y, r.box.Max.Z), *box)]


def element(number, low, high, category="OST_Walls"):
    return NS(Id=NS(Value=number), LevelId="level", category=category, GetTypeId=lambda: "type",
              box=NS(Min=XYZ(*low), Max=XYZ(*high)),
              get_BoundingBox=lambda _view: NS(Min=XYZ(*low), Max=XYZ(*high)))


class Document:
    def __init__(self, rows=(), location=None, path=""):
        self.rows, self.PathName, self.closed = list(rows), path, []
        self.ActiveProjectLocation = location or Location()

    def GetElement(self, key):
        return NS(get_Parameter=lambda name: NS(AsString=lambda: "%s %s" % (key, name)))

    def Close(self, save):
        self.closed.append(save)
        return True


@pytest.fixture
def setup(tmp_path):
    documents, opened, detached = {}, [], []

    class Options:
        DetachFromCentralOption = None

        def SetOpenWorksetsConfiguration(self, value):
            detached.append((self.DetachFromCentralOption, value))

    def open_file(path, _options):
        opened.append(Path(path).stem)
        found = documents[Path(path).stem]
        if isinstance(found, Exception):
            raise found
        return found

    db = NS(XYZ=XYZ, Outline=lambda a, b: ((a.X, a.Y, a.Z), (b.X, b.Y, b.Z)),
            BoundingBoxIntersectsFilter=lambda outline: outline, FilteredElementCollector=Collector,
            BuiltInCategory=NS(**{n: n for n in areas.DEFAULT_CATEGORIES}),
            BuiltInParameter=NS(DATUM_TEXT="name", ALL_MODEL_TYPE_NAME="name"),
            BasicFileInfo=NS(Extract=lambda path: NS(IsWorkshared="shared" in path)),
            OpenOptions=Options, DetachFromCentralOption=NS(DetachAndPreserveWorksets="detach"),
            WorksetConfiguration=lambda option: option,
            WorksetConfigurationOption=NS(OpenAllWorksets="all"),
            ModelPathUtils=NS(ConvertUserVisiblePathToModelPath=lambda path: path))
    app = NS(Documents=[], OpenDocumentFile=open_file)
    host = Document()

    def add(name, document):
        documents[name] = document
        path = tmp_path / (name + ".rvt")
        path.write_bytes(b"x")
        return {"name": name, "path": str(path)}

    def run(models, **extra):
        args = dict(models=models, min_xy=[0, 0], max_xy=[10, 10], min_z=0, max_z=10,
                    out_path=str(tmp_path / "area.json"), **extra)
        result = areas.read_areas(db, app, host, args)
        return result, json.loads(Path(args["out_path"]).read_text(encoding="utf-8"))

    return NS(add=add, run=run, opened=opened, detached=detached, app=app, host=host, path=tmp_path)


def test_two_closed_models_are_read_once_and_saved(setup):
    structure = Document([element(1, (1, 1, 0), (2, 2, 9)), element(2, (50, 50, 0), (51, 51, 9))])
    services = Document([element(3, (3, 3, 8), (4, 9, 9), "OST_DuctCurves")])
    result, saved = setup.run([setup.add("structure", structure), setup.add("shared_mep", services)])
    assert result["status"] == "read"
    assert setup.opened == ["structure", "shared_mep"]
    assert [[e["id"] for e in m["elements"]] for m in saved["models"]] == [["1"], ["3"]]
    assert structure.closed == services.closed == [False]
    assert setup.detached == [("detach", "all")]
    assert all(m["file_date"] for m in saved["models"])
    assert "elements" not in result["models"][0]
    row = saved["models"][1]["elements"][0]
    assert row["level"] == "level name" and row["type"] == "type name"


@pytest.mark.parametrize("degrees", [0, 30, 90, -45, 180])
def test_extents_are_in_the_axes_of_the_open_project(setup, degrees):
    setup.host.ActiveProjectLocation = Location(degrees, (1000, 2000, 30))
    # The same place in the other model, which has no turn and another origin.
    x, y = 5, 6
    a = math.radians(degrees)
    e = 1000 + math.cos(a) * x - math.sin(a) * y
    n = 2000 + math.sin(a) * x + math.cos(a) * y
    other = Document([element(9, (e, n, 31), (e, n, 32))])
    _, saved = setup.run([setup.add("other", other)])
    row = saved["models"][0]["elements"][0]
    assert row["min_ft"] == pytest.approx([5, 6, 1], abs=1e-3)
    assert row["max_ft"] == pytest.approx([5, 6, 2], abs=1e-3)


def test_a_candidate_outside_the_turned_area_is_dropped(setup):
    setup.host.ActiveProjectLocation = Location(45)
    # The filter box around the turned area is larger than the area. This corner is outside the area.
    other = Document([element(9, (-7, 0.1, 1), (-6.9, 0.2, 2))])
    _, saved = setup.run([setup.add("other", other)])
    assert saved["models"][0]["elements"] == []


def test_a_failed_read_still_closes_the_model_and_reads_the_next(setup):
    broken = Document()
    broken.rows = None
    good = Document([element(1, (1, 1, 0), (2, 2, 9))])
    result, saved = setup.run([setup.add("broken", broken), setup.add("good", good)])
    assert result["status"] == "incomplete"
    assert broken.closed == [False]
    assert [m["status"] for m in saved["models"]] == ["failed", "read"]


def test_a_model_that_revit_cannot_open_is_reported(setup):
    result, _ = setup.run([setup.add("bad", RuntimeError("newer version"))])
    assert result["models"][0]["status"] == "failed"
    assert "newer version" in result["models"][0]["reason"]


def test_an_open_model_is_not_opened_or_closed(setup):
    model = setup.add("open", Document())
    current = Document(path=model["path"])
    setup.app.Documents.append(current)
    result, _ = setup.run([model])
    assert result["models"][0]["status"] == "skipped"
    assert setup.opened == [] and current.closed == []


def test_the_row_limit_is_reported(setup):
    rows = [element(i, (1, 1, 0), (2, 2, 9)) for i in range(3)]
    result, saved = setup.run([setup.add("m", Document(rows))], max_rows=2)
    assert result["status"] == "incomplete"
    assert saved["models"][0]["count"] == 2


def test_an_existing_output_file_is_refused_before_any_open(setup):
    (setup.path / "area.json").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="exists"):
        setup.run([setup.add("m", Document())])
    assert setup.opened == []
    assert (setup.path / "area.json").read_text(encoding="utf-8") == "keep"


def test_an_unknown_category_is_refused_before_any_open(setup):
    with pytest.raises(ValueError, match="Unknown category"):
        setup.run([setup.add("m", Document())], categories=["OST_Nothing"])
    assert setup.opened == []
