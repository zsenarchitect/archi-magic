# Cloud2BIM and the plan

## What Cloud2BIM is

Cloud2BIM converts a building point cloud to IFC4. It segments
walls and slabs, detects door and window openings, and partitions
rooms. Non-orthogonal geometry is supported. The output writer
uses IfcOpenShell.

- Repository: https://github.com/VaclavNezerka/Cloud2BIM
- License: MIT (checked 2026-12-17; some directory sites mislabel
  it GPL-3.0, the repository LICENSE file governs).
- Version seen: v1.03, last push 2026-08-10.
- Paper: Zbirovsky and Nezerka, Automation in Construction 177
  (2025) 106303, doi:10.1016/j.autcon.2025.106303. Cite it when
  the user publishes results.
- It is the research version. A commercial successor,
  Cloud2BIM-AI by Constriq, is actively developed. This skill
  wraps only the open-source script and bundles none of it.

## Install shape

```text
git clone https://github.com/VaclavNezerka/Cloud2BIM.git
cd Cloud2BIM
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   (Windows)
.venv/bin/pip install -r requirements.txt       (macOS / Linux)
```

The dependency list is heavy and pinned (Open3D, pye57, OpenCV,
scikit-image, IfcOpenShell, pywin32 on Windows). Keep it in its
own environment. Pass that Python with `--python` on run.

## Call shape

The README documents one call shape, run in the checkout:

```text
python cloud2entities.py config.yaml
```

The config path is the only argument. With no argument the script
reads `config.yaml` in the checkout. This wrapper always passes
an explicit generated config and never edits the shipped one.

## Config keys the wrapper writes

| Key | Source |
|---|---|
| `e57_input`, `e57_files`, `xyz_files` | plan inputs, one kind |
| `dilute`, `dilution_factor` | plan, default off / 10 |
| `exterior_scan` | plan, default off |
| `pc_resolution`, `grid_coefficient` | tuning, defaults 0.002 / 5 |
| `bfs_thickness`, `tfs_thickness` | tuning, defaults 0.3 / 0.4 |
| `min_wall_length`, `min_wall_thickness`, `max_wall_thickness` | tuning, defaults 0.10 / 0.05 / 0.75 |
| `exterior_walls_thickness` | tuning, default 0.3 |
| `output_ifc` | plan, must be a new file |
| `ifc_project_*`, `ifc_author_*`, `ifc_building_*` | plan names |
| `ifc_site_latitude`, `ifc_site_longitude`, `ifc_site_elevation` | plan, default 0 |
| `material_for_objects` | plan, default Concrete |

Defaults are the values the shipped `config.yaml` carries
(checked 2026-12-17). Tuning values outside the wrapper bounds
stop the plan. The bounds exist so a typo cannot become a
silent bad run.

## Input quality gate

- `.xyz`: the wrapper counts points, reads the bounding box and
  estimates points per square metre of footprint. A bounding
  box over 1000 units reads as millimetres. Under 0.5 units
  reads as not metres. Under 10000 points warns that wall
  segmentation will probably fail.
- `.e57`: the wrapper checks the ASTM-E57 header and the file
  size only. Point count and density need pye57 in the
  Cloud2BIM environment.
- The cloud must arrive registered, cleaned and in metres.
  Registration and cropping are outside this skill.

## Accuracy boundary

Semantics stop at walls, slabs, doors, windows and rooms. MEP,
stairs, furniture and structural elements are not produced.
Occlusion and scan completeness decide the quality. Every
output needs a human check against the scan, and am-ifc-check
acceptance before anyone trusts the file.

## Not this skill

- Mesh files (STL, OBJ, PLY): a mechanical part mesh to
  parametric CAD is a different route. It does not process
  building scans.
- Photo or video to plan: a different input and a different
  accuracy class.
- Revit import of the IFC: a separate, human-reviewed step.
