# Presets, material keywords and texture paths

Detail for `am-enscape-prep`. The pure script is
`scripts/enscape_prep.py`. It never starts Enscape.

## Material name keywords

Enscape changes how a material renders when the material name
holds a keyword. This is an old mechanism, and it still works.
A name is therefore a render setting, not just a label.

| Keyword in the name | Render effect to confirm |
|---|---|
| `Water` | The surface renders as water. |
| `Grass` | The surface renders as grass. |
| `Emissive` | The surface renders as a light source. |
| `Glass` | The surface renders as glass. |
| `Chrome` | The surface renders as polished chrome metal. |

Rules for the audit:

- The script checks these five documented example keywords.
  The vendor list may hold more words.
  Check the vendor material documentation for the full list.
- A keyword as its own word is a warning.
  Example: `Pool Water` holds the word `Water`.
- A keyword inside a longer word is also a warning.
  Example: `Waterfall Stone` holds `Water` inside a word.
  The script cannot prove how Enscape treats that name.
  Confirm the result in Enscape by eye.
- A warning is not an error. The effect may be wanted.
  Ask the user. Do not rename a material without approval.
- Renames in Revit go through `am-safe-change`.
  A rename can break schedules, tags and office standards.

Enscape-only material settings have no official script path.
Examples: grass height, displacement and emissive strength.
Host material fields are different. A host script can change
host fields, for example a texture path or a roughness value.
Do not claim that a host field change sets an Enscape-only value.

Revit note: a native Revit material must first become a generic
material before the Enscape Material Editor can edit it.
That step is a host model change. Use `am-safe-change` approval.
Material packages (`.matpkg`) move by hand in the user interface.
This skill does not read or write `.matpkg` files.

## Texture paths

An imported texture image is not stored in the project file.
The project holds a path. The image file sits in a folder.
So a model can look right on one computer and wrong on another.

Common faults:

- The path points to a folder that only one computer has.
- The path points into a temp folder. Temp files get deleted.
  This fault is known on the Rhino side in particular.
- The shared texture folder moved, or its drive letter changed.
- Each computer has a different texture search path setting.

Audit rules in the script:

- An empty texture path is a fail.
- A path that does not resolve on this computer is a fail.
  Relative paths resolve against the working folder first,
  then against each `--texture-root` folder you give.
- A path with a `temp` or `tmp` folder segment is a warning.
- The audit checks this computer only.
  A pass here does not prove a pass on a render computer.
  Run the audit on each computer that will render, or keep all
  textures in one shared folder with one agreed path.

Fix paths through `am-safe-change` in Revit.
In Rhino, show the plan and keep a file copy first.
After a fix, export the material list again and re-run the audit.

## Settings Preset JSON files

A Settings Preset is a saved set of Enscape visual settings.
Examples: sun, atmosphere and exposure settings.
A preset can link to a saved view.
In Batch Render, a linked preset overrides the global settings
for that view. A view with no link uses the global settings.

Where presets live:

- By default, presets sit inside the host project file.
- A preset can also save to an external `.json` file.
- An external file can be imported into another project.
- Old `.xml` presets predate the current format.
  Do not edit an `.xml` preset with this skill.

The hard limit:

- The preset JSON schema has no official documentation.
  Schema means: the list of keys and what each key means.
- A real exported sample is the only safe reference.
- Use a sample from the same Enscape version as the target.
- A version upgrade can change the format.
  The old move from `.xml` to `.json` is the warning example.
- Export a fresh sample after each Enscape upgrade.
  Compare it with the old sample before you reuse old presets.

What the script does, and does not do:

- `preset-validate` checks structure only.
  One JSON object at the top. Not empty. No duplicate keys.
  Absolute paths inside values are warnings, because they break
  on another computer.
  A pass does not prove that Enscape accepts the file.
- `preset-compare` lists added, removed and changed leaf values.
  A leaf value is one end value, not a group of values.
  Use it to see what an upgrade or a hand edit changed.
- `preset-make` starts from a real sample file.
  It changes leaf values that the sample already has.
  It refuses a key path that the sample does not have.
  It refuses to change a group of values in one step.
  It keeps the value type from the sample:
  true or false stays true or false, a number stays a number.
  It writes a new file only. It never overwrites.
- `preset-distribute` copies one checked preset file
  into each target folder you name.
  Target folders must exist first.
  If the file is already there, nothing is copied.

Key paths use dots, for example `group.key`.
A key that itself holds a dot cannot be named this way.
Edit such a preset by hand in Enscape instead.

Safe preset workflow:

1. In Enscape, set the visual settings by hand.
2. Save the preset as a file. This file is the sample.
3. Validate the sample. Keep it as the version reference.
4. Make variants with `preset-make`, from the sample.
5. Distribute variants with `preset-distribute`.
6. Import one variant in Enscape. Confirm settings by eye.
7. Link presets to views in Enscape, by hand.
   No official script path sets a view-to-preset link.
8. Record which preset each view uses in the views inventory.
   The checklist then flags a mixed link pattern.
