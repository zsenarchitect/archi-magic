# Draw a plan picture before you change the model

Use this page when the user must see a plan before a change in Rhino or Revit. Examples: the selected facade bays, a room layout, or the new position of doors or tags. The picture is drawn on this computer, outside Rhino and Revit. It changes no model.

The picture adds to the preview table. It does not replace the table, the confirm step or the approval in the host application.

## The package

The picture uses `matplotlib`, a Python drawing package. It is optional. A new Python does not have it.

1. Check it: `py -3 -c "import matplotlib; print(matplotlib.__version__)"`.
2. If it is missing, ask the user before you install it. After a yes, run `py -3 -m pip install --user -r "<skill dir>\requirements-plan-picture.txt"`. It needs no admin rights. It needs Python 3.11 or later.
3. If the user says no, or the install fails, write the plan as an SVG file with the Python standard library. Say which way you used.

Rules:

- Do not import `matplotlib` in a script that runs inside Revit or Rhino. Read the geometry in the host, save it as JSON, then draw it in a terminal.
- Run the drawing script without `-I` and `-s`. These flags hide the packages that `pip install --user` puts in place.
- If the recipe has its own drawing preview, use that one.

## Draw the plan

- Show the context in gray and the changed items in a strong color. Put the id or the mark next to each changed item when there is room.
- Use the same scale on both axes (`set_aspect("equal")`). If not, the plan is distorted.
- Write the units and the source on the picture: the model name, the level or layer, and the time of the read.
- Draw from the current read. A picture from an old read can show a condition that is not in the model.
- Save a PNG in the work folder. Do not put it in the plugin folder or in a repository.
- When you read the PNG, the picture goes to the AI provider. Tell the user before the first picture.

```python
import json, sys
import matplotlib
matplotlib.use("Agg")  # save a file, open no window
import matplotlib.pyplot as plt

# plan.json: {"title": "...", "units": "ft", "context": [[[x, y], ...]], "items": [{"id": "...", "points": [[x, y], ...]}]}
data = json.load(open(sys.argv[1], encoding="utf-8"))
fig, ax = plt.subplots(figsize=(11, 8.5))
for line in data["context"]:
    ax.plot([p[0] for p in line], [p[1] for p in line], color="0.6", linewidth=1)
for item in data["items"]:
    xs, ys = [p[0] for p in item["points"]], [p[1] for p in item["points"]]
    ax.plot(xs, ys, color="crimson", linewidth=2.5, marker="o", markersize=3)
    ax.annotate(str(item["id"]), (sum(xs) / len(xs), sum(ys) / len(ys)), fontsize=7)
ax.set_aspect("equal")
ax.set_xlabel(data["units"])
ax.set_ylabel(data["units"])
ax.set_title(data["title"])
fig.savefig(sys.argv[2], dpi=150, bbox_inches="tight")
```

Run it as `py -3 draw_plan.py plan.json plan.png`. Repeat the first point at the end of a closed outline. The script is a start: change it when the items need more, for example a target curve or arrows for the moves.
