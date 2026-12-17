"""Offline unit tests for plugins/core/skills/am-model-viewer/scripts/export_rhino_json.py.

Uses pure-Python stub Rhino objects; no Rhino 8 runtime required.
"""
import json
import sys
import types
import uuid
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import export_rhino_json as exporter  # noqa: E402
import workspace_model  # noqa: E402


class FakePoint(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = float(x), float(y), float(z)


class FakeFace(object):
    def __init__(self, a, b, c, d=None):
        self.A, self.B, self.C = a, b, c
        self.D = c if d is None else d
        self.IsQuad = d is not None and d != c


class FakeMesh(object):
    def __init__(self, vertices, faces):
        self.Vertices = [FakePoint(*v) for v in vertices]
        self.Faces = [FakeFace(*f) for f in faces]


class FakeBBox(object):
    def __init__(self, bmin, bmax):
        self.Min = FakePoint(*bmin)
        self.Max = FakePoint(*bmax)
        self.IsValid = True


class FakeBrep(object):
    def __init__(self, render_meshes=None, fallback_meshes=None, bbox=None):
        self._render = list(render_meshes or [])
        self._fallback = list(fallback_meshes or [])
        self._bbox = bbox

    def GetMeshes(self, _mesh_type=None):
        return list(self._render)

    def CreateMeshes(self):
        return list(self._fallback)

    def GetBoundingBox(self, _accurate=True):
        return self._bbox


class FakeExtrusion(object):
    def __init__(self, brep, render_meshes=None):
        self._brep = brep
        self._render = list(render_meshes or [])

    def GetMeshes(self, _mesh_type=None):
        return list(self._render)

    def ToBrep(self):
        return self._brep


class FakeSubD(object):
    def __init__(self, brep):
        self._brep = brep

    def GetMeshes(self, _mesh_type=None):
        return []

    def ToBrep(self):
        return self._brep


class FakeColor(object):
    def __init__(self, r, g, b):
        self.R, self.G, self.B = r, g, b


class FakeMaterial(object):
    def __init__(self, name, rgb):
        self.Name = name
        self.DiffuseColor = FakeColor(*rgb)


class FakeLayer(object):
    def __init__(self, index, full_path, visible=True, parent_id=None, color=(180, 180, 180),
                 layer_id=None, render_material_index=-1):
        self.Index = index
        self.Id = layer_id or str(uuid.uuid5(uuid.NAMESPACE_DNS, "layer-" + str(index) + full_path))
        self.FullPath = full_path
        self.Name = full_path.split("::")[-1]
        self.ParentLayerId = parent_id
        self.IsVisible = visible
        self.IsDeleted = False
        self.Color = FakeColor(*color)
        self.RenderMaterialIndex = render_material_index


class FakeAttributes(object):
    def __init__(self, layer_index=0, name="", user_strings=None, material_index=-1):
        self.LayerIndex = layer_index
        self.Name = name
        self._user_strings = dict(user_strings or {})
        self.MaterialIndex = material_index

    def GetUserStrings(self):
        return dict(self._user_strings)


class FakeRhinoObject(object):
    def __init__(self, geom, layer_index=0, name="", user_strings=None, material_index=-1,
                 obj_id=None, hidden=False, deleted=False, object_type="Brep", render_meshes=None):
        self.Id = obj_id or str(uuid.uuid4())
        self.Geometry = geom
        self.Attributes = FakeAttributes(
            layer_index=layer_index,
            name=name,
            user_strings=user_strings,
            material_index=material_index,
        )
        self.IsHidden = hidden
        self.IsDeleted = deleted
        self.ObjectType = object_type
        self._render_meshes = render_meshes

    def GetMeshes(self, mesh_type=None):
        if self._render_meshes is not None:
            return list(self._render_meshes)
        if hasattr(self.Geometry, "GetMeshes"):
            return self.Geometry.GetMeshes(mesh_type)
        return []


class FakeTransform(object):
    def __init__(self, m):
        for r in range(4):
            for c in range(4):
                setattr(self, "M%d%d" % (r, c), float(m[r][c]))


class FakeInstanceDef(object):
    def __init__(self, name, objects):
        self.Name = name
        self._objects = list(objects)

    def GetObjects(self):
        return list(self._objects)


class FakeInstanceObject(FakeRhinoObject):
    def __init__(self, idef, xform, layer_index=0, name="", obj_id=None):
        super().__init__(geom=None, layer_index=layer_index, name=name, obj_id=obj_id, object_type="InstanceReference")
        self.InstanceDefinition = idef
        self.InstanceXform = xform


class FakeNamedView(object):
    def __init__(self, name):
        self.Name = name


class FakeDoc(object):
    def __init__(self, layers, objects, unit_system="Feet", name="SampleModel.3dm",
                 materials=None, notes="", named_views=None):
        self.Layers = list(layers)
        self.Objects = list(objects)
        self.ModelUnitSystem = unit_system
        self.Name = name
        self.Materials = list(materials or [])
        self.Notes = notes
        self.NamedViews = [FakeNamedView(n) for n in (named_views or [])]
        self.Views = types.SimpleNamespace(
            ActiveView=types.SimpleNamespace(ActiveViewport=types.SimpleNamespace(Name="Perspective"))
        )


def unit_box_mesh(size=1.0, offset=(0.0, 0.0, 0.0)):
    ox, oy, oz = offset
    s = float(size)
    verts = [
        (ox, oy, oz), (ox + s, oy, oz), (ox + s, oy + s, oz), (ox, oy + s, oz),
        (ox, oy, oz + s), (ox + s, oy, oz + s), (ox + s, oy + s, oz + s), (ox, oy + s, oz + s),
    ]
    # 6 quad faces -> 12 triangles
    faces = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (2, 3, 7, 6),
        (1, 2, 6, 5),
        (3, 0, 4, 7),
    ]
    return FakeMesh(verts, faces)


