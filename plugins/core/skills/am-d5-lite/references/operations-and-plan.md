# Operations, discovery and the plan file

Detail for am-d5-lite. The connector is Beta, so this file states
rules, not operation names. Names come from the help on the user's
computer.

## Discovery (probe)

`d5_lite.py probe` runs the connector help (`--help`, then `help`,
then `-h`) and reads the operation names out of it. Two help shapes
are understood:

- JSON: an object with an `operations` or `commands` list, or a bare
  list. Items are names, or objects with a `name` field.
- A plain command list: one indented operation name per line, then
  its description.

Any other shape reads as zero operations and the probe stops loud.
That stop is correct behavior. Report the help text. Do not guess
names, and do not patch around the stop in the same session.

Each operation is grouped by name keywords:

| Group | Name must hold |
|---|---|
| scene read | `scene` and a read verb (`read`, `get`, `list`, ...) |
| material | `material` |
| light | `light` |
| camera | `camera` |
| environment | `environment`, `env`, `sky`, `sun` or `weather` |
| effect | `effect`, `post` or `filter` |
| render | `render` |
| import | `import` (SketchUp only, not a core group) |

A missing core group stops the probe. The operation set has drifted,
or the connector is the wrong version. An operation in no group is
listed as unknown. A plan may not use it. New Beta surface gets a
skill update first, with tests, before any plan runs it.

The probe also reads the version (`--version`, `version`, `-v`) and
reports it raw. It does not gate on the version number: the
connector version scheme is not confirmed. The D5 Lite version in
the host program is the gate the user checks (SketchUp 1.7.0,
Rhino 1.2.0, Revit 1.2.0, or newer).

## Calling one operation

Default call shape:

```
D5LiteWorkflowCli.exe <operation> --json <arguments as one JSON object>
```

When the help shows a different shape, pass `--invoke-template`.
The template holds `{op}` and `{json}` placeholders:

```
--invoke-template "run {op} {json}"
--invoke-template "{op} --args {json}"
```

Rules:

- A template without `{op}` is refused.
- A step with arguments needs `{json}` in the template.
- Answers must be JSON. A text answer stops the run, unless the
  step sets `allow_text: true` after the help confirms text output.
- One call waits `--timeout` seconds (probe and check: 60, run:
  1800). A timeout stops the run. Read the scene again before a
  retry, because earlier steps may have landed.

## The plan file

Top-level keys: `name`, `host`, `steps`, `expected_files`,
`overwrite_outputs`. Unknown keys are refused.

Step keys: `operation`, `args`, `phase`, `expect`, `allow_text`.

- `phase` is read from the operation name: `render` in the name is a
  render step, a read verb is a read step, all else is a write step.
  A `phase` in the plan must match. A mismatch stops the plan.
- The first step is a read step. When a write or render step exists,
  a read step follows the last one.
- `expect` sits on a read step only. Keys are dotted paths into the
  returned JSON (`material.wall_roughness`, `lights.0.intensity`).
  Values compare exactly. Copy the shape from a real scene read.
- Import operations need `host: "sketchup"`. The Rhino and Revit
  editions do not change the host model.
- No step may name a `.drs`, `.d5a` or `.d5m` file, in the operation
  or in any argument. Those formats stay closed.
- A render step needs `expected_files`. List every file and every
  channel the render must produce. `min_bytes` defaults to 1; set a
  real floor when a channel can come back near-empty.
- `overwrite_outputs` defaults to false. Existing render files stop
  the run before it starts. Set it true only in a plan the user
  approved with the overwrite named.

## Approval and run

`plan` validates and prints a summary. It runs no operation. Show
that summary to the user. `run --approved` is the record that the
user approved this exact plan. A plan with only read steps needs no
approval flag.

A failed step stops the run at once. Earlier steps may already have
changed the scene. The error says so. Read the scene, compare with
the plan, and make a new plan. Never re-run the same plan blind.

## After the run

- The report holds each step output, the expect checks, before and
  after values, and the file checks with byte counts.
- `verify-files --plan plan.json` re-checks the render files alone.
- Rhino: update the scene and save the .3dm file, or the
  adjustments are lost. SketchUp: save the .skp file. Revit: the
  user saves the model. The skill never saves a host file.
