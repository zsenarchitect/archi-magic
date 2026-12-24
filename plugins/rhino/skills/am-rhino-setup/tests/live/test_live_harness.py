"""Offline tests for the opt-in live Rhino harness (issue #381). No Rhino needed; run on Linux too.

The live run needs Windows and Rhino 8 or 9. These tests cover everything that does
not: the skip paths, the AM_RESULT parser, the runner with a fake skill script, and
the expected-value checks with fake skill results.
"""
import importlib.util
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("run_live", os.path.join(HERE, "run_live.py"))
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)


def run_cli(*args, **env):
    e = {k: v for k, v in os.environ.items() if k not in ("AM_RHINO_LIVE", "RHINO_EXE")}
    e.update(env)
    return subprocess.run([sys.executable, os.path.join(HERE, "run_live.py")] + list(args),
                          capture_output=True, text=True, env=e)


def test_not_opted_in_skips_with_exit_0():
    r = run_cli()
    assert r.returncode == 0
    assert r.stdout.startswith("skipped:") and "opt-in" in r.stdout


def test_opted_in_but_no_rhino_skips_with_exit_0():
    with tempfile.TemporaryDirectory() as empty:
        r = run_cli("--run", ProgramFiles=empty, ProgramW6432=empty, RHINO_EXE=os.path.join(empty, "none.exe"))
    assert r.returncode == 0
    assert "skipped: Rhino not found" in r.stdout


def test_env_var_opts_in():
    assert live.opted_in([], {"AM_RHINO_LIVE": "1"})
    assert live.opted_in(["--run"], {})
    assert not live.opted_in([], {"AM_RHINO_LIVE": "0"})


def test_find_rhino_prefers_9_then_8():
    with tempfile.TemporaryDirectory() as root:
        for v in ("Rhino 8", "Rhino 9"):
            d = os.path.join(root, v, "System")
            os.makedirs(d)
            open(os.path.join(d, "Rhino.exe"), "w").close()
        assert "Rhino 9" in live.find_rhino_exe({"ProgramFiles": root})
        os.remove(os.path.join(root, "Rhino 9", "System", "Rhino.exe"))
        assert "Rhino 8" in live.find_rhino_exe({"ProgramFiles": root})
        os.remove(os.path.join(root, "Rhino 8", "System", "Rhino.exe"))
        assert live.find_rhino_exe({"ProgramFiles": root}) is None


def test_make_script_sets_out_base_for_probe_and_template():
    with tempfile.TemporaryDirectory() as d:
        for src in (live.PROBE, live.TEMPLATE):
            dest = live.make_script(src, os.path.join(d, "x"), os.path.join(d, "x.py"))
            with open(dest, encoding="utf-8") as f:
                assert 'OUT_BASE = r"%s"' % os.path.join(d, "x") in f.read()


def test_command_runs_both_scripts_and_exits():
    cmd = live.build_command(r"C:\R\Rhino.exe", [r"C:\w\a.py", r"C:\w\b.py"])
    assert "/notemplate" in cmd and cmd.endswith('_-Exit"')
    assert cmd.count("-_RunPythonScript") == 2


def test_evaluate_rows():
    ok = {"checks": [{"name": "a", "ok": True, "detail": "x"}]}
    rows = live.evaluate(ok, {"document": "(unsaved)", "objects": 0})
    assert [r[1] for r in rows] == ["PASS", "PASS"]
    rows = live.evaluate({"checks": [{"name": "a", "ok": False, "detail": "x"}]}, {"document": "d", "objects": 5})
    assert [r[1] for r in rows] == ["FAIL", "FAIL"]
    assert [r[1] for r in live.evaluate(None, None)] == ["FAIL", "FAIL"]


