# Typical-Room Spatial Solver for Revit (pyRevit) — design spec

- Date: 2026-12-09 (decisions locked 2026-12-10)
- Status: DESIGN ONLY. No implementation code. A 4-lens review (see "Review gate") must pass before any code.
- Pilot: one private healthcare project model (Project A). Project-specific config stays in a private repository.
- This is the public, desensitized copy. The core solver (schema, geometry, reconciler) is meant to live here later
  as an archi-magic capability; project config and buttons stay private.

## 1. What changes and why

Hospital floors repeat typical rooms (exam, patient, office) with small variations: mirrored layouts, column
bump-outs, bay width changes, swapped equipment packages. Model Groups break when mirrored with hosted
elements and fail with irregular bays. Links cannot carry the variations.

The solver separates design intent from native BIM:

1. **Room Rig** — a loadable Mass family the designer places and flexes. It carries wall-face planes and
   nested shared locator families (door markers, furniture and equipment locators). It has no native walls or doors.
2. **Solver** — reads a rig and its target Room, matches rig intent to existing native elements within tolerance,
   and produces a plan: modify in place, place missing, flag conflicts. It never recreates an element that it can modify.
3. **Apply** — runs an approved plan inside Revit transactions. Keep/Discard in Revit is the final approval.

Why modify-over-recreate: MEP hosts outlets, med gas and nurse call on architectural walls. A new wall ElementId
orphans those hosted elements.

## 2. Module boundaries

| Layer | Path (proposed) | Runtime | Rule |
|---|---|---|---|
| `core/schema` | `<toolkit>/spatial_solver/core/` | Py2.7 + Py3 common subset | Plain dicts/tuples. No `Autodesk`, no `pyrevit`, no project names. |
| `core/geometry` | same | Py2.7 + Py3 | Hand-written vector math: plane match, projection, frame transforms. No numpy. |
| `core/reconcile` | same | Py2.7 + Py3 | Pure diff of RoomRig vs RealRoomState → Plan (list of ops with score + reason). Deterministic. |
| `adapter_revit` | `<toolkit>/spatial_solver/revit/` | IronPython 2.7.12 | Only layer that imports `Autodesk.Revit.DB`. Reads model → state JSON; applies an approved Plan. |
| `project config` | private project repo, `config.json` | data | Rig family names, wall-type ranking table, type maps, tolerances, parameter names. |
| `button` | same pushbutton | IronPython | UI: pick rooms, show preview, export JSON, apply after confirm. |

The `core` package has zero project-specific code. It moves between toolkits by copy, with its tests.
`core` is unit-tested in CPython (CI) and must also import under IronPython 2.7 (syntax check).

### Data contracts (JSON, versioned `schema_version`)

- `RoomRig`: rig UniqueId, family/type, transform (origin, basis X/Y/Z, `mirrored` = det<0), wall intents
  (plane point + normal + required wall type + slot id), door locators (slot id, point, hand/facing vectors, type),
  furniture/equipment locators (slot id, local point, rotation, type, wall-snap flag, clearance box).
- `RealRoomState`: Room UniqueId, phase, level, merged boundary segments (curve, host UniqueId, kind:
  wall | separation line | link | other), walls (UniqueId, type, location line, width, key ref, checkout status),
  hosted doors (UniqueId, host, point, hand/facing), furniture/equipment (UniqueId, type, point, rotation),
  claim tags.
- `Plan`: ordered ops `{op: modify_type | move | flip | place | flag, target, from, to, score, reason}` and
  a `state_hash` per target, used by apply to refuse a stale plan.

### Identity and state

- Durable key = `UniqueId`, stored in ExtensibleStorage (one fixed schema GUID, a fixed vendor id).
  Never store int ElementIds. Fields: `Driven_By_Rig_UniqueId`, `Rig_Slot_ID`, `Solver_Version`, `Claimed_At`.
- Rig-to-Room link (decision 2): **hybrid**. Use the Room UniqueId stored on the rig. If that Room is gone
  (team redraws rooms often), re-bind to the Room that holds the rig origin; mark the room "re-bound" in the report;
  change the model only after the user confirms.
