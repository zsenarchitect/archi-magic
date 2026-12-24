# Recipe: assign an MEP system type to open runs

Example request: "Put these unassigned ducts on the supply air system type."

MEP means mechanical, electrical and plumbing. A *system type* is the Revit type such as Supply Air. A *run* is one duct or pipe. This recipe comes from issue #186.

**Status: not verified in live Revit.** Tested with a fake Revit only. Use a detached copy or a disposable project for the first run.

## What a script can change safely

| Request | Route |
|---|---|
| System type of an open, isolated rigid duct or pipe (no connector has a connection) | This recipe. |
| System type of a connected duct or pipe | Do not use a script. In Revit, select the run and change **System Type** in **Properties**. Then do the read step again. |
| Add equipment or terminals to a system | Do not use this recipe. In Revit, select the element, click **Duct System** or **Pipe System** (**Add to System** for an existing one). |
| Name of one system | Make the [system name preview](../../../am-issue-board/references/mep-qa.md). Revit rename by script is not qualified, so the user types the name in Revit. |
| Blank text parameter on many instances | The text-fill preview in the same reference. |

Why a connected run is out of scope:

- [`Duct.SetSystemType`](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/a2a9376f-2dae-cc06-6066-c7b8a7789788.htm) and [`Pipe.SetSystemType`](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/dd13a0f2-4820-a6f2-3b8e-56c8d980060f.htm) set the type. If the run has no system, Revit makes one.
- A [user report on the Revit API forum](https://forums.autodesk.com/t5/revit-api-forum/is-there-a-way-to-change-system-type-of-a-duct-using-the-api/m-p/10635835) says the call has no effect on a connected duct, because the network controls its type. This is a user report, not Autodesk documentation.
- [`MEPSystem.Add`](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/f40dba23-b703-6a37-0e09-7dfcd2eb1955.htm) takes connectors, and it refuses a connector that is already in use or of another system type. It is not a bulk reassignment of runs.

## Files

Paths are relative to the am-safe-change skill folder.

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_mep_system_types.py` | Revit, `run_query` |
| 4 Compute | `scripts/mep_system_type_preview.py` | Terminal |
| 7 Execute | `scripts/apply_mep_system_type.py` | Revit, `run_modify` (dry run, then real) |
| 8 Verify | `scripts/read_values_by_id.py`, then `scripts/verify_commit.py` | Revit, then terminal |

## Steps

Follow the 8 steps in [SKILL.md](../../SKILL.md).

1. **Read.** Load `scripts/read_mep_system_types.py` with `run_query` and `workspace` = the `scripts` folder. Give `inputs: {"element_ids": [...]}`, or `{}` for all ducts and pipes. The script stops above 500 runs. Save the result as `read.json`.

   ```python
   p = r"<skill dir>\scripts\read_mep_system_types.py"
   with open(p) as f:
       src = f.read()
   exec(compile(src, p, "exec"), globals())
   ```

2. **Clarify.** Ask the user which system type to use. Show the names from `system_types`. Do not guess it from a run name.
3. **Compute.** `python scripts/mep_system_type_preview.py --read read.json --system-type "<name or id>" --out preview.json`. Show the skipped runs with their reasons. Then do the ownership check of step 4 of the skill.
4. **Execute.** Run `scripts/apply_mep_system_type.py` with `run_modify`, `dry_run: true`, the same loader, `workspace` = the `scripts` folder and `inputs: {"preview_path": "<full path to preview.json>"}`. Read the change list. Then run it for real. The user clicks Keep or Discard.
5. **Verify.** `scripts/read_values_by_id.py` with `inputs: {"preview_path": "<preview.json>"}`, then `python scripts/verify_commit.py --preview preview.json --reread reread.json --run run.json`. The parameter name `System Type` is the English name. In another Revit language, read the runs again with step 1 and compare `system_type`.
6. Tell the user the new system names (**System Browser**, key F9).

The apply script rolls all runs back when one run fails, when Revit adds anything but one duct or piping system for each run, or when Revit deletes anything but a previous system. It opens no live routing or offset change.