def test_probe_checks_with_fake_rhino():
    pspec = importlib.util.spec_from_file_location("probe_checks", live.PROBE)
    probe = importlib.util.module_from_spec(pspec)
    pspec.loader.exec_module(probe)

    class Fake(object):
        pass

    rhino = Fake()
    rhino.RhinoApp = Fake()
    rhino.RhinoApp.Version = "8.12.0.0"
    doc = Fake()
    doc.Path = None
    doc.Objects = Fake()
    doc.Objects.Count = 0
    doc.Layers = Fake()
    doc.Layers.Count = 1
    doc.ModelUnitSystem = "Millimeters"
    assert all(c["ok"] for c in probe.run_checks(rhino, doc))
    doc.Path = "C:/x/user.3dm"
    doc.Objects.Count = 2
    bad = {c["name"] for c in probe.run_checks(rhino, doc) if not c["ok"]}
    assert bad == {"document_is_new_and_unsaved", "document_is_empty"}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_skill_scripts_exist_and_print_am_result():
    for skill_name, rel_path in live.SKILL_SCRIPTS:
        path = os.path.join(live.REPO_ROOT, rel_path)
        assert os.path.isfile(path), "%s script missing: %s" % (skill_name, rel_path)
        with open(path, encoding="utf-8") as f:
            assert 'RESULT_PREFIX = "AM_RESULT "' in f.read(), skill_name


def test_parse_am_result():
    runner = load_module("skill_runner", live.RUNNER)
    result, error = runner.parse_am_result(
        'Creating meshes...\nAM_RESULT {"status": "ok", "n": 1}\n')
    assert error is None and result == {"status": "ok", "n": 1}
    for bad in ("", "no result here\n", "AM_RESULT not json\n", "AM_RESULT [1, 2]\n",
                'AM_RESULT {"a": 1}\nAM_RESULT {"a": 2}\n'):
        result, error = runner.parse_am_result(bad)
        assert result is None and error, bad


def test_runner_runs_a_fake_skill_script():
    runner = load_module("skill_runner", live.RUNNER)
    source = ('print("Rhino noise")\n'
              'print("AM_RESULT " + __import__("json").dumps('
              '{"status": "ok", "doc": __rhino_doc__, "inputs": INPUTS}))\n')
    result, error, out = runner.run_skill_source(source, "fake-doc", {"k": 1})
    assert error is None and result == {"status": "ok", "doc": "fake-doc", "inputs": {"k": 1}}
    assert "Rhino noise" in out
    result, error, out = runner.run_skill_source("raise RuntimeError('boom')\n", None, {})
    assert result is None and "boom" in error
    result, error, out = runner.run_skill_source("print('nothing')\n", None, {})
    assert result is None and "no AM_RESULT" in error


def test_run_skill_source_keeps_the_result_when_a_command_takes_stdout():
    runner = load_module("skill_runner", live.RUNNER)
    line = "print('AM_RESULT {\"status\": \"ok\"}')\n"
    for before in ("import io, sys\nsys.stdout = io.StringIO()\n",
                   "import sys\nsys.stdout.write('Importing...')\n"):
        result, error, _ = runner.run_skill_source(before + line, None, {})
        assert error is None and result == {"status": "ok"}


def test_make_runner_points_at_one_skill():
    with tempfile.TemporaryDirectory() as d:
        dest = live.make_runner("am-rhino-area-report", os.path.join(d, "skill.py"),
                                os.path.join(d, "out"), os.path.join(d, "runner.py"))
        with open(dest, encoding="utf-8") as f:
            text = f.read()
        assert 'SKILL_NAME = "am-rhino-area-report"' in text
        assert 'SKILL_PATH = r"%s"' % os.path.join(d, "skill.py") in text
        assert 'OUT_BASE = r"%s"' % os.path.join(d, "out") in text


def good_fixture():
    return {"ok": True, "units": "Meters", "objects": 3,
            "layers": ["AMLive", "AMLive::Areas", "AMLive::Dup-A", "AMLive::Dup_A",
                       "AMLive::Empty", "Default"],
            "current_layer": "AMLive::Areas"}


