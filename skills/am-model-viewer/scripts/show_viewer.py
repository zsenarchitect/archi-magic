"""One-step 3D viewer launcher: build, serve on localhost, health-check, print the URL.

The viewer page only runs its scripts when the Browser pane (Claude Code Desktop)
or the in-app browser (Codex) loads it over http://localhost or from inside the
working folder. A file:// page outside the working folder renders as a static
snapshot with no error. This script removes the manual steps that made agents
skip the viewer: it builds the page into <workdir>/.model-viewer-out/, starts
(or reuses) a small local server for that folder, checks the page answers, and
prints one JSON line with the URL to open or paste in chat.

Preference (first-run ask, stored with evidence, changeable any time):
  py -3 show_viewer.py pref get
  py -3 show_viewer.py pref set auto|ask|off --source user-answer
Show:
  py -3 show_viewer.py show <model.json> [--workdir DIR] [--port 8765]
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PREF_KEY = "viewer_auto_show"
PREF_VALUES = ("auto", "ask", "off")
OUT_DIR_NAME = ".model-viewer-out"
PAGE_NAME = "model.viewer.html"
STATE_NAME = "server.json"
DEFAULT_PORT = 8765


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
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot read settings {path}: {exc}. Fix or delete the file, then retry.")
    return data if isinstance(data, dict) else {}


def pref_get(path=None):
    data = read_settings(path)
    value = data.get(PREF_KEY)
    if value not in PREF_VALUES:
        value = None
    return {
        "viewer_auto_show": value,
        "set_at": data.get(PREF_KEY + "_set_at"),
        "source": data.get(PREF_KEY + "_source"),
        "settings": str(path or settings_path()),
    }


def pref_set(value, source="user-answer", path=None):
    if value not in PREF_VALUES:
        raise SystemExit(f"viewer_auto_show must be one of {PREF_VALUES}, got {value!r}.")
    path = path or settings_path()
    data = read_settings(path)
    data[PREF_KEY] = value
    data[PREF_KEY + "_set_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data[PREF_KEY + "_source"] = source
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return pref_get(path)


def health_ok(port, timeout=1.0):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/{PAGE_NAME}", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def build_page(model_json, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    page = out_dir / PAGE_NAME
    builder = Path(__file__).resolve().parent / "build-viewer.mjs"
    proc = subprocess.run(
        ["node", str(builder), str(model_json), str(page)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0 or not page.exists():
        raise SystemExit(
            "Viewer build failed. Is Node.js installed and on PATH? "
            f"Command: node {builder} {model_json} {page}\n{proc.stderr.strip()}"
        )
    return page


def start_server(out_dir, port):
    state_path = out_dir / STATE_NAME
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if state.get("dir") == str(out_dir) and health_ok(state.get("port", 0)):
            return state["port"], "reused"
    last_error = None
    for candidate in range(port, port + 10):
        if health_ok(candidate, timeout=0.3):
            continue  # some other app owns this port; do not reuse it
        cmd = [sys.executable, str(Path(__file__).resolve()), "serve",
               "--dir", str(out_dir), "--port", str(candidate)]
        kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                  "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **kwargs)
        for _ in range(50):
            if health_ok(candidate, timeout=0.3):
                state_path.write_text(json.dumps(
                    {"port": candidate, "pid": proc.pid, "dir": str(out_dir)}), encoding="utf-8")
                return candidate, "started"
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        last_error = candidate
    raise SystemExit(
        f"Viewer server did not answer on ports {port}-{port + 9} (last tried {last_error}). "
        "Check for a firewall prompt or a blocked localhost, then retry."
    )


def show(model_json, workdir, port=DEFAULT_PORT):
    model_json = Path(model_json)
    if not model_json.exists():
        raise SystemExit(f"Model JSON not found: {model_json}. Export first, then retry.")
    out_dir = (Path(workdir) / OUT_DIR_NAME).resolve()
    page = build_page(model_json.resolve(), out_dir)
    real_port, server = start_server(out_dir, port)
    if not health_ok(real_port):
        raise SystemExit(f"Viewer page built at {page} but http://127.0.0.1:{real_port} does not answer.")
    return {
        "url": f"http://127.0.0.1:{real_port}/{PAGE_NAME}",
        "file": str(page),
        "server": server,
        "pref": pref_get()["viewer_auto_show"],
        "next": "Open the URL in the Browser pane (Claude Code Desktop: preview_start with url; "
                "Codex: paste the URL in chat or open it in the in-app browser).",
    }


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def serve(directory, port):
    os.chdir(directory)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_pref = sub.add_parser("pref")
    pref_sub = p_pref.add_subparsers(dest="action", required=True)
    pref_sub.add_parser("get")
    p_set = pref_sub.add_parser("set")
    p_set.add_argument("value", choices=PREF_VALUES)
    p_set.add_argument("--source", default="user-answer")
    p_show = sub.add_parser("show")
    p_show.add_argument("model_json")
    p_show.add_argument("--workdir", default=".")
    p_show.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--dir", required=True)
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    if args.cmd == "pref":
        result = pref_get() if args.action == "get" else pref_set(args.value, args.source)
        print(json.dumps(result))
    elif args.cmd == "show":
        print(json.dumps(show(args.model_json, args.workdir, args.port)))
    elif args.cmd == "serve":
        serve(args.dir, args.port)


if __name__ == "__main__":
    main()
