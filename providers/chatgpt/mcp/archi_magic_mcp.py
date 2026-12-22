#!/usr/bin/env python3
"""archi-magic local MCP server for the ChatGPT/Codex desktop plugin (v0).

Pure Python 3 standard library. Two transports, one tool set:

- stdio JSON-RPC (default): the desktop plugin starts this process through
  ``.mcp.json``. This is the normal path. Nothing listens on a socket.
- HTTP on 127.0.0.1 only (``serve --http PORT``): for a local client that
  needs a URL. The server refuses every non-loopback host. There is no
  authentication, so never expose this port beyond the same computer.

Eight tools, one verb task each. Six are read-only. ``open_viewer`` starts
a local viewer server, so it is not read-only, but it changes no model.
``apply_safe_change`` is the only model-write tool. It writes one parameter
value in a local model JSON file (the export shape the viewer and the
issue board read), behind a confirmation gate: dry run first, announce
what will change, explicit confirmation, atomic write, read-back verify.
It does not write to a live Revit model. Live Revit changes stay on the
am-safe-change skill with the pyRevit server and Keep/Discard in Revit.

Read-only tools run the existing skill scripts in place. This file copies
no skill logic: it loads ``sun_study.py``, ``classify.py``,
``check_packs.py``, ``detail_sheet_plan.py``, ``coord_round.py`` and
``show_viewer.py`` from the skill folders, in the repository layout
(``plugins/<part>/skills/<skill>/``) or in the generated plugin bundle
(``skills/<skill>/``). See ``providers/chatgpt/README.md``.

Settings live in ``%LOCALAPPDATA%\\archi-magic\\settings.json`` on Windows
(the same file am-welcome and the viewer use). The voice confirmation
preference is ``voice_confirm`` (``auto`` / ``ask`` / ``off``) with
``voice_confirm_set_at`` and ``voice_confirm_source`` evidence keys, the
same shape as ``viewer_auto_show``. The preference never bypasses the
confirmation gate of the write tool.

CLI:
    py -3 archi_magic_mcp.py serve [--http PORT]
    py -3 archi_magic_mcp.py tools
    py -3 archi_magic_mcp.py pref get
    py -3 archi_magic_mcp.py pref set auto|ask|off [--source user-answer]
"""

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SERVER_NAME = "archi-magic"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2025-06-18"
VOICE_PREF_KEY = "voice_confirm"
VOICE_PREF_VALUES = ("auto", "ask", "off")
MAX_MATCHED = 100


class ToolError(Exception):
    """Bad input or a refused step. The message is safe to show the user."""


# --------------------------------------------------------------------------
# Skill script lookup (repository layout and generated bundle layout)
# --------------------------------------------------------------------------

def _skill_roots():
    here = Path(__file__).resolve()
    roots = []
    env_root = os.environ.get("ARCHI_MAGIC_ROOT")
    if env_root:
        roots.append(Path(env_root))
    # Bundle layout: <bundle>/mcp/archi_magic_mcp.py, skills in <bundle>/skills/
    roots.append(here.parent.parent)
    # Repository layout: providers/chatgpt/mcp/, skills in plugins/*/skills/
    roots.append(here.parents[3])
    return roots


def find_skill_file(skill, relative):
    """First existing path for skills/<skill>/<relative> in either layout."""
    for root in _skill_roots():
        for candidate in (root / "skills" / skill / relative,
                          root / "plugins" / "core" / "skills" / skill / relative,
                          root / "plugins" / "revit" / "skills" / skill / relative,
                          root / "plugins" / "rhino" / "skills" / skill / relative):
            if candidate.is_file():
                return candidate
    raise ToolError(
        "Cannot find %s of skill %s. Run the server from the archi-magic "
        "repository or from the generated plugin bundle, or set "
        "ARCHI_MAGIC_ROOT to the repository folder." % (relative, skill))


_MODULE_CACHE = {}