def good_payloads():
    return {
        "am-rhino-model-health": {"ok": True, "result": {
            "status": "ok", "object_count": 3,
            "by_layer": {"AMLive::Areas": 2, "Default": 1},
            "findings": [
                {"code": "EMPTY_LAYERS", "paths": ["AMLive::Dup-A", "AMLive::Dup_A",
                                                   "AMLive::Empty"]},
                {"code": "DEFAULT_LAYER_OBJECTS", "count": 1}]}},
        "am-rhino-area-report": {"ok": True, "result": {
            "status": "ok", "units": "Meters",
            "rows": [{"layer": "AMLive::Areas", "group": "", "count": 2,
                      "area_doc_units": 62.0, "area_m2": 62.0, "area_ft2": 667.36}],
            "totals": {"count": 2, "area_doc_units": 62.0, "area_m2": 62.0,
                       "area_ft2": 667.36}}},
        "am-rhino-layer-cleanup": {"ok": True, "result": {
            "status": "ok", "layer_count": 6,
            "empty_layers": [{"id": "1", "path": "AMLive::Empty", "depth": 1},
                             {"id": "2", "path": "AMLive::Dup-A", "depth": 1},
                             {"id": "3", "path": "AMLive::Dup_A", "depth": 1}],
            "duplicate_names": [["AMLive::Dup-A", "AMLive::Dup_A"]],
            "default_objects": {"count": 1, "ids": ["x"], "truncated": False},
            "current_layer": "AMLive::Areas"}},
    }


def test_evaluate_skills_all_pass_on_expected_results():
    rows = live.evaluate_skills(good_fixture(), good_payloads())
    assert [r[1] for r in rows] == ["PASS"] * len(rows), rows
    assert len(rows) == 12  # fixture, then status + checks for each of the three skills


def test_evaluate_skills_fails_loudly():
    # Nothing ran at all.
    rows = live.evaluate_skills(None, {})
    assert [r[1] for r in rows] == ["FAIL"] * 4, rows
    # Wrong numbers and a script error status.
    payloads = good_payloads()
    payloads["am-rhino-area-report"]["result"]["totals"]["area_doc_units"] = 50.0
    payloads["am-rhino-model-health"]["result"]["status"] = "error"
    payloads["am-rhino-layer-cleanup"] = {"ok": False, "error": "Traceback: boom"}
    rows = {r[0]: r[1] for r in live.evaluate_skills(good_fixture(), payloads)}
    assert rows["fixture_built"] == "PASS"
    assert rows["area_total"] == "FAIL"
    assert rows["skill_am-rhino-model-health_status_ok"] == "FAIL"
    assert rows["skill_am-rhino-layer-cleanup_ran"] == "FAIL"
    # A fixture that built the wrong thing.
    bad = good_fixture()
    bad["objects"] = 2
    rows = {r[0]: r[1] for r in live.evaluate_skills(bad, good_payloads())}
    assert rows["fixture_built"] == "FAIL"


def test_fixture_source_builds_the_expected_layers():
    with open(live.FIXTURE, encoding="utf-8") as f:
        text = f.read()
    for name in ('"AMLive"', '"Areas"', '"Empty"', '"Dup-A"', '"Dup_A"'):
        assert name in text, name
    assert "EXPECTED" in text  # the keep-in-step note for run_live.py


def load_script(path):
    """Load a harness script with plain Python (no Rhino, so it runs nothing)."""
    s = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
    module = importlib.util.module_from_spec(s)
    s.loader.exec_module(module)
    return module


class FakeLayer:
    def __init__(self, index, path):
        self.Index, self.FullPath, self.IsDeleted = index, path, False


class FakeLayers(list):
    current = 3
    refuse = ()

    def FindByFullPath(self, path, missing):
        return next((l.Index for l in self if l.FullPath == path and not l.IsDeleted), missing)

    def SetCurrentLayerIndex(self, index, quiet):
        self.current = index
        return True

    def Delete(self, index, quiet):
        if index == self.current or index in self.refuse:
            return False
        self[index].IsDeleted = True
        return True


class FakeDoc:
    def __init__(self, path=None, count=0):
        names = ["Default"] + ["Layer 0%d" % n for n in range(1, 6)]
        self.Layers = FakeLayers(FakeLayer(i, n) for i, n in enumerate(names))
        self.Objects = type("Objects", (), {"Count": count})()
        self.Path, self.Modified = path, True


def raises(call, *args):
    try:
        call(*args)
    except RuntimeError as exc:
        return str(exc)
    return ""


