# am-rhino-buildlings (mod): Buildlings

Buildlings is a small creature-collector game. It runs inside Rhino 8.

You walk a site plan. Creatures live in the unbuilt lots. Each creature is a building element drawn as a wireframe: a cantilever beast, a brick golem, a curtain-wall sprite and more. Wear a creature down, then commission it into your portfolio. When your portfolio holds three creatures, challenge the rival studio, Atelier Plumb.

This mod is a game, not a work tool. It is one Python 3 script that you run in Rhino. The plugin part only adds the `/am-rhino-buildlings` command, which tells Claude how to start it. The mod does not change Claude Code panes.

## What it does to your file

- It adds no objects, deletes nothing and never saves.
- It draws one panel through Rhino display events (a "display conduit": code that draws extra things in a view without making objects). The panel sits in the middle of the active view.
- It does not move the camera or change the display mode.
- Python 3 and Grasshopper: after you start this script with `_-RunPythonScript`, Grasshopper Python 3 components without an `out` output can print to the Rhino command line until Rhino restarts (mcneel/RhinoAI#142). Keep the `out` output on those components. See "Python 3 output in Grasshopper" in `skills/am-rhino-setup/references/rhino-gotchas.md`.
- When it ends, it switches the drawing off. A new run first removes a panel that a crash left behind.

## Install

Option 1, through Claude Code:

```
/plugin install am-rhino-buildlings@archi-magic
```

Then type `/am-rhino-buildlings`. Claude gives you the path of the game file and the steps below.

Option 2, without Claude: download `game/buildlings.py` from this folder.

## Start

1. Open Rhino 8. Use a new, empty file if you can. The game does not change your file, but an empty file is the safest place to play.
2. Type `_-RunPythonScript` and press Enter. Paste the full path of `buildlings.py` in quotes and press Enter.
   Or: type `_ScriptEditor`, open the file, and click Run.
3. The game panel opens in the middle of the active view. The choices are options on the Rhino command line.

## Controls

Click an option on the Rhino command line, or type its name and press Enter.

| Screen | Options |
|---|---|
| Starter | `Glulamb`, `Brickard` or `Glazelle` |
| Site walk | `North`, `South`, `East`, `West` |
| Battle | the two moves of your creature, `Commission`, `Swap`, `Leave` |
| Portfolio full | `Drop<Name>` to replace a creature, or `LetGo` |
| Finish | `PlayAgain` |

- Hatched lots: you can meet a wild creature there.
- `O` is the site office. Step on it to rest all creatures and top up your permits.
- The double square is the rival studio. It lets you in only with three creatures.
- `Commission` uses one permit. The chance is better when the wild creature has less HP.
- When all your creatures are tired, you go back to the site office.

Rules:

- Five materials make one ring. Each material beats the next one: steel > timber > masonry > glass > concrete > steel. Steel saws through timber. Roots split masonry joints. A loose brick breaks glass. Solar gain cracks a curing slab. Concrete encases steel.
- A hit on the material that yours beats does 1.5 times the damage ("Overloaded"). A hit the other way does 0.67 times the damage.
- There are three kinds of move: a hit, a brace (more defence, up to 3 steps) and a repair (35 % of max HP back).
- Nine creatures: Cantilevix and Trussel (steel), Glulamb and Joistle (timber), Brickard and Voussy (masonry), Glazelle (glass), Slabbit and Domeling (concrete).

## Exit

Press **Esc**, or pick `Quit`. The panel goes away at once. The game switches its drawing off on exit, also after an error.

## Self-playing demo

The interactive game waits for the command line, so an automation call (such as the rhino-mcp tool `run_python`) must not call `run()`: that call would block. Run the self-test instead:

```python
import scriptcontext as sc
sc.doc = __rhino_doc__                      # in rhino-mcp run_python
ns = {"__name__": "buildlings_test"}
with open(r"<path>\buildlings.py") as f:
    exec(compile(f.read(), "buildlings.py", "exec"), ns)
print("AM_RESULT", ns["rhino_selftest"](7, "battle", r"<scratch folder>\buildlings.png"))
```

`rhino_selftest` plays one full game by itself, draws one screen (`"title"`, `"map"` or `"battle"`), saves it to the `.png` path you give, and then switches the drawing off. Nothing stays running after it returns. It returns whether the self-play beat the rival, how many creatures it commissioned, its final portfolio and the picture path.

## Tested / Not tested

Tested:

- Pure game logic: `py -3 -m pytest -q tests` in this folder, 30 tests (material ring, damage, brace, commission chance, walls, rival gate, full portfolio, defeat, 12 self-played games).
- Rhino 8 on Windows, self-test through rhino-mcp `run_python` in an empty file that rhino-mcp started for the test. The title, site-walk and battle screens drew as expected (checked in viewport captures). A self-played game beat the rival. The object count stayed 0 and the "modified" flag stayed off. After `rhino_cleanup` no panel stayed. That run used the older self-test, which left the screen drawn until `rhino_cleanup`. The current self-test, which saves the picture and switches the drawing off by itself, is not yet tested in Rhino.

Not tested yet:

- Start with `_-RunPythonScript` or ScriptEditor > Run (and the `#! python3` first line).
- The interactive loop: command-line options, Esc, and the clean exit inside `run()`. Please play it in an empty file and report what you see.
- The title screen after a small text-position fix (no new capture).
- CI does not run the tests in this folder (`scripts/run-python-tests.ps1` reads only `skills/*/tests`).

Known limit: two creatures of the same species give two options with the same name in Swap and Portfolio full. Click the option you want; typing the name is not clear.

## Files

- `game/buildlings.py`: the game. Part 1 at the top has no Rhino imports: creatures, moves, the material ring, battle rules, the site plan and the wireframe shapes. Part 2 at the bottom is the Rhino 8 part: the conduit and the command-line options.
- `tests/test_core.py`: tests of Part 1.
- `commands/am-rhino-buildlings.md`: the `/am-rhino-buildlings` command.

## Naming

The folder name is `am-rhino-<name>`, so a Revit game can sit next to it as `mods/am-revit-<name>` under the same rules. A Revit version of this game would be `mods/am-revit-buildlings`. It can copy Part 1 of `buildlings.py` as it is and add only a Revit front end (for example a pyRevit form for the menus and a `DirectContext3D` server for the drawing). Part 1 was not tested under IronPython 2.7; at least `random.choices` is Python 3 only.

The panel follows `design/DESIGN-SYSTEM.md`: paper and ink only, 1 px hairlines, square corners, monospace type, one solid dot (you, on the site plan). Materials are told apart by name, tag (`STL`, `TMB`, `MAS`, `GLS`, `CON`) and shape, not by colour. A colour version would need a maintainer decision.

## Credit

The genre (walk, meet creatures, collect a team, battle a rival) is inspired by creature-collector games in general. No code, names, creatures, moves, maps, art, music or text come from any commercial game. The game name, every creature, name, move, the material ring, the rules, the site plan, the wireframe art and the panel are original to this mod. All drawing is made in code. There is no sound.