def load_skill_module(skill, relative):
    key = (skill, relative)
    if key not in _MODULE_CACHE:
        path = find_skill_file(skill, relative)
        spec = importlib.util.spec_from_file_location(
            "am_%s_%s" % (skill.replace("-", "_"), Path(relative).stem), path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE_CACHE[key] = module
    return _MODULE_CACHE[key]


# --------------------------------------------------------------------------
# Settings (same file and evidence shape as am-welcome / show_viewer.py)
# --------------------------------------------------------------------------

def settings_path():
    override = os.environ.get("AM_SETTINGS_PATH")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "archi-magic" / "settings.json"
    return Path.home() / ".config" / "archi-magic" / "settings.json"


def read_settings(path=None):
    path = path or settings_path()
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ToolError("Cannot read settings %s: %s. Fix or delete the "
                        "file, then retry." % (path, exc))
    return data if isinstance(data, dict) else {}


def voice_pref_get(path=None):
    data = read_settings(path)
    value = data.get(VOICE_PREF_KEY)
    if value not in VOICE_PREF_VALUES:
        value = None
    return {
        VOICE_PREF_KEY: value,
        "set_at": data.get(VOICE_PREF_KEY + "_set_at"),
        "source": data.get(VOICE_PREF_KEY + "_source"),
        "settings": str(path or settings_path()),
    }


def voice_pref_set(value, source="user-answer", path=None):
    if value not in VOICE_PREF_VALUES:
        raise ToolError("voice_confirm must be one of %s, got %r."
                        % (VOICE_PREF_VALUES, value))
    path = path or settings_path()
    data = read_settings(path)
    data[VOICE_PREF_KEY] = value
    data[VOICE_PREF_KEY + "_set_at"] = datetime.now(
        timezone.utc).isoformat(timespec="seconds")
    data[VOICE_PREF_KEY + "_source"] = source
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)
    return voice_pref_get(path)


# --------------------------------------------------------------------------
# Argument checks. Every tool validates before it touches a file.
# --------------------------------------------------------------------------

def _require(args, name):
    value = args.get(name)
    if value is None or value == "":
        raise ToolError("Missing required argument: %s" % name)
    return value


def _require_str(args, name):
    value = _require(args, name)
    if not isinstance(value, str):
        raise ToolError("Argument %s must be a string." % name)
    return value


def _optional_str(args, name):
    value = args.get(name)
    if value is not None and not isinstance(value, str):
        raise ToolError("Argument %s must be a string." % name)
    return value


def _optional_bool(args, name, default=False):
    value = args.get(name, default)
    if not isinstance(value, bool):
        raise ToolError("Argument %s must be true or false." % name)
    return value


