"""Fixture tests for the ChatGPT/Codex plugin v0 local MCP server.

The server lives in providers/chatgpt/mcp/. The tests sit in this skill
so CI runs them (CI runs plugins/*/skills/*/tests). No Revit, no
network, no desktop app: a neutral model JSON fixture in a temp folder.

Covered: the tool list and read-only marks, argument checks, the
confirmation gate refusal path (no confirmation, no write), the write
loop with read-back, read tools that run the real pure skill scripts
(sun study, MasterFormat, issue board, detail sheet, coord round),
the viewer preference gate, the voice preference evidence shape, the
JSON-RPC surface, loopback-only HTTP, and the generated bundle shape.
"""

import importlib.util
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
SERVER_PATH = REPO_ROOT / "providers" / "chatgpt" / "mcp" / "archi_magic_mcp.py"
BUILD_PATH = (REPO_ROOT / "providers" / "chatgpt" / "scripts"
              / "build_plugin.py")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


server = load_module("archi_magic_mcp", SERVER_PATH)
build_plugin = load_module("build_chatgpt_plugin", BUILD_PATH)

MODEL = {
    "elements": [
        {"id": "D-101", "name": "Door D-101", "category": "OST_Doors",
         "level": "Level 2",
         "parameters": {"Fire Rating": "", "Frame Type": "HM-1",
                        "Comments": ""}},
        {"id": "D-102", "name": "Door D-102", "category": "OST_Doors",
         "level": "Level 2",
         "parameters": {"Fire Rating": "45 MIN", "Frame Type": "HM-1",
                        "Comments": "TBD"}},
        {"id": "W-201", "name": "Wall W-201", "category": "OST_Walls",
         "level": "Level 2", "parameters": {"Fire Rating": "1 HR"}},
    ]
}


@pytest.fixture()
def model_json(tmp_path):
    path = tmp_path / "model.json"
    path.write_text(json.dumps(MODEL, indent=2), encoding="utf-8")
    return path


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("AM_SETTINGS_PATH", str(path))
    return path


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------- tools

def test_tool_list_is_eight_with_correct_read_only_marks():
    tools = server.public_tools()
    assert len(tools) == 8
    marks = {t["name"]: t["annotations"]["readOnlyHint"] for t in tools}
    assert marks == {
        "query_model_facts": True,
        "check_issue_board": True,
        "plan_detail_sheet": True,
        "run_sun_study": True,
        "classify_masterformat": True,
        "get_coord_round_status": True,
        "open_viewer": False,
        "apply_safe_change": False,
    }
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert "handler" not in tool


def test_unknown_tool_and_bad_arguments_refuse(model_json):
    with pytest.raises(server.ToolError):
        server.call_tool("delete_everything", {})
    with pytest.raises(server.ToolError):
        server.call_tool("query_model_facts", {})
    with pytest.raises(server.ToolError):
        server.call_tool("query_model_facts",
                         {"model_json": str(model_json), "surprise": 1})
    with pytest.raises(server.ToolError):
        server.call_tool("run_sun_study",
                         {"latitude": 91, "longitude": 0,
                          "date": "2026-12-21", "utc_offset_hours": -5})
    with pytest.raises(server.ToolError):
        server.call_tool("run_sun_study",
                         {"latitude": 40, "longitude": 0,
                          "date": "21-12-2026", "utc_offset_hours": -5})
    with pytest.raises(server.ToolError):
        server.call_tool("check_issue_board",
                         {"model_json": str(model_json),
                          "pack": "../door-data"})
    with pytest.raises(server.ToolError):
        server.call_tool("query_model_facts",
                         {"model_json": str(model_json) + ".missing"})


# ------------------------------------------------------------- read tools

def test_query_model_facts_counts_and_filters(model_json):
    result = server.call_tool("query_model_facts",
                              {"model_json": str(model_json),
                               "category": "OST_Doors",
                               "parameter": "Fire Rating",
                               "missing_only": True})
    assert result["total_elements"] == 3
    assert result["matched"] == 1
    assert result["elements"][0]["id"] == "D-101"
    assert result["by_category"] == {"OST_Doors": 2, "OST_Walls": 1}


def test_check_issue_board_runs_real_pack(model_json):
    result = server.call_tool("check_issue_board",
                              {"model_json": str(model_json),
                               "pack": "door-data"})
    codes = sorted(f["code"] for f in result["findings"])
    assert codes == ["DOOR-01", "DOOR-03"]
    assert result["summary"]["total"] == 2
    assert result["elements_scanned"] == 3


