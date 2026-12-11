---
description: Start Setback, a game in the Rhino 8 viewport (one city, three scales, monsters), or run its self-playing demo.
argument-hint: "[demo]"
---

Help the user play Setback in Rhino 8. Write to the user in short, plain sentences.

The game starts from one Python 3 file: `game/setback.py` in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}/game/setback.py`). It loads its parts from `game/parts/` next to it. If that path does not resolve, find the file with Glob (`**/am-rhino-setback/game/setback.py`). Give the user the full absolute path.

The game adds no objects, deletes nothing and never saves. While it runs, it hides the user's objects in the game view only, and it restores the view camera, projection, display mode, grid and axes when it ends.

## Play (default)

Do not start the interactive game through rhino-mcp: the tool call would wait until the game ends, and the user needs Rhino in front. Tell the user to do this in Rhino 8:

1. Click in the viewport to play in (a large Perspective view works best).
2. Type `_-RunPythonScript`, press Enter, paste the full path in quotes, and press Enter. Or open the file in `_ScriptEditor` and click Run.
3. Follow the prompts on the command line.

Esc exits. The controls are in this mod's README.

## Demo (argument `demo`)

Only when the user asks for the demo, and only when the rhino-mcp tools work. Call `get_context` first. If the document has objects, ask before you use that Rhino. Call `run_python` with this script (put in the real paths):

```
p = r"<full path>/setback.py"
with open(p, "r") as f:
    src = f.read()
ns = {"__name__": "__main__", "__file__": p, "__rhino_doc__": __rhino_doc__,
      "INPUTS": {"demo_seconds": 30, "capture": r"<scratch folder>/setback.png"}}
exec(compile(src, p, "exec"), ns)
```

The game plays itself for 30 seconds and prints one line that starts with `AM_RESULT `. Parse the JSON after it. Report the result fields, and `doc_modified_before` / `doc_modified_after` and `doc_objects_before` / `doc_objects_after`. Show the captured picture.