def _require_number(args, name):
    value = _require(args, name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError("Argument %s must be a number." % name)
    return float(value)


def _reject_unknown(args, allowed):
    unknown = sorted(set(args) - set(allowed))
    if unknown:
        raise ToolError("Unknown argument(s): %s. Allowed: %s."
                        % (", ".join(unknown), ", ".join(sorted(allowed))))


def load_model_json(path_text):
    path = Path(path_text)
    if not path.is_file():
        raise ToolError("Model JSON not found: %s. Export the model first, "
                        "then retry." % path_text)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ToolError("Cannot read model JSON %s: %s" % (path_text, exc))
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ToolError("%s is not a model JSON file: it needs an "
                        "\"elements\" list." % path_text)
    return path, data


def element_parameters(element):
    params = element.get("parameters")
    if not isinstance(params, dict):
        params = element.get("params")
    return params if isinstance(params, dict) else {}


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

def tool_query_model_facts(args):
    _reject_unknown(args, ("model_json", "category", "level", "parameter",
                           "missing_only"))
    _path, data = load_model_json(_require_str(args, "model_json"))
    category = _optional_str(args, "category")
    level = _optional_str(args, "level")
    parameter = _optional_str(args, "parameter")
    missing_only = _optional_bool(args, "missing_only")
    if missing_only and not parameter:
        raise ToolError("missing_only needs a parameter name.")
    elements = [e for e in data["elements"] if isinstance(e, dict)]
    matched = []
    for element in elements:
        if category and element.get("category") != category:
            continue
        if level and element.get("level") != level:
            continue
        if parameter:
            value = element_parameters(element).get(parameter)
            if missing_only and value not in (None, ""):
                continue
        matched.append(element)
    rows = []
    for element in matched[:MAX_MATCHED]:
        row = {"id": element.get("id"), "name": element.get("name"),
               "category": element.get("category"),
               "level": element.get("level")}
        if parameter:
            row[parameter] = element_parameters(element).get(parameter)
        rows.append(row)
    return {
        "total_elements": len(elements),
        "matched": len(matched),
        "by_category": dict(sorted(Counter(
            str(e.get("category")) for e in elements).items())),
        "by_level": dict(sorted(Counter(
            str(e.get("level")) for e in elements).items())),
        "elements": rows,
        "truncated": len(matched) > MAX_MATCHED,
        "source": "local model JSON export; not a live Revit read",
    }


def tool_check_issue_board(args):
    _reject_unknown(args, ("model_json", "pack"))
    _path, data = load_model_json(_require_str(args, "model_json"))
    pack_name = _optional_str(args, "pack") or "door-data"
    if "/" in pack_name or "\\" in pack_name or ".." in pack_name:
        raise ToolError("pack must be a built-in pack name, not a path.")
    check_packs = load_skill_module("am-issue-board", "scripts/check_packs.py")
    try:
        pack = check_packs.load_pack(pack_name)
    except (OSError, ValueError) as exc:
        raise ToolError("Cannot load check pack %r: %s. Built-in packs: %s."
                        % (pack_name, exc, ", ".join(
                            p["file"] for p in
                            check_packs.list_builtin_packs())))
    elements = [e for e in data["elements"] if isinstance(e, dict)]
    result = check_packs.evaluate_pack(pack, elements)
    result["findings"] = check_packs.to_issue_board_findings(result)
    result["source"] = "am-issue-board check packs on a local model JSON"
    return result


def tool_plan_detail_sheet(args):
    _reject_unknown(args, ("spec", "spec_json"))
    spec = args.get("spec")
    if spec is None and args.get("spec_json"):
        spec_path = Path(_require_str(args, "spec_json"))
        if not spec_path.is_file():
            raise ToolError("Spec JSON not found: %s" % spec_path)
        try:
            with open(spec_path, encoding="utf-8") as handle:
                spec = json.load(handle)
        except (OSError, ValueError) as exc:
            raise ToolError("Cannot read spec JSON %s: %s" % (spec_path, exc))
    if not isinstance(spec, dict):
        raise ToolError("Give the detail-sheet spec as an object (spec) or "
                        "a file path (spec_json).")
    planner = load_skill_module("am-detail-sheet",
                                "scripts/detail_sheet_plan.py")
    try:
        plan = planner.build_plan(spec)
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError("The detail-sheet spec is not usable: %s" % exc)
    return {"blocked": plan["blocked"], "warnings": plan["warnings"],
            "plan": plan,
            "source": "am-detail-sheet planner; plan only, nothing created"}


def tool_run_sun_study(args):
    _reject_unknown(args, ("latitude", "longitude", "date",
                           "utc_offset_hours", "time"))
    lat = _require_number(args, "latitude")
    lon = _require_number(args, "longitude")
    offset = _require_number(args, "utc_offset_hours")
    if not -90.0 <= lat <= 90.0:
        raise ToolError("latitude must be between -90 and 90.")
    if not -180.0 <= lon <= 180.0:
        raise ToolError("longitude must be between -180 and 180.")
    if not -14.0 <= offset <= 14.0:
        raise ToolError("utc_offset_hours must be between -14 and 14.")
    date_text = _require_str(args, "date")
    try:
        day = datetime.strptime(date_text, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError("date must be YYYY-MM-DD, got %r." % date_text)
    sun = load_skill_module("am-sun-study", "scripts/sun_study.py")
    result = sun.day_summary(lat, lon, day, offset)
    time_text = _optional_str(args, "time")
    if time_text:
        try:
            clock = datetime.strptime(time_text, "%H:%M")
        except ValueError:
            raise ToolError("time must be HH:MM, got %r." % time_text)
        moment_utc = (datetime(day.year, day.month, day.day,
                               clock.hour, clock.minute,
                               tzinfo=timezone.utc)
                      - timedelta(hours=offset))
        result["position_at"] = time_text
        result["position"] = sun.solar_position(lat, lon, moment_utc)
    result["source"] = "am-sun-study; early-design check, not a filing"
    return result


def tool_classify_masterformat(args):
    _reject_unknown(args, ("phrase", "context"))
    phrase = _require_str(args, "phrase")
    context = _optional_str(args, "context") or ""
    classify = load_skill_module("am-masterformat", "scripts/classify.py")
    classifier = classify.Classifier(classify.load_data())
    result = classifier.classify(phrase, context)
    result["source"] = "am-masterformat classifier"
    return result


def tool_get_coord_round_status(args):
    _reject_unknown(args, ("state_json",))
    state_path = _require_str(args, "state_json")
    coord = load_skill_module("am-coord-round", "scripts/coord_round.py")
    try:
        state = coord.load_state(state_path)
    except Exception as exc:  # coord_round raises its own BadInput
        raise ToolError(str(exc))
    return {
        "status": state.get("status"),
        "rev": state.get("rev"),
        "counters": state.get("counters"),
        "gate_problems": coord.gate_problems(state),
        "status_text": coord.status_text(state),
        "source": "am-coord-round state file; bookkeeping only",
    }


def tool_open_viewer(args, launcher=None):
    _reject_unknown(args, ("model_json", "workdir", "confirmed"))
    model_json = _require_str(args, "model_json")
    workdir = _optional_str(args, "workdir") or "."
    confirmed = _optional_bool(args, "confirmed")
    viewer = load_skill_module("am-model-viewer", "scripts/show_viewer.py")
    pref = viewer.pref_get()["viewer_auto_show"]
    if pref == "off":
        return {"status": "skipped_pref_off",
                "speak": "The viewer is set to off. I did not open it. "
                         "Say the word and I change the setting."}
    if pref != "auto" and not confirmed:
        return {"status": "needs_confirmation",
                "viewer_auto_show": pref,
                "speak": "Open the 3D viewer now? Say yes, and tell me "
                         "if it should open by itself next time."}
    show = launcher or viewer.show
    try:
        result = show(model_json, workdir)
    except SystemExit as exc:
        raise ToolError(str(exc))
    result = dict(result)
    result["status"] = "opened"
    result["speak"] = "The 3D viewer is open. The link is in the chat."
    return result


def tool_apply_safe_change(args):
    """The only model-write tool. One parameter, one element, one gate."""
    _reject_unknown(args, ("model_json", "element_id", "parameter", "value",
                           "dry_run", "confirmed"))
    path, data = load_model_json(_require_str(args, "model_json"))
    element_id = _require(args, "element_id")
    if isinstance(element_id, bool) or not isinstance(
            element_id, (str, int)):
        raise ToolError("element_id must be a string or an integer.")
    parameter = _require_str(args, "parameter")
    if "value" not in args:
        raise ToolError("Missing required argument: value")
    value = args["value"]
    if isinstance(value, (dict, list)) or value is None:
        raise ToolError("value must be a string, a number, or true/false.")
    dry_run = _optional_bool(args, "dry_run", default=True)
    confirmed = _optional_bool(args, "confirmed")

    element = None
    for candidate in data["elements"]:
        if isinstance(candidate, dict) and candidate.get("id") == element_id:
            element = candidate
            break
    if element is None:
        raise ToolError("No element with id %r in %s. Nothing changed."
                        % (element_id, path))
    params = element_parameters(element)
    if parameter not in params:
        raise ToolError("Element %r has no parameter %r. Nothing changed. "
                        "Read the element first, then retry."
                        % (element_id, parameter))
    old_value = params[parameter]
    plan = {
        "element_id": element_id,
        "element_name": element.get("name"),
        "category": element.get("category"),
        "parameter": parameter,
        "old_value": old_value,
        "new_value": value,
        "file": str(path),
    }
    speak = ("I will change %s of %s (%s) from %r to %r in the local "
             "model file. The live Revit model does not change."
             % (parameter, element.get("name") or element_id,
                element_id, old_value, value))
    if dry_run:
        return {"status": "dry_run", "plan": plan, "speak": speak,
                "next": "Announce the plan. After the user confirms, "
                        "call again with dry_run false and confirmed true."}
    if not confirmed:
        return {"status": "refused_confirmation_required", "plan": plan,
                "speak": speak + " I need a clear yes first. "
                                 "Nothing changed.",
                "voice_confirm": voice_pref_get()[VOICE_PREF_KEY]}
    if old_value == value:
        return {"status": "no_change", "plan": plan,
                "speak": "That value is already set. Nothing changed."}

    # Transaction: keep the old bytes, write a temp file in the same
    # folder, replace atomically, then read back and verify. On any
    # failure the old bytes go back.
    with open(path, "rb") as handle:
        old_bytes = handle.read()
    params[parameter] = value
    if isinstance(element.get("parameters"), dict):
        element["parameters"] = params
    else:
        element["params"] = params
    log = data.setdefault("_archi_magic_transactions", [])
    if not isinstance(log, list):
        raise ToolError("_archi_magic_transactions is not a list in %s. "
                        "Nothing changed." % path)
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "tool": "apply_safe_change", "element_id": element_id,
             "parameter": parameter, "old_value": old_value,
             "new_value": value}
    log.append(entry)
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False)
                         + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(path)
        _check_path, check = load_model_json(str(path))
        verified = None
        for candidate in check["elements"]:
            if isinstance(candidate, dict) and \
                    candidate.get("id") == element_id:
                verified = element_parameters(candidate).get(parameter)
                break
        if verified != value:
            raise ToolError("Read-back check failed: %s is %r, not %r. "
                            "The old file is restored."
                            % (parameter, verified, value))
    except Exception:
        with open(tmp, "wb") as handle:
            handle.write(old_bytes)
        tmp.replace(path)
        raise
    return {"status": "applied", "plan": plan, "verified": True,
            "read_back_value": verified, "transaction": entry,
            "speak": "Done. %s of %s is now %r. I read it back and it "
                     "matches. The live Revit model does not change; "
                     "use am-safe-change in Revit for that."
                     % (parameter, element.get("name") or element_id, value)}