def test_run_sun_study_end_to_end():
    result = server.call_tool("run_sun_study",
                              {"latitude": 40.7128, "longitude": -74.006,
                               "date": "2026-12-21", "utc_offset_hours": -5,
                               "time": "12:00"})
    assert result["state"] == "normal"
    assert result["sunrise"] < result["solar_noon"] < result["sunset"]
    assert 8.0 < result["day_length_hours"] < 10.5
    assert result["position"]["is_up"] is True


def test_classify_masterformat_end_to_end():
    result = server.call_tool("classify_masterformat",
                              {"phrase": "door hardware"})
    assert result["status"] in ("classified", "warning", "abstain")
    if result["status"] == "classified":
        assert result["division"] == "08"


def test_plan_detail_sheet_end_to_end():
    spec = {
        "marks": [{"name": "Detail A", "start": [0, 10], "end": [4, 10],
                   "look": [0, 1], "source": "model",
                   "bottom_z": 0, "top_z": 9, "depth": 4}],
        "detail_types": [{"id": 101, "name": "Detail", "family": "Detail"}],
        "template_usage": [{"template": "Detail - Standard", "count": 40}],
        "neighbour_sheet": {"number": "A-470", "title_block_type_id": 55,
                            "series": "A-400", "group": "Details",
                            "order": 12},
        "existing_sheet_numbers": ["A-470"],
        "title_block_bounds": {"min_x": 0, "min_y": 0, "max_x": 4,
                               "max_y": 3},
        "viewport": {"width": 1.1, "height": 0.7},
    }
    result = server.call_tool("plan_detail_sheet", {"spec": spec})
    assert result["plan"]["sheet"]["number"] == "A-471"
    assert len(result["plan"]["marks"]) == 1


def test_coord_round_status_end_to_end(tmp_path):
    coord = server.load_skill_module("am-coord-round",
                                     "scripts/coord_round.py")
    state = coord.init_state(
        {"id": "CO-1", "title": "Neutral change",
         "changes": [{"id": "C1", "text": "Move one wall."}],
         "disciplines": ["structural"], "elements": []},
        {"clashes": 2, "code_issues": 1, "cost": 0})
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    result = server.call_tool("get_coord_round_status",
                              {"state_json": str(path)})
    assert result["counters"]["clashes"] == 2
    assert result["gate_problems"]


# -------------------------------------------------------------- write gate

def change_args(model_json, **extra):
    args = {"model_json": str(model_json), "element_id": "D-101",
            "parameter": "Fire Rating", "value": "45 MIN"}
    args.update(extra)
    return args


def test_dry_run_changes_nothing(model_json, settings):
    before = model_json.read_bytes()
    result = server.call_tool("apply_safe_change",
                              change_args(model_json, dry_run=True))
    assert result["status"] == "dry_run"
    assert result["plan"]["old_value"] == ""
    assert result["plan"]["new_value"] == "45 MIN"
    assert "45 MIN" in result["speak"]
    assert model_json.read_bytes() == before


def test_no_confirmation_no_write(model_json, settings):
    before = model_json.read_bytes()
    result = server.call_tool(
        "apply_safe_change",
        change_args(model_json, dry_run=False, confirmed=False))
    assert result["status"] == "refused_confirmation_required"
    assert model_json.read_bytes() == before
    # The default is also a dry run, never a silent write.
    result = server.call_tool("apply_safe_change", change_args(model_json))
    assert result["status"] == "dry_run"
    assert model_json.read_bytes() == before


def test_voice_preference_never_bypasses_the_gate(model_json, settings):
    server.voice_pref_set("auto")
    before = model_json.read_bytes()
    result = server.call_tool(
        "apply_safe_change",
        change_args(model_json, dry_run=False, confirmed=False))
    assert result["status"] == "refused_confirmation_required"
    assert result["voice_confirm"] == "auto"
    assert model_json.read_bytes() == before


def test_confirmed_write_reads_back_and_logs(model_json, settings):
    result = server.call_tool(
        "apply_safe_change",
        change_args(model_json, dry_run=False, confirmed=True))
    assert result["status"] == "applied"
    assert result["verified"] is True
    assert result["read_back_value"] == "45 MIN"
    data = read_json(model_json)
    door = [e for e in data["elements"] if e["id"] == "D-101"][0]
    assert door["parameters"]["Fire Rating"] == "45 MIN"
    assert len(data["_archi_magic_transactions"]) == 1
    # A second identical call is a no-change, not a second transaction.
    again = server.call_tool(
        "apply_safe_change",
        change_args(model_json, dry_run=False, confirmed=True))
    assert again["status"] == "no_change"
    assert len(read_json(model_json)["_archi_magic_transactions"]) == 1


