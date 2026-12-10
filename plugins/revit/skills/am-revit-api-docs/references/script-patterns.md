## Script patterns (issues #251, #255)

These patterns come from field sessions. Each one cost at least one retry.

### Read a name in both engines

`DB.Element.Name.GetValue` works only on IronPython, and failed there on a floor type. `.Name` fails on some IronPython types. This helper works on IronPython 2.7 and CPython 3. It reads the type name parameter first.

```python
def element_name(e):
    """Name of a type or an element. IronPython 2.7 and CPython 3."""
    p = e.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    if p is not None and p.AsString():
        return p.AsString()
    try:
        return e.Name
    except AttributeError:
        pass
    for getter in ("GetValue", "__get__"):
        try:
            return getattr(DB.Element.Name, getter)(e)
        except AttributeError:
            pass
    return None
```

A name write for CPython is not verified here. On IronPython, write with `DB.Element.Name.SetValue(t, name)`.

### Find the failing line

In field sessions, a `run_query` traceback named line 1 (`from pyrevit.api import DB` or `import System`). The real error was in a loop body or a lambda further down. Do not debug line 1.

The cause, from the pyRevit 7.0.0 runner source (`pyrevitlib/pyrevit/agent/_runner.py`): the runner changes every bare `except:` and every `except BaseException:` in the script to `except Exception:`, so that the script cannot catch the timeout. To do this, it compiles a changed syntax tree. IronPython reports every line of code compiled that way as line 1. A script with no such handler is compiled from its text and keeps its line numbers.

- In `run_query` and `run_modify` scripts, write `except Exception:` (or a narrower class). Never write a bare `except:` or `except BaseException:`.
- The runner changes only the `script` text. A file or a module that the script loads (see "One script for the dry run and the apply") is not changed. A bare `except:` there can catch the timeout. Use `except Exception:` there too.

If the traceback still does not show the real line, mark the steps yourself:

```python
phase = doc.Phases[doc.Phases.Size - 1]
step = "start"
try:
    step = "collect doors"
    doors = list(DB.FilteredElementCollector(doc)
                 .OfCategory(DB.BuiltInCategory.OST_Doors)
                 .WhereElementIsNotElementType())
    rooms = {}
    for d in doors:
        step = "read the room of door {0}".format(int(d.Id.Value))
        room = d.get_ToRoom(phase)
        rooms[str(int(d.Id.Value))] = room.Number if room is not None else None
    result = {"doors": len(doors), "rooms": rooms}
except Exception as ex:
    raise Exception("Failed at step '{0}': {1}".format(step, ex))
```

- The error text now names the step and the element id.
- Always raise the error again. In `run_modify`, an error that you catch and do not raise again lets Revit keep a part of the change.
- The runtime hint can also point the wrong way. Compare the error text with the "Most frequent script failures" tables in SKILL.md first.

### Committed with an error

`run_modify` can return `status: ok` and `decision: committed` while `failures` has an entry with severity `Error`. Field example: "You now own the element, but your file is out of date. You must Reload Latest before editing the element." It is not known if that edit reached the central model.

- Read `failures` after every apply, not only `status` and `decision`.
- For an `Error` entry, do not report success. Read the changed elements again with `run_query`. Tell the user the error text and what the new read shows.
- For the "out of date" error, tell the user to click **Collaborate > Reload Latest**. Read the model again before the next change.

### One script for the dry run and the apply

The dry run and the apply must run the same code. If the apply script differs from the dry-run script, the dry run proves nothing.

- Keep the script in one file in the work folder. Run the file through the short loader below for the dry run and for the apply. Do not read or retype it.
- Do not edit the file between the two runs. If you edit it, run the dry run again.
- For a long script, pass a short loader as `script` and the file path in `inputs`. The `with` block closes the file, so a later `git pull` can replace it:
  ```python
  import io
  path = inputs["script_file"]
  with io.open(path, encoding="utf-8") as f:
      src = f.read()
  exec(compile(src, path, "exec"), globals())
  ```
  The loaded script uses the same `doc`, `inputs` and `result` names as an inline script.
- Some pyRevit builds list a `workspace` input on `run_query` and `run_modify`: a folder that is on `sys.path` for the run, with modules imported fresh every run. Check the tool schema. If it is there, put the code in a module in that folder. Then the `script` is one import and one call, the same for both runs.

### Guard on the target view id, not the active view

A stale-state guard checks that the model is still as the dry run saw it. Do not compare the target view with `doc.ActiveView`. When the user clicks in the Project Browser, the active "view" is the Project Browser, and the guard stops a correct run. Store the target view id and name in the read step. In the apply script, get the view by its id:

```python
import System
view = doc.GetElement(DB.ElementId(System.Int64(int(inputs["view_id"]))))
if view is None or element_name(view) != inputs["view_name"]:
    raise Exception("The target view changed. Read the model again.")
```