def test_fixture_removes_the_start_layers_and_keeps_default():
    fixture = load_script(live.FIXTURE)
    doc = FakeDoc()
    assert fixture.remove_start_layers(doc) == 0
    assert [l.FullPath for l in doc.Layers if not l.IsDeleted] == ["Default"]
    # Not the empty harness document: change nothing.
    for other in (FakeDoc(path="a.3dm"), FakeDoc(count=1)):
        assert "not the empty harness document" in raises(fixture.remove_start_layers, other)
        assert not any(l.IsDeleted for l in other.Layers)
    stuck = FakeDoc()
    stuck.Layers.refuse = (2,)
    assert "Layer 02" in raises(fixture.remove_start_layers, stuck)


def test_finish_marks_only_a_document_with_no_file():
    finish = load_script(live.FINISH)
    doc = FakeDoc()
    finish.mark_unchanged(doc)
    assert doc.Modified is False
    saved = FakeDoc(path="a.3dm")
    assert raises(finish.mark_unchanged, saved)
    assert saved.Modified is True


class FakeProc:
    """A process that exits at a given time of the fake clock (None = never)."""

    def __init__(self, exit_at=None):
        self.now, self.exit_at = 0, exit_at

    def poll(self):
        return 0 if self.exit_at is not None and self.now >= self.exit_at else None

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def wait(proc, done_path):
    return live.wait_for_rhino(proc, done_path, 180, 20, proc.clock, proc.sleep)


def test_wait_ends_soon_after_the_last_script():
    with tempfile.TemporaryDirectory() as d:
        done = os.path.join(d, "finish.json")
        never = FakeProc()
        assert wait(never, done) == (False, False) and never.now == 180
        open(done, "w").close()
        stays = FakeProc()
        assert wait(stays, done) == (False, True) and stays.now == 20
        closes = FakeProc(exit_at=5)
        assert wait(closes, done) == (True, True) and closes.now == 5


def test_exit_row_warns_only_when_all_scripts_are_done():
    assert live.exit_row(True, True)[1] == "PASS"
    assert live.exit_row(False, True)[1] == "WARN"
    assert live.exit_row(False, False)[1] == "FAIL"
    assert live.exit_row(True, False)[1] == "FAIL"


# -- am-revit2rhino and am-rhino2revit cases (transfer_cases.py) --

cases = live.transfer_cases


def test_transfer_scripts_exist_and_every_case_has_a_check():
    assert cases.missing_files(live.REPO_ROOT) == []
    names = [c[0] for c in cases.cases("w")]
    assert sorted(names) == sorted(cases.CHECKS) and len(names) == len(set(names))
    for rel_path in cases.SCRIPTS:
        assert any(c[1] == rel_path for c in cases.cases("w")), rel_path


def test_prepare_writes_inputs_and_one_script_for_each_case():
    with tempfile.TemporaryDirectory() as work:
        scripts = cases.prepare(live.REPO_ROOT, work, live.make_runner, live.set_lines)
        assert len(scripts) == len(cases.cases(work))
        for path in scripts:
            with open(path, encoding="utf-8") as f:
                compile(f.read(), path, "exec")
        runner = load_script(os.path.join(work, "mesh_build.py"))
        assert runner.INPUTS["batch_path"] == os.path.join(work, "data-batch.json")
        assert os.path.isfile(runner.INPUTS["batch_path"])
        assert load_script(os.path.join(work, "doc_check.py")).STEP == "doc_check"
        assert os.path.isfile(os.path.join(work, "data-locked.3dm.rhl"))


def test_missing_revit_plugin_gives_one_skip_line():
    with tempfile.TemporaryDirectory() as root:
        assert cases.prepare(root, root, live.make_runner, live.set_lines) == []
        rows = cases.evaluate(root, root)
    assert len(rows) == 1 and rows[0][1] == "SKIP"
    assert rows[0][2].startswith("skipped:") and "\n" not in rows[0][2]