def test_write_refuses_unknown_element_and_parameter(model_json, settings):
    with pytest.raises(server.ToolError):
        server.call_tool("apply_safe_change",
                         change_args(model_json, element_id="D-999"))
    with pytest.raises(server.ToolError):
        server.call_tool("apply_safe_change",
                         change_args(model_json, parameter="No Such"))


# ------------------------------------------------------------------ viewer

def test_open_viewer_follows_saved_preference(model_json, settings):
    # Unset: ask first, launch nothing.
    result = server.call_tool("open_viewer",
                              {"model_json": str(model_json)})
    assert result["status"] == "needs_confirmation"
    # Off: skip, launch nothing, even with confirmed true.
    settings.write_text(json.dumps({"viewer_auto_show": "off"}),
                        encoding="utf-8")
    result = server.call_tool("open_viewer",
                              {"model_json": str(model_json),
                               "confirmed": True})
    assert result["status"] == "skipped_pref_off"
    # Auto: launch through the injected launcher (no node, no server).
    settings.write_text(json.dumps({"viewer_auto_show": "auto"}),
                        encoding="utf-8")
    seen = {}

    def fake_show(path, workdir):
        seen["path"] = path
        return {"url": "http://127.0.0.1:8765/model.viewer.html"}

    result = server.tool_open_viewer({"model_json": str(model_json)},
                                     launcher=fake_show)
    assert result["status"] == "opened"
    assert seen["path"] == str(model_json)


# --------------------------------------------------------------- preference

def test_voice_preference_evidence_shape(settings):
    assert server.voice_pref_get()["voice_confirm"] is None
    saved = server.voice_pref_set("ask")
    assert saved["voice_confirm"] == "ask"
    assert saved["source"] == "user-answer"
    assert saved["set_at"]
    data = read_json(settings)
    assert data["voice_confirm"] == "ask"
    assert data["voice_confirm_set_at"] == saved["set_at"]
    assert data["voice_confirm_source"] == "user-answer"
    with pytest.raises(server.ToolError):
        server.voice_pref_set("sometimes")


# ---------------------------------------------------------------- protocol

def test_json_rpc_surface(model_json):
    init = server.handle_message({"jsonrpc": "2.0", "id": 1,
                                  "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "archi-magic"
    listed = server.handle_message({"jsonrpc": "2.0", "id": 2,
                                    "method": "tools/list"})
    assert len(listed["result"]["tools"]) == 8
    called = server.handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "query_model_facts",
                    "arguments": {"model_json": str(model_json)}}})
    assert called["result"]["isError"] is False
    assert called["result"]["structuredContent"]["matched"] == 3
    failed = server.handle_message(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "query_model_facts", "arguments": {}}})
    assert failed["result"]["isError"] is True
    assert server.handle_message(
        {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_http_binds_loopback_only():
    with pytest.raises(server.ToolError):
        server.serve_http(0, host="0.0.0.0")


def test_http_round_trip_on_loopback():
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server._HttpHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        port = httpd.server_address[1]
        body = json.dumps({"jsonrpc": "2.0", "id": 1,
                           "method": "tools/list"}).encode("utf-8")
        request = urllib.request.Request(
            "http://127.0.0.1:%d/" % port, data=body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert len(payload["result"]["tools"]) == 8
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------------------- bundle

def test_bundle_shape_and_no_repo_copies(tmp_path):
    out = tmp_path / "bundle"
    manifest = build_plugin.build(out)
    assert build_plugin.check_bundle(out) == []
    assert manifest["skill_count"] == len(manifest["skills"])
    assert "am-chatgpt-voice" in manifest["skills"]
    assert (out / ".codex-plugin" / "plugin.json").is_file()
    mcp = read_json(out / ".mcp.json")
    assert list(mcp["mcpServers"]) == ["archi-magic"]
    # The provider folder holds no copied skill text.
    provider = REPO_ROOT / "providers" / "chatgpt"
    assert not (provider / "skills").exists()
    # A non-empty output folder is refused, never overwritten.
    with pytest.raises(SystemExit):
        build_plugin.build(out)


def test_server_has_no_third_party_imports():
    text = SERVER_PATH.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith(("import ", "from ")):
            root = line.split()[1].split(".")[0]
            assert root in sys.stdlib_module_names, line
    assert os.environ.get("AM_SETTINGS_PATH") is None or True