- Orphans: claimed elements whose rig or slot no longer exists are listed, never deleted automatically in MVP.

## 3. Locked decisions (2026-12-10)

| # | Area | Decision |
|---|---|---|
| 1 | Environment | Core in Py2.7/Py3 common subset; adapter in IronPython 2.7.12 (pyRevit 7.1, Revit 2026). |
| 2 | Rig link | Hybrid: stored Room UniqueId first, geometric containment of rig origin as fallback, flagged. |
| 3 | Shared partitions | Stricter rig wins. Stricter = higher rank in the wall-type ranking table in project config. Type not in table → flag, no change. |
| 4 | Tolerance | Strict: 25 mm distance, 1° angle (normal dot ≥ cos 1°). Above → flag, no change. Values in project config. |
| 5 | Agentic scope | MVP = deterministic button + JSON plan export. No Routes/MCP yet. JSON schema fixed now for later agent use. |
| 6 | Spec home | Full spec in a private repository; this desensitized copy in archi-magic `docs/plans/`. |

## 4. Revit API edge cases and guards

API members checked with `lookup_revit_api` on Revit 2026 (2026-12-10).

1. **Mirrored instances and transforms.** `FamilyInstance.Mirrored` and `GetTransform()` determinant < 0 mark
   a mirrored rig. Guard: build the rig local frame from the transform and flip local X when det<0 before mapping
   locators. Never mirror native elements with `ElementTransformUtils.MirrorElements(doc, ids, plane, mirrorCopies)`.
   Doors use `flipHand()` / `flipFacing()`; walls use `Wall.Flip()` only when the core side must swap.
2. **Boundary segments vs wall location lines; joins.** `BoundarySegment.GetCurve()`, `.ElementId`,
   `.LinkElementId`, under `SpatialElementBoundaryOptions.SpatialElementBoundaryLocation`. Segments split at every
   join and can be separation lines, columns or linked walls. Guard: read with location = Finish; merge collinear
   segments per host; convert rig face to the wall location line through `WALL_KEY_REF_PARAM` and type width;
   flag separation lines and link segments; never edit wall joins in MVP.
3. **Doors: host change, HandFlipped, FacingFlipped.** A door cannot change host in place; a new host means a new
   instance and a new ElementId. Guard: rig door that projects onto another wall → flag, no auto-recreate. Same host →
   move along the wall curve (`Curve.Project`), then compare `HandOrientation` / `FacingOrientation` with the rig and
   call `flipHand()` / `flipFacing()`.
4. **Mass in-place vs loadable; nested shared visibility.** In-place masses have no reusable type and no nested
   shared locators → reject. Loadable rig: locators must be nested **shared** families, read through
   `GetSubComponentIds()`. Read geometry with `Options.ComputeReferences=True`, `IncludeNonVisibleObjects=True`,
   DetailLevel Fine, independent of the active view and of "Show Mass".
5. **Workshared ownership.** `WorksharingUtils.GetCheckoutStatus(doc, id, out owner)` for every plan target in the plan
   phase; elements owned by others are skipped and listed with owner. Apply calls `CheckoutElements(doc, ids)` on
   plan targets only. ExtensibleStorage writes also need the element editable. Cloud model: no sync inside the run
   (the agent runtime blocks SwC anyway).
6. **Transaction failures and warnings.** One `TransactionGroup` per room; one `Transaction` per phase (walls, doors,
   furniture). An `IFailuresPreprocessor` logs every warning, deletes only listed benign warnings, and rolls back on
   any error. No auto-click of dialogs (dialog auto-click can cause error loops). Through the pyRevit agent: read back target
   state and `doc.IsModified` before and after every dry run, because dry-run rollback has leaked before.
7. **ID preservation on wall type swap with thickness change.** Setting `Wall.WallType` keeps the ElementId, but faces
   move around the location line. Guard: before the swap read `FindInserts` and MEP-hosted dependents; set the location
   line so the room-side finish face stays fixed; after the swap read each dependent's `Host` and position; flag drift
   above tolerance.
