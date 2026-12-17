"""Save each step of a long read-only job to disk at once (issue #616).

A worker that reads many fact groups from an open model can stop
without a report: a restart, a usage limit, a closed Revit. The
finished steps survive only when each step wrote its own file at
once, in a folder that a restart does not clear.

  save    Write one step result now.
          read_job_steps.py save --dir <folder> --step <name>
              --model <title or hash> --result-file <json file>
          The step file holds the step name, the save time, the
          model title or hash, and the result. A step file for a
          different model is not overwritten without --force.

  status  Which steps are done for this model, which are left.
          read_job_steps.py status --dir <folder>
              --model <title or hash> --steps a,b,c
          A step with a file for the same model is done; the next
          worker skips it. A step file for a changed model is
          stale: the worker reads that step again.

  collect Print every step result for this model as one JSON
          object. The main session reads the files, not only the
          worker's last message.

Exit codes: 0 done, 1 refused or stale steps present, 2 bad input.
"""

import argparse
import datetime
import json
import os
import sys


def step_path(folder, step):
    safe = "".join(c if (c.isalnum() or c in "-_") else "_"
                   for c in step)
    if not safe:
        raise ValueError("empty step name")
    return os.path.join(folder, safe + ".json")


def read_step(folder, step):
    path = step_path(folder, step)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save(folder, step, model, result, force=False):
    os.makedirs(folder, exist_ok=True)
    existing = read_step(folder, step)
    if existing and existing.get("model") != model and not force:
        raise ValueError(
            "step %s holds a result for another model (%s); "
            "use --force to replace it" % (step, existing.get("model")))
    record = {"step": step,
              "saved_at": datetime.datetime.now(
                  datetime.timezone.utc).isoformat(),
              "model": model,
              "result": result}
    path = step_path(folder, step)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
    os.replace(tmp, path)
    return path


def status(folder, model, steps):
    done, todo, stale = [], [], []
    for step in steps:
        record = read_step(folder, step)
        if record is None:
            todo.append(step)
        elif record.get("model") == model:
            done.append(step)
        else:
            stale.append(step)
            todo.append(step)
    return {"done": done, "todo": todo, "stale": stale}


def collect(folder, model):
    out = {}
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            with open(os.path.join(folder, name),
                      encoding="utf-8") as handle:
                record = json.load(handle)
            if record.get("model") == model:
                out[record["step"]] = record["result"]
    return out


def main(argv):
    parser = argparse.ArgumentParser(prog="read_job_steps.py")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("save", "status", "collect"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True)
        p.add_argument("--model", required=True)
        if name == "save":
            p.add_argument("--step", required=True)
            p.add_argument("--result-file", required=True)
            p.add_argument("--force", action="store_true")
        if name == "status":
            p.add_argument("--steps", required=True)
    args = parser.parse_args(argv[1:])
    try:
        if args.command == "save":
            with open(args.result_file, encoding="utf-8") as handle:
                result = json.load(handle)
            path = save(args.dir, args.step, args.model, result,
                        args.force)
            print(path)
            return 0
        if args.command == "status":
            steps = [s.strip() for s in args.steps.split(",")
                     if s.strip()]
            result = status(args.dir, args.model, steps)
            print(json.dumps(result, indent=2))
            return 1 if result["stale"] else 0
        print(json.dumps(collect(args.dir, args.model), indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print("refused: %s" % exc, file=sys.stderr)
        return 1 if isinstance(exc, ValueError) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