def test_batch_matches_the_planner_of_the_skill():
    planner = load_script(os.path.join(live.REPO_ROOT, os.path.dirname(cases.BUILD),
                                       "revit_mesh_batches.py"))
    batch = cases.make_batch("Meters")
    for item, source in zip(batch["items"], cases.MESH_ITEMS):
        real = planner.convert_element(
            {"id": source["id"], "name": source["name"], "category": source["category"],
             "mesh": {"vertices": source["vertices"], "indices": source["faces"]}},
            1.0, "From Revit")
        assert item == real


def test_id_map_suits_the_tag_script():
    helper = load_script(cases.HELPER)
    mapping = helper.make_id_map([{"rhino_id": "b"}, {"rhino_id": "a"}])
    assert mapping == {"a": 700001, "b": 700002, helper.MISSING_ID: 700003}
    tagger = load_script(os.path.join(live.REPO_ROOT, cases.TAG))
    assert len(tagger.pairs(mapping)) == 3


def good_transfer_results(work):
    """Write the result files that a correct run gives."""
    import json

    def put(name, value):
        with open(os.path.join(work, name), "w", encoding="utf-8") as f:
            json.dump(value, f)

    meshes = [dict(rhino_id=str(i["id"]), layer=i["layer"], source_revit_id=str(i["id"]),
                   vertices=i["vertices"], faces=i["faces"]) for i in cases.MESH_ITEMS]
    put("data-read-meshes.json", {"objects": meshes})
    put("data-read-surface.json", {"objects": [{"vertices": [0, 0, 0, 4, 0, 0, 4, 3, 0, 0, 3, 0],
                                                "faces": [0, 1, 2, 0, 2, 3]}]})
    dwg = {"status": "ok", "added": 2, "unit": "Meters", "diagonal": 13.0,
           "bbox": {"min": [30, 0, 0], "max": [33, 4, 12]}}
    built = {"status": "ok", "unit": "Meters", "added": 2, "skipped": 0, "failed": 0}
    results = {
        "mesh_build": built,
        "mesh_build_again": dict(built, added=0, skipped=2),
        "mesh_build_wrong_unit": {"status": "units_differ", "batch_unit": "Millimeters"},
        "mesh_build_to_file": dict(built, written="t.3dm"),
        "mesh_build_locked_file": {"status": "locked"},
        "read_nothing_selected": {"status": "nothing_selected"},
        "read_meshes": {"status": "ok", "objects": 2, "triangles": 3, "unit": "Meters"},
        "read_surface": {"status": "ok", "objects": 1, "skipped": {"Curve": 1}},
        "id_map": {"mapped": 3},
        "tag_ids": {"status": "ok", "tagged": 2, "missing": ["x"]},
        "doc_check": {"tagged": 2, "wrong_tags": [], "objects": 5, "target_objects": 2,
                      "target_unit": "Meters"},
        "dwg_fixture": {"dwg": "s.dwg"},
        "dwg_import_wrong_unit": {"status": "units_differ", "dwg_unit": "Millimeters"},
        "dwg_import": dwg,
        "dwg_import_to_file": dict(dwg, readback_objects=2, written="d.3dm"),
        "dwg_import_locked_file": {"status": "locked"},
    }
    for name, result in results.items():
        put(name + ".json", {"ok": True, "result": result})
    return put, results


def test_transfer_checks_pass_on_expected_results_and_fail_on_wrong_ones():
    with tempfile.TemporaryDirectory() as work:
        assert [r[1] for r in cases.evaluate(live.REPO_ROOT, work)] == ["FAIL"] * len(cases.CHECKS)
        put, results = good_transfer_results(work)
        rows = cases.evaluate(live.REPO_ROOT, work)
        assert [r[1] for r in rows] == ["PASS"] * len(cases.CHECKS), rows
        put("dwg_import.json", {"ok": True, "result": dict(results["dwg_import"], diagonal=13000.0)})
        put("mesh_build_again.json", {"ok": True, "result": results["mesh_build"]})
        put("tag_ids.json", {"ok": False, "error": "Traceback: boom"})
        put("data-read-surface.json", {"objects": []})
        failed = {r[0] for r in cases.evaluate(live.REPO_ROOT, work) if r[1] == "FAIL"}
        assert failed == {"dwg_import", "mesh_build_again", "tag_ids", "read_surface"}
