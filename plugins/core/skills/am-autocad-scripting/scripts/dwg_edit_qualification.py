#!/usr/bin/env python3
"""Check the AutoCAD edit command AMCADAPPLYREQUEST (issue #188, Phase 2).

qualify-dwg-edit.ps1 calls it two times: "prepare" makes the requests from the target list,
"check" reads the receipts, the drawing states and the kept drawing. It needs no AutoCAD.
Exit codes: 0 PASS, 1 FAIL, 2 cannot run.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import sys

import build_edit_request as builder

NEW_PATH = "ref/amq_ref.dwg"
KINDS = {"rename_layer", "map_entity", "repath_xref", "fill_attribute", "purge_layer", "purge_block",
         "purge_dim_style", "erase_empty_text"}
OLD_STATE = {"dbmod": "0", "layer AMQ_RENAME": "1", "layer AMQ_RENAMED": "0", "layer AMQ_EMPTY": "1",
             "block AMQ_VOID": "1", "dimstyle AMQ_DIM": "1", "xref path": "amq_ref.dwg", "lines NonStandard": "1"}
NEW_STATE = {"layer AMQ_RENAME": "0", "layer AMQ_RENAMED": "1", "layer AMQ_EMPTY": "0", "block AMQ_VOID": "0",
             "dimstyle AMQ_DIM": "0", "xref path": NEW_PATH, "lines NonStandard": "0"}
# The last receipt status of each case. "stopped" is a refusal.
LAST = {"discard": "discarded", "keep": "kept", "undo": "kept", "cancel": "cancelled", "refuse-hash": "stopped",
        "refuse-old-value": "stopped", "refuse-escape": "stopped", "refuse-dirty": "stopped"}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def plan(root):
    return {
        "rename_layers": {"AMQ_RENAME": "AMQ_RENAMED"},
        "map_layers": {"NonStandard": "A-WALL"},
        "repath_xrefs": {"amq_ref": NEW_PATH},
        "approved_root": root,
        "fill_attributes": [{"block": "AMQ_TITLE", "tag": "DRAWN_BY", "before": "", "after": "AM"}],
        "purge": {"layers": ["AMQ_EMPTY"], "blocks": ["AMQ_VOID"], "dim_styles": ["AMQ_DIM"]},
        "erase_empty_texts": True,
    }


def prepare(run):
    targets = json.loads((run / "targets.json").read_text(encoding="utf-8"))
    rows = builder.build_rows(targets, plan(str(run)))
    missing = KINDS - {row["kind"] for row in rows}
    if missing:
        raise builder.PlanError("no target for: %s" % ", ".join(sorted(missing)))
    good = json.loads(builder.build_request(targets, rows))

    def write(name, change=None):
        request = json.loads(json.dumps(good))
        if change:
            change(request)
        (run / ("request-%s.json" % name)).write_text(json.dumps(request), encoding="utf-8")

    def edit(kind, key, value):
        def change(request):
            for row in request["edits"]:
                if row["kind"] == kind:
                    row[key] = value
        return change

    write("good")
    write("bad-hash", lambda request: request.update(file_sha256="0" * 64))
    write("bad-before", edit("rename_layer", "before", "AMQ_OTHER"))
    write("bad-path", edit("repath_xref", "after", "../../../../amq_ref.dwg"))


def read_receipt(folder):
    files = sorted(folder.glob("request.json.*.receipt.jsonl"))
    if len(files) != 1:
        return []
    return [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines() if line.strip()]


def read_state(folder):
    try:
        lines = (folder / "state.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    return dict(line.split("=", 1) for line in lines if "=" in line)


def kept_drawing(path):
    """What the saved drawing holds, read by a library that is not AutoCAD."""
    import ezdxf
    doc = ezdxf.readfile(path)
    space = doc.modelspace()
    layers = {layer.dxf.name for layer in doc.layers}
    texts = [text for text in space.query("TEXT") if not text.dxf.text]
    drawn = [attrib.dxf.text for insert in space.query("INSERT") for attrib in insert.attribs if attrib.dxf.tag == "DRAWN_BY"]
    return {
        "rename_layer": "AMQ_RENAMED" in layers and "AMQ_RENAME" not in layers
                        and len(space.query('LINE[layer=="AMQ_RENAMED"]')) == 1,
        "map_entity": len(space.query('LINE[layer=="A-WALL"]')) == 2 and not space.query('*[layer=="NonStandard"]'),
        "purge_layer": "AMQ_EMPTY" not in layers and "NonStandard" in layers,
        "purge_block": "AMQ_VOID" not in doc.blocks and "AMQ_UNUSED" in doc.blocks,
        "purge_dim_style": "AMQ_DIM" not in doc.dimstyles,
        "erase_empty_text": not texts,
        "fill_attribute": drawn == ["AM"],
        "repath_xref": doc.blocks.get("amq_ref").block.dxf.get("xref_path", "").replace("\\", "/") == NEW_PATH,
    }


def check(run, acad_version):
    items = []

    def add(case, name, ok, detail=""):
        items.append({"case": case, "item": name, "result": "PASS" if ok else "FAIL", "detail": "" if ok else str(detail)})

    source = sha256(run / "edit.dwg")
    for case, want in LAST.items():
        folder = run / "cases" / case
        receipt, state = read_receipt(folder), read_state(folder)
        got = [row.get("status") for row in receipt]
        last = receipt[-1] if receipt else {}
        add(case, "last status is %s" % want, last.get("status") == want, last or "no receipt")
        if case in ("discard", "keep", "undo"):
            trial = next((row for row in receipt if row.get("status") in ("measured", "unqualified", "unresolved")), {})
            add(case, "trial measured and rolled back", trial.get("status") == "measured" and trial.get("baseline_restored") is True, trial)
            add(case, "one preview row for each edit", got.count("preview") == len(KINDS), got)
        if case.startswith("refuse"):
            add(case, "no trial ran", not {"measured", "unqualified", "unresolved", "kept"} & set(got), got)
        expected = NEW_STATE if case == "keep" else dict(OLD_STATE)
        # AutoCAD leaves DBMOD set after a rollback or an Undo.
        if case in ("discard", "undo", "refuse-dirty"):
            expected.pop("dbmod")
        wrong = {key: state.get(key) for key, value in expected.items() if state.get(key) != value}
        add(case, "open drawing has the %s state" % ("new" if case == "keep" else "old"), not wrong, wrong)
        same = (folder / "edit.dwg").is_file() and sha256(folder / "edit.dwg") == source
        add(case, "the command did not save the file", same, "SHA-256 changed")
    try:
        kept = kept_drawing(run / "cases" / "keep" / "kept.dxf")
    except Exception as error:  # a bad or missing file is a FAIL for each kind
        kept = {}
        print("Cannot read the kept drawing: %s" % error, file=sys.stderr)
    for kind in sorted(KINDS):
        add("saved copy", kind, kept.get(kind) is True, "not found in the saved copy")
    passed = all(row["result"] == "PASS" for row in items)
    return {"qualification": "archi-magic DWG edit, Phase 2 (issue #188)", "result": "PASS" if passed else "FAIL",
            "date": datetime.date.today().isoformat(), "acad_version": acad_version, "host": "AutoCAD Core Console",
            "items": items}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check AMCADAPPLYREQUEST.")
    parser.add_argument("step", choices=("prepare", "check"))
    parser.add_argument("run")
    parser.add_argument("--acad-version", default="unknown")
    args = parser.parse_args(argv)
    run = Path(args.run)
    try:
        if args.step == "prepare":
            prepare(run)
            return 0
        record = check(run, args.acad_version)
        (run / "result.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        print("FAIL: %s" % error, file=sys.stderr)
        return 2
    for row in record["items"]:
        print("%s  %s: %s%s" % (row["result"], row["case"], row["item"], "  " + row["detail"] if row["detail"] else ""))
    print("%s: %d passed, %d failed" % (record["result"], sum(row["result"] == "PASS" for row in record["items"]),
                                        sum(row["result"] == "FAIL" for row in record["items"])))
    return 0 if record["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
