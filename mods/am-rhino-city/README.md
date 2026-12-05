# am-rhino-city (mod): Plot Twist

Plot Twist is a small zoning game that runs inside the Rhino 8 viewport. You get an empty site of 16 x 16 plots (30 x 30 m each) with one existing street on the south edge, a budget, and a deadline. Lay out streets, zone the plots, and watch buildings grow inside their setbacks, month by month.

This mod is a game, not a work tool. It is one Python 3 script that you run in Rhino. The plugin part only adds the `/am-rhino-city` command, which tells Claude how to start it. The mod does not change Claude Code panes.

## What it does to your file

- It adds no objects, deletes nothing and never saves.
- It draws through Rhino display events (a "display conduit": code that draws extra things in a view without making objects).
- Clicks go through a Rhino point pick (GetPoint). A point pick reads a location only. It does not select or change your objects.
- While it runs, it hides your objects in the game view only.
- When it ends, it restores the view camera, projection, display mode, grid and axes.
- Python 3 and Grasshopper: after you start this script with `_-RunPythonScript`, Grasshopper Python 3 components without an `out` output can print to the Rhino command line until Rhino restarts (mcneel/RhinoAI#142). Keep the `out` output on those components. See "Python 3 output in Grasshopper" in `skills/am-rhino-setup/references/rhino-gotchas.md`.
- It works in any model unit. It scales the site to your unit.

## Install

Option 1, through Claude Code:

```
/plugin install am-rhino-city@archi-magic
```

Then type `/am-rhino-city`. Claude gives you the path of the game file and the steps below.

Option 2, without Claude: download `game/plot_twist.py` from this folder.

## Start

1. Open Rhino 8. Use a new, empty file if you can. The game does not change your file, but an empty file is the safest place to play.
2. Click in a large Perspective view. The game turns it into a parallel (axonometric) view of the site.
3. Type `_-RunPythonScript` and press Enter. Paste the full path of `plot_twist.py` in quotes and press Enter.
   Or: type `_ScriptEditor`, open the file, and click Run.
4. Pick a tool on the command line, then click plots in the view.

## Controls

All controls are command-line options. Click an option or type its underlined letter.

| Option | What it does |
|---|---|
| `Tool` | Street (10), Housing (20), Shops (30), Civic (150), Park (25), Clear (5). The number is the cost per plot. |
| `Brush` | Plot: one click paints one plot. Area: the first click sets a corner, the second click paints the rectangle. |
| `Clock` | Run or Pause. One game month passes every 1.2 seconds. |
| `Speed` | Normal or Fast (a month every 0.35 seconds). |
| `Restart` | A new site and a new budget. |
| Enter | Pause or run the clock. |
| Esc | Exit the game. |

The panel at the top left shows the month, the budget and the cash flow per month, residents, jobs, happiness and the site FAR. Point at a plot to see its floors, its FAR, and what it is missing.

### The zoning code

- A plot grows only when it is next to a street that connects to the site edge. A street island serves no one.
- Housing: 5 m setback on every side, 1, 2, 4 or 6 floors (FAR up to 2.67).
- Shops + offices: 3 m setback, 1, 3, 6 or 10 floors (FAR up to 6.4).
- Civic (school, library, clinic): 6 m setback, 2 floors. It serves plots up to 4 plots away (walking along the grid), if it has street access itself. Upkeep 12 per month.
- Park: serves plots up to 3 plots away. Upkeep 2 per month.
- A housing plot wants one density level for street access, one for civic reach, one for park reach and one when the market needs housing (jobs bring residents). Shops want one for access, one for civic reach, one when the market needs shops (residents bring shops), and one for housing within 3 plots.
- The city grants 6 building permits per month: 6 plots go up (or down) one level each month.
- Taxes: 0.2 per resident and 0.15 per job per month. Streets cost 1 per plot per month.
- Happiness: a resident with civic and park reach scores 100, with one of the two 60, with neither 25.

### Goal

2,000 residents, 70% happiness and no debt, before month 240. You lose if the debt passes 500 or the deadline passes. A winning city gets its certificate of occupancy.

## Exit

Press **Esc**. The game also ends if the point pick is cancelled in any other way. The view comes back as it was.

## Self-playing demo

Claude can run a short demo through the rhino-mcp tool `run_python` (`/am-rhino-city demo`). The command file `commands/am-rhino-city.md` has the exact script. It runs the game file with these inputs:

```
INPUTS = {"demo_seconds": 8, "capture": "C:/temp/plot-twist.png"}
```

A planner builds the city by itself, one game month every 0.05 seconds (`"month_seconds"` changes this). The script prints one line that starts with `AM_RESULT ` with the month, the round state, residents, happiness, budget, the measured frame rate, and the document "modified" flag and object count before and after.

## Tested / Not tested

- Pure game logic: `py -3 -m pytest -q tests` in this folder, 21 tests (costs, street network, access, civic and park reach, setback FAR numbers, permits per month, decline, taxes, happiness, win and loss, the planner). Three deliberate rule breaks (no access check, no debt check, no decline) each made the tests fail.
- `py -3 game/plot_twist.py` outside Rhino runs the planner headless: it wins in month 36 with about 2,040 residents and 91% happiness. Its budget dips to about -160 before the taxes catch up.

Not tested yet:

- Nothing in this mod has run inside Rhino. The Rhino part (display conduit, axonometric camera, point pick with options, the clock timer, the HUD text, Esc restoring the view, and the demo) has not been run in Rhino 8. The display-event and view-restore code follows the pattern that `am-rhino-fps` verified in Rhino 8, but that does not prove this file. Please test it in an empty file first and report what you see.
- CI does not run the tests in this folder (`scripts/run-python-tests.ps1` reads only `skills/*/tests`).

## Files

- `game/plot_twist.py`: the game. The game logic at the top has no Rhino imports. The Rhino part is at the bottom.
- `tests/test_plot_twist.py`: tests of the game logic.
- `commands/am-rhino-city.md`: the `/am-rhino-city` command.

## Naming

The folder name is `am-rhino-<name>`, so a Revit game can sit next to it as `mods/am-revit-<name>` under the same rules. The game title, Plot Twist, is original to this mod.

## Credit

An original game in the city-building genre. No code, names, rules text, look, sounds or art come from any commercial city-building game. The colors follow the common planning land-use convention (housing yellow, commercial red, civic blue, parks green).
