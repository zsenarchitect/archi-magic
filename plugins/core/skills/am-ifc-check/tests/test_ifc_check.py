"""Tests for plugins/core/skills/am-ifc-check/scripts/ifc_check.py.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
No Revit, no IFC-Lite CLI, and no network are needed.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import ifc_check

FIXTURE = Path(__file__).parent / "fixtures" / "sample.ifc"

CLEAN_IFC = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');
FILE_NAME('clean.ifc','2026-12-08T00:00:00',('Example Author'),('Firm A'),'Example App','Example App','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPERSON($,'Example','Author',$,$,$,$,$);
#2=IFCORGANIZATION($,'Firm A',$,$,$);
#3=IFCPERSONANDORGANIZATION(#1,#2,$);
#4=IFCAPPLICATION(#2,'1.0','Example App','EXA');
#5=IFCOWNERHISTORY(#3,#4,$,.ADDED.,$,$,$,0);
#11=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.0E-5,#12,$);
#12=IFCAXIS2PLACEMENT3D(#13,$,$);
#13=IFCCARTESIANPOINT((0.,0.,0.));
#16=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#20=IFCUNITASSIGNMENT((#16));
#10=IFCPROJECT('P000000000000000000001',#5,'Project A',$,$,$,$,$,$,#11);
#21=IFCSITE('S000000000000000000001',#5,'Site A',$,$,$,$,$,.ELEMENT.,$,$,$,$,$);
#22=IFCBUILDING('B000000000000000000001',#5,'Building A',$,$,$,$,$,.ELEMENT.,$,$,$);
#23=IFCBUILDINGSTOREY('L000000000000000000001',#5,'Level 1',$,$,$,$,$,.ELEMENT.,0.);
#30=IFCRELAGGREGATES('R000000000000000000001',#5,$,$,#10,(#21));
#31=IFCRELAGGREGATES('R000000000000000000002',#5,$,$,#21,(#22));
#32=IFCRELAGGREGATES('R000000000000000000003',#5,$,$,#22,(#23));
#40=IFCWALLSTANDARDCASE('W000000000000000000001',#5,'Wall Type A',$,$,$,$,$);
#60=IFCRELCONTAINEDINSPATIALSTRUCTURE('C000000000000000000001',#5,$,$,(#40),#23);
ENDSEC;
END-ISO-10303-21;
"""


def findings_by_code(report, code):
    """Return the sorted ids of all findings with one code."""
    ids = []
    for finding in report["findings"]:
        if finding["code"] == code:
            ids.extend(finding["ids"])
    return sorted(ids)


class FixtureTest(unittest.TestCase):
    """The sample file: a small IFC4 model with known problems."""

    def setUp(self):
        self.report = ifc_check.check_file(str(FIXTURE))

    def test_schema_is_ifc4(self):
        self.assertEqual(self.report["schema"], "IFC4")

    def test_project_name(self):
        self.assertEqual(self.report["project"]["name"], "Project A")

    def test_storeys(self):
        names = [s["name"] for s in self.report["storeys"]]
        self.assertEqual(names, ["Level 1", "Level 2"])

    def test_counts(self):
        counts = self.report["counts"]
        self.assertEqual(counts["IfcWallStandardCase"], 3)
        self.assertEqual(counts["IfcDoor"], 1)
        self.assertEqual(counts["IfcWindow"], 1)
        self.assertEqual(counts["IfcSpace"], 1)
        self.assertEqual(counts["IfcSlab"], 1)
        self.assertEqual(counts["IfcBuildingStorey"], 2)

    def test_duplicate_global_id(self):
        self.assertEqual(
            findings_by_code(self.report, "duplicate_global_id"), [40, 42]
        )

    def test_unnamed_wall(self):
        self.assertEqual(findings_by_code(self.report, "missing_name"), [41])

    def test_elements_with_no_storey(self):
        self.assertEqual(
            findings_by_code(self.report, "not_in_storey"), [41, 42, 52]
        )

    def test_error_and_warning_counts(self):
        self.assertEqual(self.report["errors"], 1)
        self.assertEqual(self.report["warnings"], 4)


class CleanModelTest(unittest.TestCase):
    """A model with no problems reports zero errors and zero warnings."""

    def test_clean_model(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clean.ifc"
            path.write_text(CLEAN_IFC, encoding="utf-8")
            report = ifc_check.check_file(str(path))
        self.assertEqual(report["errors"], 0)
        self.assertEqual(report["warnings"], 0)
        self.assertEqual(report["counts"]["IfcWallStandardCase"], 1)


class BadInputTest(unittest.TestCase):
    """Files that are not IFC fail with a clear error."""

    def test_plain_text_is_not_ifc(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.txt"
            path.write_text("This is not an IFC file.\n", encoding="utf-8")
            with self.assertRaises(ifc_check.IfcError):
                ifc_check.check_file(str(path))

    def test_missing_file(self):
        with self.assertRaises(ifc_check.IfcError):
            ifc_check.check_file(str(Path(tempfile.gettempdir()) / "no-such-file.ifc"))

    def test_missing_project(self):
        text = CLEAN_IFC.replace(
            "#10=IFCPROJECT('P000000000000000000001',#5,'Project A',$,$,$,$,$,$,#11);\n",
            "",
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "no-project.ifc"
            path.write_text(text, encoding="utf-8")
            report = ifc_check.check_file(str(path))
        codes = [f["code"] for f in report["findings"]]
        self.assertIn("no_project", codes)
        self.assertEqual(report["errors"], 1)

    def test_short_global_id(self):
        text = CLEAN_IFC.replace(
            "'W000000000000000000001'", "'W001'"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "short-id.ifc"
            path.write_text(text, encoding="utf-8")
            report = ifc_check.check_file(str(path))
        self.assertEqual(findings_by_code(report, "bad_global_id"), [40])


class CommandLineTest(unittest.TestCase):
    """The script as a command: exit codes and JSON output."""

    def test_fixture_exits_1_with_json(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).parents[1] / "scripts" / "ifc_check.py"),
                str(FIXTURE),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "IFC4")
        self.assertEqual(report["errors"], 1)

    def test_clean_file_exits_0(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clean.ifc"
            path.write_text(CLEAN_IFC, encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).parents[1] / "scripts" / "ifc_check.py"),
                    str(path),
                ],
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Problems: none.", proc.stdout)

    def test_plain_words_names_the_problems(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).parents[1] / "scripts" / "ifc_check.py"),
                str(FIXTURE),
            ],
            capture_output=True,
            text=True,
        )
        self.assertIn("Schema: IFC4", proc.stdout)
        self.assertIn("Walls: 3", proc.stdout)
        self.assertIn("ERROR", proc.stdout)
        self.assertIn("WARNING", proc.stdout)


if __name__ == "__main__":
    unittest.main()
