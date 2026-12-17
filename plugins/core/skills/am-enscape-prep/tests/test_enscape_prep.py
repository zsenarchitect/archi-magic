"""Tests for am-enscape-prep pure JSON checks.

No Revit, no Rhino and no Enscape run here. Host inventories are
fixture JSON. Texture files are real temp files, so path checks
run against a real file system.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import enscape_prep as ep  # noqa: E402


def checks(findings):
    return [f["check"] for f in findings]


class MaterialAuditTest(unittest.TestCase):
    def test_keyword_word_is_a_warning(self):
        findings, extra = ep.audit_materials(
            [{"name": "Pool Water"}, {"name": "Oak Floor"}])
        self.assertEqual(checks(findings), ["keyword-material"])
        self.assertEqual(findings[0]["severity"], "WARN")
        self.assertEqual(extra["materials_checked"], 2)

    def test_each_keyword_is_checked(self):
        for keyword in ("Water", "Grass", "Emissive", "Glass",
                        "Chrome"):
            findings, _ = ep.audit_materials(
                [{"name": "Test %s Panel" % keyword}])
            self.assertEqual(checks(findings), ["keyword-material"],
                             keyword)

    def test_keyword_inside_a_word_is_a_possible_hit(self):
        findings, _ = ep.audit_materials([{"name": "Waterfall Stone"}])
        self.assertEqual(checks(findings),
                         ["possible-keyword-material"])

    def test_camel_case_keyword_is_a_word(self):
        findings, _ = ep.audit_materials([{"name": "PoolWater"}])
        self.assertEqual(checks(findings), ["keyword-material"])

    def test_plain_names_pass(self):
        findings, _ = ep.audit_materials(
            [{"name": "Concrete"}, {"name": "Brick Red"}])
        self.assertEqual(findings, [])
        self.assertEqual(ep.status_of(findings), "pass")

    def test_missing_texture_is_a_fail(self):
        findings, _ = ep.audit_materials(
            [{"name": "Oak", "textures": ["no-such-folder/oak.jpg"]}])
        self.assertEqual(checks(findings), ["missing-texture"])
        self.assertEqual(ep.status_of(findings), "fail")

    def test_empty_texture_path_is_a_fail(self):
        findings, _ = ep.audit_materials(
            [{"name": "Oak", "slots": [{"slot": "generic_diffuse",
                                        "path": ""}]}])
        self.assertEqual(checks(findings), ["empty-texture-path"])

    def test_texture_root_resolves_a_relative_path(self):
        with tempfile.TemporaryDirectory() as folder:
            texture = Path(folder) / "oak.jpg"
            texture.write_bytes(b"not a real image")
            findings, extra = ep.audit_materials(
                [{"name": "Oak", "textures": ["oak.jpg"]}],
                texture_roots=[folder])
        self.assertEqual(findings, [])
        self.assertEqual(extra["textures_checked"], 1)

    def test_temp_texture_path_warns(self):
        with tempfile.TemporaryDirectory() as folder:
            temp_dir = Path(folder) / "Temp"
            temp_dir.mkdir()
            texture = temp_dir / "oak.jpg"
            texture.write_bytes(b"x")
            findings, _ = ep.audit_materials(
                [{"name": "Oak", "textures": [str(texture)]}])
        self.assertEqual(checks(findings), ["temp-texture-path"])

    def test_duplicate_material_name_warns(self):
        findings, _ = ep.audit_materials(
            [{"name": "Oak"}, {"name": "oak"}])
        self.assertEqual(checks(findings),
                         ["duplicate-material-name"])

    def test_material_without_a_name_is_bad_input(self):
        with self.assertRaises(ep.PrepError):
            ep.audit_materials([{"textures": []}])


class ViewAuditTest(unittest.TestCase):
    def test_empty_view_list_fails(self):
        findings, _ = ep.audit_views([])
        self.assertEqual(checks(findings), ["no-render-views"])
        self.assertEqual(ep.status_of(findings), "fail")

    def test_duplicate_view_name_fails(self):
        findings, _ = ep.audit_views([
            {"name": "ENS Lobby", "host": "revit", "preset": "Day"},
            {"name": "ens lobby", "host": "revit", "preset": "Day"},
        ])
        self.assertIn("duplicate-view-name", checks(findings))
        self.assertEqual(ep.status_of(findings), "fail")

    def test_mixed_preset_links_warn(self):
        findings, extra = ep.audit_views([
            {"name": "ENS A", "host": "revit", "preset": "Day"},
            {"name": "ENS B", "host": "rhino", "preset": None},
        ])
        self.assertEqual(checks(findings), ["mixed-preset-links"])
        self.assertEqual(extra["views_with_preset_link"], 1)

    def test_no_preset_links_is_info_not_fail(self):
        findings, _ = ep.audit_views(
            [{"name": "ENS A", "host": "revit", "preset": None}])
        self.assertEqual(checks(findings), ["no-preset-links"])
        self.assertEqual(ep.status_of(findings), "pass")

    def test_prefix_and_focal_length_checks(self):
        findings, _ = ep.audit_views(
            [{"name": "Lobby", "host": "revit", "preset": "Day",
              "focal_length_mm": 0}], prefix="ENS ")
        self.assertEqual(sorted(checks(findings)),
                         ["bad-focal-length", "view-name-prefix"])


class AssetAuditTest(unittest.TestCase):
    GUID = "00000000-0000-0000-0000-000000000001"

    def test_revit_asset_with_id_and_placeholders_passes(self):
        findings, extra = ep.audit_assets([
            {"name": "Tree A", "host": "revit",
             "asset_id": self.GUID, "placeholder_count": 12}])
        self.assertEqual(findings, [])
        self.assertEqual(extra["placeholder_instances"], 12)

    def test_revit_asset_without_id_fails(self):
        findings, _ = ep.audit_assets([
            {"name": "Tree A", "host": "revit",
             "placeholder_count": 3}])
        self.assertEqual(checks(findings), ["missing-asset-id"])
        self.assertEqual(ep.status_of(findings), "fail")

    def test_rhino_asset_without_id_warns_not_fails(self):
        findings, _ = ep.audit_assets([
            {"name": "Tree A", "host": "rhino",
             "placeholder_count": 3}])
        self.assertEqual(checks(findings), ["asset-id-not-exposed"])
        self.assertEqual(ep.status_of(findings), "warn")

    def test_zero_placeholders_warn(self):
        findings, _ = ep.audit_assets([
            {"name": "Tree A", "host": "revit",
             "asset_id": self.GUID, "placeholder_count": 0}])
        self.assertEqual(checks(findings),
                         ["no-placeholder-instance"])

    def test_non_guid_id_warns(self):
        findings, _ = ep.audit_assets([
            {"name": "Tree A", "host": "revit",
             "asset_id": "tree-a", "placeholder_count": 1}])
        self.assertEqual(checks(findings), ["asset-id-not-guid"])

    def test_shared_id_across_names_warns(self):
        findings, _ = ep.audit_assets([
            {"name": "Tree A", "host": "revit",
             "asset_id": self.GUID, "placeholder_count": 1},
            {"name": "Tree B", "host": "revit",
             "asset_id": self.GUID, "placeholder_count": 1},
        ])
        self.assertEqual(checks(findings), ["shared-asset-id"])


class PresetTest(unittest.TestCase):
    SAMPLE = {"sun": {"angle": 30.0, "on": True},
              "exposure": {"value": 1.0}, "name": "Day"}

    def test_valid_preset_passes_structure(self):
        findings, extra = ep.validate_preset(self.SAMPLE)
        self.assertEqual(findings, [])
        self.assertEqual(extra["leaf_count"], 4)
        self.assertEqual(extra["top_keys"],
                         ["exposure", "name", "sun"])

    def test_non_object_preset_fails(self):
        findings, _ = ep.validate_preset([1, 2])
        self.assertEqual(checks(findings), ["preset-not-object"])

    def test_empty_preset_fails(self):
        findings, _ = ep.validate_preset({})
        self.assertEqual(checks(findings), ["preset-empty"])

    def test_duplicate_key_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "preset.json"
            path.write_text('{"a": 1, "a": 2}', encoding="utf-8")
            data, duplicates = ep.load_json(str(path))
        findings, _ = ep.validate_preset(data, duplicates)
        self.assertEqual(checks(findings), ["preset-duplicate-key"])

    def test_absolute_path_value_warns(self):
        findings, _ = ep.validate_preset(
            {"sky": {"file": "C:\\textures\\sky.hdr"}})
        self.assertEqual(checks(findings), ["preset-absolute-path"])

    def test_compare_lists_added_removed_changed(self):
        other = {"sun": {"angle": 45.0, "on": True},
                 "name": "Day", "fog": {"on": False}}
        differences = ep.compare_presets(self.SAMPLE, other)
        by_path = {d["path"]: d["kind"] for d in differences}
        self.assertEqual(by_path, {
            "sun.angle": "changed",
            "exposure.value": "removed",
            "fog.on": "added",
        })

    def test_compare_same_preset_has_no_difference(self):
        self.assertEqual(
            ep.compare_presets(self.SAMPLE, dict(self.SAMPLE)), [])

    def test_make_changes_leaf_values_and_keeps_types(self):
        new, applied = ep.apply_sets(self.SAMPLE, [
            "exposure.value=1.2", "sun.on=false", "name=Night"])
        self.assertEqual(new["exposure"]["value"], 1.2)
        self.assertIs(new["sun"]["on"], False)
        self.assertEqual(new["name"], "Night")
        self.assertEqual(len(applied), 3)
        self.assertEqual(self.SAMPLE["name"], "Day")

    def test_make_refuses_a_key_the_sample_lacks(self):
        with self.assertRaises(ep.PrepError):
            ep.apply_sets(self.SAMPLE, ["invented.key=1"])

    def test_make_refuses_a_group_value(self):
        with self.assertRaises(ep.PrepError):
            ep.apply_sets(self.SAMPLE, ["sun=1"])

    def test_make_refuses_a_bad_number(self):
        with self.assertRaises(ep.PrepError):
            ep.apply_sets(self.SAMPLE, ["exposure.value=bright"])


class CliTest(unittest.TestCase):
    def write_json(self, folder, name, data):
        path = Path(folder) / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_checklist_pass_and_fail_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            texture = Path(folder) / "oak.jpg"
            texture.write_bytes(b"x")
            views = self.write_json(folder, "views.json", {"views": [
                {"name": "ENS Lobby", "host": "revit",
                 "preset": "Day"}]})
            materials = self.write_json(
                folder, "materials.json", {"materials": [
                    {"name": "Oak", "textures": ["oak.jpg"]}]})
            preset = self.write_json(
                folder, "preset.json", {"name": "Day"})
            assets = self.write_json(folder, "assets.json",
                                     {"assets": [
                                         {"name": "Tree A",
                                          "host": "revit",
                                          "asset_id":
                                          "00000000-0000-0000-0000-"
                                          "000000000001",
                                          "placeholder_count": 2}]})
            code = ep.main(["checklist", "--views", views,
                            "--materials", materials,
                            "--preset", preset, "--assets", assets,
                            "--texture-root", folder])
            self.assertEqual(code, 0)
            bad = self.write_json(
                folder, "bad-materials.json", {"materials": [
                    {"name": "Oak",
                     "textures": ["gone/oak.jpg"]}]})
            code = ep.main(["checklist", "--views", views,
                            "--materials", bad, "--preset", preset,
                            "--assets", assets,
                            "--texture-root", folder])
            self.assertEqual(code, 1)

    def test_checklist_without_assets_says_not_checked(self):
        findings = []
        rows = ep.checklist_rows(
            findings, assets_given=False,
            views_extra={"views_checked": 1,
                         "views_with_preset_link": 1})
        asset_row = [r for r in rows
                     if r["item"] == "asset placeholders present"][0]
        self.assertEqual(asset_row["status"], "warn")
        self.assertIn("not checked", asset_row["detail"])
        last = rows[-1]
        self.assertIn("Batch Render by hand", last["item"])

    def test_preset_make_writes_new_file_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            sample = self.write_json(
                folder, "sample.json",
                {"exposure": {"value": 1.0}})
            out = str(Path(folder) / "new.json")
            code = ep.main(["preset-make", "--from", sample,
                            "--set", "exposure.value=2.0",
                            "--out", out])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle),
                                 {"exposure": {"value": 2.0}})
            code = ep.main(["preset-make", "--from", sample,
                            "--set", "exposure.value=3.0",
                            "--out", out])
            self.assertEqual(code, 3)

    def test_preset_distribute_copies_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            preset = self.write_json(folder, "preset.json",
                                     {"name": "Day"})
            target = Path(folder) / "team"
            target.mkdir()
            code = ep.main(["preset-distribute", "--preset", preset,
                            "--to", str(target)])
            self.assertEqual(code, 0)
            self.assertTrue((target / "preset.json").exists())
            code = ep.main(["preset-distribute", "--preset", preset,
                            "--to", str(target)])
            self.assertEqual(code, 3)

    def test_bad_json_is_exit_2(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            code = ep.main(["preset-validate",
                            "--preset", str(path)])
            self.assertEqual(code, 2)

    def test_preset_compare_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            first = self.write_json(folder, "a.json", {"x": 1})
            second = self.write_json(folder, "b.json", {"x": 2})
            self.assertEqual(
                ep.main(["preset-compare", "--a", first,
                         "--b", first]), 0)
            self.assertEqual(
                ep.main(["preset-compare", "--a", first,
                         "--b", second]), 1)


if __name__ == "__main__":
    unittest.main()
