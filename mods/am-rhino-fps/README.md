# am-rhino-fps (mod): Atrium Sweep

Atrium Sweep is a small first-person shooter that runs inside the Rhino 8 viewport. You walk an atrium courtyard with a colonnade, planters and a central pavilion. Five robots patrol it. Clear the atrium before they take your health.

This mod is a game, not a work tool. It is one Python 3 script that you run in Rhino. The plugin part only adds the `/am-rhino-fps` command, which tells Claude how to start it. The mod does not change Claude Code panes.

## What it does to your file

- It adds no objects, deletes nothing and never saves.
- It draws through Rhino display events (a "display conduit": code that draws extra things in a view without making objects).
- While it runs, it hides your objects in the game view only.
- When it ends, it restores the view camera, projection, display mode, grid and axes.
- Python 3 and Grasshopper: after you start this script with `_-RunPythonScript`, Grasshopper Python 3 components without an `out` output can print to the Rhino command line until Rhino restarts (mcneel/RhinoAI#142). Keep the `out` output on those components. See "Python 3 output in Grasshopper" in `skills/am-rhino-setup/references/rhino-gotchas.md`.
- It works in any model unit. It scales the atrium to your unit.

## Install

Option 1, through Claude Code:

```
/plugin install am-rhino-fps@archi-magic
```

Then type `/am-rhino-fps`. Claude gives you the path of the game file and the steps below.

Option 2, without Claude: download `game/atrium_sweep.py` from this folder.

## Start

1. Open Rhino 8. Use a new, empty file if you can. The game does not change your file, but an empty file is the safest place to play.
2. Click in a large Perspective view.
3. Type `_-RunPythonScript` and press Enter. Paste the full path of `atrium_sweep.py` in quotes and press Enter.
   Or: type `_ScriptEditor`, open the file, and click Run.
4. A black bar appears along the bottom of the view. The bar takes the keyboard and the mouse clicks, so no key goes to the Rhino command line and no click goes to your model.
5. If the game shows "PAUSED", click the black bar.

## Controls

| Key | Action |
|---|---|
| W A S D | Move |
| Mouse | Look (the mouse pointer is hidden while you play) |
| Arrow keys | Turn and look up or down |
| Left click or Space | Fire |
| R | Reload (12 shots in a magazine) |
| Enter | Play again after a round |
| Esc | Exit the game |

A head hit takes a robot down at once. A body hit needs three. Planters are low: you can shoot over them, but you cannot walk through them.

## Exit

Press **Esc**. Alt+F4 on the black bar also ends the game. If you switch to another window, the game pauses and gives the mouse back.

## Self-playing demo

Claude can run a short demo through the rhino-mcp tool `run_python` (`/am-rhino-fps demo`). The command file `commands/am-rhino-fps.md` has the exact script. It runs the game file with these inputs:

```
INPUTS = {"demo_seconds": 8, "capture": "C:/temp/atrium-sweep.png"}
```

The player plays itself. The script prints one line that starts with `AM_RESULT ` with the frame count, the measured frame rate, the round state and the document "modified" flag before and after. `"autoplay": False` makes the player stand still.

## Tested

- Pure game logic: `py -3 -m pytest -q tests` in this folder (map, hit tests, walls, robots, rounds).
- Rhino 8 on Windows, self-playing demo through rhino-mcp `run_python` (the script in the command file), three runs: 47 to 52 frames per second measured (frames divided by time). The frame images showed the atrium, robots, hits and the readouts. In an empty file the object count stayed 0 and the "modified" flag stayed off.

Not tested yet:

- Start with `_-RunPythonScript` or ScriptEditor > Run (and the `#! python3` first line).
- The interactive mode: the bar position, keys not reaching the command line, clicks with no Windows "ding", mouse look, pause on Alt+Tab, and Esc restoring the view. Please test these in an empty file and report what you see.
- CI does not run the tests in this folder (`scripts/run-python-tests.ps1` reads only `skills/*/tests`).

## Files

- `game/atrium_sweep.py`: the game. The game logic at the top has no Rhino imports. The Rhino part is at the bottom.
- `tests/test_atrium_sweep.py`: tests of the game logic.
- `commands/am-rhino-fps.md`: the `/am-rhino-fps` command.

## Naming

The folder name is `am-rhino-<name>`, so a Revit game can sit next to it as `mods/am-revit-<name>` under the same rules.

## Credit

Inspired by [AutoCAD-CS](https://github.com/mihonder/AutoCAD-CS) by mihonder, which draws a shooter with AutoCAD's own graphics. No code, names, maps or art come from it or from any commercial game. The atrium, the robots and all names here are original.