8. **IronPython 2.7 limits.** No f-strings, type hints, dataclasses or pathlib. `ElementId.IntegerValue` does not exist
   on 2026 (use `.Value`); `DB.ElementId(int)` is ambiguous → keep UniqueIds, never rebuild ids from ints. Core uses
   stdlib `json` and hand-written math only.
9. **Other.** Unenclosed / redundant / unplaced rooms → skip and flag. Linked walls → read only. Act only in the
   room's phase and main model (no design options). Elements inside Model Groups → skip and flag. Internal units feet;
   config tolerances in mm, converted once.

## 5. Assumptions and how to verify

| Assumption | Verify by |
|---|---|
| Rig families can be loadable Masses with nested shared generic-model locators readable via `GetSubComponentIds()` | Build one test rig; read-only `run_query` on a copy or scratch doc |
| Wall type swap keeps ElementId and MEP hosts survive when the finish face is held | Scratch model test with hosted face-based family; read back `Host` |
| ExtensibleStorage write works on cloud-workshared elements after checkout | Scratch cloud copy or detached copy; never the live model first |
| Boundary segments for typical rooms are mostly walls, not separation lines | Read-only query on 2–3 pilot rooms (check `revit_busy` first) |
| 25 mm / 1° is wide enough for the pilot's drawing accuracy | Run plan-only on pilot rooms; count flags; tune in config |
| Dry runs may leak | Always read-back; prefer plan-only JSON preview over dry runs for destructive ops |

## 6. Rollout order and rollback

1. `core` + tests in CPython CI (no Revit). Rollback: revert commit.
2. Read-only adapter: export `RealRoomState` and `RoomRig` JSON for one pilot room. No model change.
3. Plan-only button: preview table + JSON. No model change.
4. Apply on a detached copy of the pilot model. Rollback: discard the copy.
5. Apply on the live pilot model, one room, user Keep/Discard. Rollback: Discard, or Undo, or reverse plan from JSON.
6. Batch by room type. Rollback: per-room TransactionGroup; reverse plan.
7. Later: move `core` into archi-magic; add Routes/MCP on the same JSON contract.

## 7. Success metrics

- Plan determinism: same model + same rig → byte-identical plan JSON (CI test).
- ID preservation: 0 new ElementIds for elements that existed within tolerance (read-back count).
- MEP survival: 0 hosted MEP elements lose their host after apply (read-back).
- Flag precision: every flag has a reason and target UniqueId; user review time per room measured on pilot.
- Pilot: N typical rooms on one level reconciled with 0 unexpected model changes outside the plan.

## 8. Open questions

- Which room types and which level form the pilot set?
- Wall-type ranking table content (who owns it; acoustic vs fire priority).
- Furniture Systems: are they placed as families or as Revit casework systems? Wall-snap rules per category.
- Ceiling-hosted and face-hosted equipment: in scope for MVP or flag only?
- Room-type swap (exam → office): delete old claimed elements or keep as orphans for review?

## 9. External dependencies

- pyRevit 7.1 agent runtime (policy ask, Keep/Discard); no change to agent policy or MCP registration.
- Revit 2026 API; ACC cloud worksharing.
- Rig family authoring by the design team.

## 10. Non-goals and trade-offs

- No Model Groups, no Links for typicals.
- No auto-delete of orphans, no auto-recreate of doors on a new host, no wall-join editing in MVP.
- No LLM in the MVP loop. JSON contract only.
- Trade-off: strict tolerance gives more flags and fewer wrong edits.
- Trade-off: hybrid rig link costs one confirm step after a room redraw, but never breaks silently.

## Review gate (before any code)

Run 4 parallel review lenses and revise until all return SOLID:
1. API / library compatibility (Revit 2026, pyRevit 7.1, IronPython 2.7.12).
2. Scale and blast radius (rooms per run, transaction size, cloud checkout load).
3. Existing-code audit (toolkit Revit helpers, archi-magic skills to reuse).
4. Prior / sequencing sanity (stale memory, rollout order, missing pieces).