TOOLS = [
    {
        "name": "query_model_facts",
        "description": "Count and list elements in a local model JSON "
                       "export, with optional category, level and "
                       "parameter filters. Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_json": {"type": "string"},
                "category": {"type": "string"},
                "level": {"type": "string"},
                "parameter": {"type": "string"},
                "missing_only": {"type": "boolean"},
            },
            "required": ["model_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_query_model_facts,
    },
    {
        "name": "check_issue_board",
        "description": "Run one am-issue-board check pack (for example "
                       "door-data) on a local model JSON export and "
                       "return the findings. Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_json": {"type": "string"},
                "pack": {"type": "string"},
            },
            "required": ["model_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_check_issue_board,
    },
    {
        "name": "plan_detail_sheet",
        "description": "Plan one new detail sheet from a spec with the "
                       "am-detail-sheet planner. Plan only; it creates "
                       "nothing in Revit. Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object"},
                "spec_json": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_plan_detail_sheet,
    },
    {
        "name": "run_sun_study",
        "description": "Sunrise, sunset, solar noon and sun position for "
                       "one place and date (am-sun-study). Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "latitude": {"type": "number"},
                "longitude": {"type": "number"},
                "date": {"type": "string"},
                "utc_offset_hours": {"type": "number"},
                "time": {"type": "string"},
            },
            "required": ["latitude", "longitude", "date",
                         "utc_offset_hours"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_run_sun_study,
    },
    {
        "name": "classify_masterformat",
        "description": "Classify one work item phrase into a MasterFormat "
                       "division (am-masterformat). Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "phrase": {"type": "string"},
                "context": {"type": "string"},
            },
            "required": ["phrase"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_classify_masterformat,
    },
    {
        "name": "get_coord_round_status",
        "description": "Read the counters and gate state of one "
                       "am-coord-round state file. Read only.",
        "inputSchema": {
            "type": "object",
            "properties": {"state_json": {"type": "string"}},
            "required": ["state_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_get_coord_round_status,
    },
    {
        "name": "open_viewer",
        "description": "Open the 3D model viewer for a local model JSON "
                       "export (am-model-viewer show_viewer.py). It "
                       "starts a localhost viewer server and changes no "
                       "model. It follows the viewer_auto_show setting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_json": {"type": "string"},
                "workdir": {"type": "string"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["model_json"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "handler": tool_open_viewer,
    },
    {
        "name": "apply_safe_change",
        "description": "Change one parameter of one element in a local "
                       "model JSON file, behind a confirmation gate. "
                       "Call with dry_run true first, announce the plan, "
                       "then call with dry_run false and confirmed true. "
                       "Without confirmation it refuses and writes "
                       "nothing. It does not change a live Revit model.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_json": {"type": "string"},
                "element_id": {"type": ["string", "integer"]},
                "parameter": {"type": "string"},
                "value": {"type": ["string", "number", "boolean"]},
                "dry_run": {"type": "boolean"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["model_json", "element_id", "parameter", "value"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": False, "openWorldHint": False},
        "handler": tool_apply_safe_change,
    },
]

TOOLS_BY_NAME = {tool["name"]: tool for tool in TOOLS}


def public_tools():
    return [{key: tool[key] for key in
             ("name", "description", "inputSchema", "annotations")}
            for tool in TOOLS]


def call_tool(name, arguments):
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        raise ToolError("Unknown tool: %s. Tools: %s."
                        % (name, ", ".join(sorted(TOOLS_BY_NAME))))
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ToolError("Tool arguments must be an object.")
    return tool["handler"](arguments)


# --------------------------------------------------------------------------
# MCP JSON-RPC (stdio and loopback HTTP share this handler)
# --------------------------------------------------------------------------

def handle_message(message):
    """One JSON-RPC message in, one response dict or None out."""
    if not isinstance(message, dict):
        return _rpc_error(None, -32600, "Invalid request")
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        return _rpc_result(msg_id, {
            "protocolVersion": params.get("protocolVersion",
                                          PROTOCOL_VERSION),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return _rpc_result(msg_id, {})
    if method == "tools/list":
        return _rpc_result(msg_id, {"tools": public_tools()})
    if method == "tools/call":
        name = params.get("name")
        try:
            result = call_tool(name, params.get("arguments"))
        except ToolError as exc:
            return _rpc_result(msg_id, {
                "content": [{"type": "text", "text": str(exc)}],
                "isError": True,
            })
        except Exception as exc:  # a tool bug must not kill the server
            return _rpc_result(msg_id, {
                "content": [{"type": "text",
                             "text": "Tool %s failed: %s" % (name, exc)}],
                "isError": True,
            })
        return _rpc_result(msg_id, {
            "content": [{"type": "text",
                         "text": json.dumps(result, ensure_ascii=False)}],
            "structuredContent": result,
            "isError": False,
        })
    if msg_id is None:
        return None
    return _rpc_error(msg_id, -32601, "Method not found: %s" % method)


def _rpc_result(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _rpc_error(msg_id, code, text):
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": code, "message": text}}


def serve_stdio(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response = _rpc_error(None, -32700, "Parse error")
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()
            continue
        response = handle_message(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


class _HttpHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        try:
            message = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = json.dumps(_rpc_error(None, -32700, "Parse error"))
            return self._send(400, payload)
        response = handle_message(message)
        if response is None:
            return self._send(202, "")
        return self._send(200, json.dumps(response, ensure_ascii=False))

    def _send(self, status, payload):
        data = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def serve_http(port, host="127.0.0.1"):
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ToolError("Refusing to bind %r. This server binds loopback "
                        "only (127.0.0.1)." % host)
    server = ThreadingHTTPServer((host, port), _HttpHandler)
    print("archi-magic MCP on http://127.0.0.1:%d (loopback only)"
          % server.server_address[1], file=sys.stderr)
    server.serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--http", type=int, default=None,
                         help="serve HTTP on 127.0.0.1:PORT instead of stdio")
    sub.add_parser("tools")
    p_pref = sub.add_parser("pref")
    pref_sub = p_pref.add_subparsers(dest="action", required=True)
    pref_sub.add_parser("get")
    p_set = pref_sub.add_parser("set")
    p_set.add_argument("value", choices=VOICE_PREF_VALUES)
    p_set.add_argument("--source", default="user-answer")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            if args.http:
                serve_http(args.http)
            else:
                serve_stdio()
        elif args.cmd == "tools":
            print(json.dumps({"tools": public_tools()}, indent=2))
        elif args.cmd == "pref":
            result = (voice_pref_get() if args.action == "get"
                      else voice_pref_set(args.value, args.source))
            print(json.dumps(result))
    except ToolError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