def mesh_bounds_ft(element):
    v = element["mesh"]["vertices"]
    xs, ys, zs = v[0::3], v[1::3], v[2::3]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def test_unit_conversion_to_feet_matches_across_mm_m_in_and_ft():
    cases = [
        ("Feet", 1.0),
        ("Inches", 12.0),
        ("Millimeters", 304.8),
        ("Meters", 0.3048),
    ]
    boxes = []
    for unit_name, edge in cases:
        lay = FakeLayer(0, "Option A::Walls")
        obj = FakeRhinoObject(unit_box_mesh(size=edge), layer_index=0)
        doc = FakeDoc([lay], [obj], unit_system=unit_name)
        data, summary, _ = exporter.build_rhino_export(doc)
        workspace_model.validate_model(data)
        assert data["source"]["app"] == "rhino"
        assert data["units"] == "ft"
        assert summary["elements"] == 1
        assert summary["triangles"] == 12
        bmin, bmax = mesh_bounds_ft(data["elements"][0])
        boxes.append((bmin, bmax))
    for bmin, bmax in boxes:
        assert bmin == pytest.approx((0.0, 0.0, 0.0), abs=1e-4)
        assert bmax == pytest.approx((1.0, 1.0, 1.0), abs=1e-4)


def test_geometry_sources_brep_extrusion_subd_and_nested_block_instance():
    lay = FakeLayer(0, "Option A::Massing", color=(0, 0, 0))  # near-black -> remapped to [200, 200, 200]
    tri_mesh = FakeMesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])

    brep_render = FakeBrep(render_meshes=[tri_mesh])
    brep_fallback = FakeBrep(render_meshes=[], fallback_meshes=[tri_mesh])
    extrusion = FakeExtrusion(brep_fallback)
    subd = FakeSubD(brep_fallback)

    # Nested block instance: inner shifts +2 X, outer shifts +10 X -> total +12 X.
    leaf_obj = FakeRhinoObject(tri_mesh, layer_index=0)
    inner_def = FakeInstanceDef("InnerBlock", [leaf_obj])
    inner_xf = FakeTransform([[1, 0, 0, 2], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    inner_inst = FakeInstanceObject(inner_def, inner_xf, layer_index=0)
    outer_def = FakeInstanceDef("OuterBlock", [inner_inst])
    outer_xf = FakeTransform([[1, 0, 0, 10], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    outer_inst = FakeInstanceObject(outer_def, outer_xf, layer_index=0, name="Tower Block")

    objs = [
        FakeRhinoObject(brep_render, layer_index=0),
        FakeRhinoObject(brep_fallback, layer_index=0),
        FakeRhinoObject(extrusion, layer_index=0),
        FakeRhinoObject(subd, layer_index=0),
        outer_inst,
    ]
    doc = FakeDoc([lay], objs, unit_system="Feet")
    data, summary, _ = exporter.build_rhino_export(doc, privacy="private")
    workspace_model.validate_model(data)
    assert summary["elements"] == 5
    assert summary["triangles"] == 5
    # Near-black layer color was remapped.
    assert data["elements"][0]["color"] == [200, 200, 200]
    # Check transformed nested block instance vertex X coordinates (12 and 13).
    inst_el = data["elements"][4]
    bmin, bmax = mesh_bounds_ft(inst_el)
    assert bmin == pytest.approx((12.0, 0.0, 0.0), abs=1e-4)
    assert bmax == pytest.approx((13.0, 1.0, 0.0), abs=1e-4)
    assert inst_el["family"] == "OuterBlock"


def test_parent_aware_visibility_and_stray_crop_and_option_root():
    parent_off = FakeLayer(0, "Option A", visible=False)
    child_on = FakeLayer(1, "Option A::Walls", visible=True, parent_id=parent_off.Id)
    opt_b = FakeLayer(2, "Option B", visible=True)
    opt_b_walls = FakeLayer(3, "Option B::Walls", visible=True, parent_id=opt_b.Id)

    mesh = unit_box_mesh(2.0)
    o_hidden_parent = FakeRhinoObject(mesh, layer_index=1)
    o_hidden_obj = FakeRhinoObject(mesh, layer_index=3, hidden=True)
    o_stray = FakeRhinoObject(
        FakeBrep(render_meshes=[mesh], bbox=FakeBBox((5000, 0, 0), (5002, 2, 2))),
        layer_index=3,
    )
    o_good = FakeRhinoObject(
        FakeBrep(render_meshes=[mesh], bbox=FakeBBox((0, 0, 0), (2, 2, 2))),
        layer_index=3,
    )
    doc = FakeDoc([parent_off, child_on, opt_b, opt_b_walls], [o_hidden_parent, o_hidden_obj, o_stray, o_good])
    data, summary, _ = exporter.build_rhino_export(doc, option_root="Option B", z_min=-50.0, max_radius=500.0)
    assert summary["elements"] == 1
    assert summary["skipped"]["hidden"] == 2
    assert summary["skipped"]["stray"] == 1
    assert data["elements"][0]["id"] == o_good.Id


def test_caps_elements_triangles_params_and_deadline():
    lay = FakeLayer(0, "Massing")
    many_params = {"Key_%02d" % i: "Val_%02d" % i for i in range(60)}
    objs = [
        FakeRhinoObject(unit_box_mesh(1.0), layer_index=0, name="Box %d" % i, user_strings=many_params)
        for i in range(5)
    ]
    doc = FakeDoc([lay], objs)

    # Element cap + param cap (40)
    data, summary, _ = exporter.build_rhino_export(doc, max_elements=2, max_params=40)
    assert summary["elements"] == 2
    assert summary["skipped"]["over_element_cap"] == 3
    assert len(data["elements"][0]["params"]) == 40

    # Triangle cap (each box = 12 tris; cap 25 allows 2 boxes)
    _, summary_tri, _ = exporter.build_rhino_export(doc, max_triangles=25)
    assert summary_tri["elements"] == 2
    assert summary_tri["triangles"] == 24
    assert summary_tri["skipped"]["over_triangle_cap"] == 3

    # Deadline (240s simulated via fake clock: 0, 100, 250 -> stops after 1 element)
    ticks = iter([0.0, 100.0, 250.0, 300.0])
    data_dl, summary_dl, _ = exporter.build_rhino_export(doc, deadline_seconds=240.0, clock=lambda: next(ticks))
    assert data_dl["truncated"] is True
    assert summary_dl["truncated"] is True
    assert summary_dl["elements"] == 1
    assert summary_dl["skipped"]["deadline"] == 4
    workspace_model.validate_model(data_dl)


def test_privacy_private_vs_public_and_readback_refuses_leaks(tmp_path):
    lay = FakeLayer(0, "Option 1::Building::Walls", visible=True)
    mat = FakeMaterial("Proprietary Stone Finish", (140, 130, 120))
    obj = FakeRhinoObject(
        unit_box_mesh(4.0),
        layer_index=0,
        name="Executive Suite Wall",
        user_strings={"CostCode": "CSI-09-SECRET", "OwnerNote": "Do not publish"},
        material_index=0,
    )
    doc = FakeDoc(
        [lay], [obj],
        unit_system="Feet",
        name="Internal_Project_A.3dm",
        materials=[mat],
        notes="Confidential studio review notes",
        named_views=["Boardroom Perspective"],
    )

    # Private mode keeps layer path, object name, material name, user text.
    priv_path = tmp_path / "private.json"
    priv_summary = exporter.export_rhino_doc(doc, out_path=str(priv_path), privacy="private", include_layers=True)
    assert priv_summary["privacy"] == "private"
    priv_data = json.loads(priv_path.read_text(encoding="utf-8"))
    workspace_model.validate_model(priv_data)
    el_priv = priv_data["elements"][0]
    assert el_priv["name"] == "Executive Suite Wall"
    assert el_priv["params"]["Layer Path"] == "Option 1::Building::Walls"
    assert el_priv["params"]["Material"] == "Proprietary Stone Finish"
    assert el_priv["params"]["CostCode"] == "CSI-09-SECRET"

    # Read-back public check MUST refuse the private export (contains user text / object name / material).
    with pytest.raises(exporter.PublicExportViolationError):
        exporter.verify_public_export(priv_path)

    # Public mode strips all private metadata and passes read-back verification.
    pub_path = tmp_path / "public.json"
    pub_summary = exporter.export_rhino_doc(
        doc,
        out_path=str(pub_path),
        privacy="public",
        include_layers=True,
        rooms=[{"name": "Gallery", "area_sq_ft": 1200}],
    )
    assert pub_summary["privacy"] == "public"
    pub_text = pub_path.read_text(encoding="utf-8")
    pub_data = json.loads(pub_text)
    workspace_model.validate_model(pub_data)
    assert pub_data["source"]["title"] == "Model"
    assert pub_data["source"]["view"] == "3D View"
    assert pub_data["annotations"] == []
    assert pub_data["layers"] == [{"name": "Walls"}]
    assert pub_data["rooms"] == [{"name": "Gallery", "area_sq_ft": 1200}]
    el_pub = pub_data["elements"][0]
    assert el_pub["category"] == "Walls"
    assert el_pub["name"] == ""
    assert el_pub["params"] == {}
    for secret in (
        "Executive Suite Wall",
        "CSI-09-SECRET",
        "Do not publish",
        "Proprietary Stone Finish",
        "Confidential studio review notes",
        "Boardroom Perspective",
        "Option 1::Building::Walls",
        "Internal_Project_A",
    ):
        assert secret not in pub_text

    # Simulated leak into a public export MUST fail read-back and delete the unsafe file.
    leaked_path = tmp_path / "leaked-public.json"
    with pytest.raises(exporter.PublicExportViolationError):
        exporter.export_rhino_doc(
            doc,
            out_path=str(leaked_path),
            privacy="public",
            rooms=[{"name": "Gallery", "notes": "leaked studio note"}],
        )
    assert not leaked_path.exists(), "refused public export file must be removed"

    # Direct fixture with raw private user text token leaked into title fails read-back.
    leaked_dict = dict(pub_data, source=dict(pub_data["source"], title="CSI-09-SECRET"))
    with pytest.raises(exporter.PublicExportViolationError):
        exporter.verify_public_export(leaked_dict, forbidden_tokens=["CSI-09-SECRET"])


def test_rhino_script_conventions_for_check_skills():
    text = (SCRIPTS / "export_rhino_json.py").read_text(encoding="utf-8")
    code_lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    assert sum(1 for line in code_lines if line.strip() == 'RESULT_PREFIX = "AM_RESULT "') == 1
    for line in code_lines:
        if "print(" in line:
            assert "print(RESULT_PREFIX +" in line, "Bare print without RESULT_PREFIX: " + line
        if "open(" in line:
            assert line.lstrip().startswith("with "), "open() without with: " + line
