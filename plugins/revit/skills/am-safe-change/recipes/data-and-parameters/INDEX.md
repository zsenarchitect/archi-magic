# Pack: data and parameters

Recipes that write parameter values or delete unused model data. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [parameter-copy](parameter-copy.md) | Copy, combine or set instance parameter values. | `parameter_copy.py`, `parameter_copy_preview.py` | No live status in the recipe. |
| [instance-flag](instance-flag.md) | Write a short dated flag to the instances that fail a check. | `read_instance_flag.py`, `apply_instance_flag.py` | No live status in the recipe. |
| [door-sill](door-sill.md) | Write the transition detail reference to empty door sills. | `apply_door_sill.py`, `door_threshold_plan.py` (am-modeling-helpers) | Not verified live. Tested with a fake Revit only. |
| [purge-unused-types](purge-unused-types.md) | Delete named types and their materials. Delete unused views, templates and filters. | `read_type_usage.py`, `apply_purge.py`, `apply_cleanup.py` | Not run in Revit. |
| [warning-repair](warning-repair.md) | Repair reviewed warning pairs, such as duplicate furniture. | `warning_repair.py`, `warning_repair_preview.py` | Verified live (Revit 2026), template copy: duplicate furniture and coincident room separators, read, dry run, apply, verify. Not run: worksharing. |
| [mep-system-assign](mep-system-assign.md) | Assign a system type to open, isolated ducts and pipes. | `read_mep_system_types.py`, `mep_system_type_preview.py`, `apply_mep_system_type.py` | Not verified live. Tested with a fake Revit only. |
