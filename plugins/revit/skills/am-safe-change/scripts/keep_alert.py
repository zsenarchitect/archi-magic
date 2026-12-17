"""Optional alert while a real run waits for the user to click Keep or Discard.

The pyRevit agent runtime writes <run folder>/response.json when the run ends, which is
after the user clicks Keep or Discard. This script repeats a sound and a taskbar flash
until that file exists, or until the time cap is reached. It never touches Revit.

Start it in a second terminal, in the background, right before `run_modify`:
  python scripts/keep_alert.py --run-dir "%APPDATA%\\pyRevit\\agent\\runs" --run-id <run id>
or give the run folder: --run <run folder>

Exit code: 0 the response appeared, 3 the time cap was reached, 2 bad input.
Windows only for the sound and the flash. On other systems the alert is a terminal bell.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from run_record import default_run_dir, find_run_record  # noqa: E402

DEFAULT_INTERVAL = 60
DEFAULT_CAP = 3600
DEFAULT_TITLE = "Autodesk Revit"


def response_path(run):
    """The stop signal: response.json inside the run folder."""
    if os.path.isfile(run) and os.path.basename(run) == "response.json":
        return run
    return os.path.join(run, "response.json")


def watch(path, notify, interval=DEFAULT_INTERVAL, cap=DEFAULT_CAP,
          clock=time.time, sleep=time.sleep):
    """Call notify() now and every `interval` seconds until `path` exists.

    Returns "done" when the file appeared and "timeout" after `cap` seconds.
    """
    start = clock()
    while True:
        if os.path.isfile(path):
            return "done"
        if clock() - start >= cap:
            return "timeout"
        notify()
        sleep(interval)


def _flash_revit(title):
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class FLASHWINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND),
                    ("dwFlags", wintypes.DWORD), ("uCount", wintypes.UINT),
                    ("dwTimeout", wintypes.DWORD)]

    found = []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if buf.value.startswith(title):
                found.append(hwnd)
        return True

    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(enum_proc(each), 0)
    for hwnd in found:
        # FLASHW_ALL | FLASHW_TIMERNOFG: flash caption and taskbar until the window is in front.
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 3 | 12, 5, 0)
        user32.FlashWindowEx(ctypes.byref(info))


def system_notify(title=DEFAULT_TITLE, sound=True, flash=True):
    """One alert: a sound and a taskbar flash on the Revit window (Windows), else a bell."""
    if os.name != "nt":
        sys.stdout.write("\a")
        sys.stdout.flush()
        return
    if sound:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    if flash:
        try:
            _flash_revit(title)
        except Exception:
            pass  # The flash is a courtesy. The sound still works.


def resolve_run(args):
    if args.run:
        run = args.run
        if not (os.path.isdir(run) or os.path.basename(run) == "response.json"):
            raise ValueError("Run folder not found: %s" % run)
        return run
    if not args.run_id:
        raise ValueError("Give --run <run folder> or --run-id <run id>.")
    run_dir = args.run_dir or default_run_dir()
    # find_run_record needs response.json, which does not exist yet, so look for the folder.
    if not os.path.isdir(run_dir):
        raise ValueError("Run folder not found: %s" % run_dir)
    hits = [n for n in sorted(os.listdir(run_dir))
            if n.endswith("-" + args.run_id) and os.path.isdir(os.path.join(run_dir, n))]
    if len(hits) != 1:
        raise ValueError("Found %d run folders for run id %s." % (len(hits), args.run_id))
    return os.path.join(run_dir, hits[0])


def main(argv=None, notify=None, clock=time.time, sleep=time.sleep):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run", help="run folder, or its response.json")
    p.add_argument("--run-id", help="run id; the folder is found in --run-dir")
    p.add_argument("--run-dir", help="folder that holds the run folders (default: pyRevit agent runs)")
    p.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                   help="seconds between alerts (default %d)" % DEFAULT_INTERVAL)
    p.add_argument("--max-seconds", type=int, default=DEFAULT_CAP,
                   help="stop after this many seconds (default %d)" % DEFAULT_CAP)
    p.add_argument("--window-title", default=DEFAULT_TITLE, help="start of the Revit window title")
    p.add_argument("--no-sound", action="store_true")
    p.add_argument("--no-flash", action="store_true")
    args = p.parse_args(argv)
    if args.interval < 1 or args.max_seconds < 1:
        print("--interval and --max-seconds must be 1 or more.", file=sys.stderr)
        return 2
    try:
        run = resolve_run(args)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return 2
    if notify is None:
        def notify():
            system_notify(args.window_title, not args.no_sound, not args.no_flash)
    result = watch(response_path(run), notify, args.interval, args.max_seconds, clock, sleep)
    if result == "done":
        print("Run answered (response.json found). Alert stopped.")
        return 0
    print("Time cap reached. No response.json yet. Alert stopped.")
    return 3


if __name__ == "__main__":
    sys.exit(main())
