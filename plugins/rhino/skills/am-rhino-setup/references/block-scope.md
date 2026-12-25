# Shared blocks: change this place only, or every place

Read this page before you change the content of a block. A block definition is shared: a change to the definition changes every instance. A markup often shows one place. If you edit the definition for that markup, the other places change too, and nobody asked for that.

Decide the scope first. There are three scopes:

- **This place only**: make the marked block unique, then change the unique copy.
- **Every place** (a typical change): change the shared definition one time.
- **A group of places** (for example one level or one facade): make one unique copy for the group.

## Step 1: count the uses

Run a read-only script on the marked instance:

```python
import System
doc = __rhino_doc__
obj = doc.Objects.FindId(System.Guid("<instance id>"))
idef = obj.InstanceDefinition
print("AM_RESULT " + repr({
    "definition": idef.Name,
    "top_level_uses": len(idef.GetReferences(0)),
    "uses_with_nested": len(idef.GetReferences(1)),
    "used_inside": [d.Name for d in idef.GetContainers()],
    "update_type": str(idef.UpdateType),
}))
```

If the definition has one use, there is no scope question. Change it, and report that it was the only use.

## Step 2: check that the change needs the definition

| The change | What to edit | Effect on other places |
|---|---|---|
| Move, rotate, delete or swap one instance | The instance | None. No scope question. |
| Color or material, and the objects in the block use "By Parent" (`ColorFromParent`, `MaterialFromParent`) | The attributes of the instance | None. No scope question. |
| Shape, size, layer, color or material of an object in the block | The definition | Every use changes. Do step 3. |

## Step 3: read the scope from the markup

| The markup says or shows | Scope |
|---|---|
| "typ.", "typical", "all", "every", "throughout", "U.N.O.", or the comment is on a typical detail, a typical bay or a typical floor | Every place |
| "this", "here", "only", "at this location", or it names one room, grid or door | This place only |
| A reason that is true at this place only, for example a column, a corner or an entrance | This place only |
| A limit, for example "typ. at level 3" or "all bays on the north side" | That group of places |
| The same comment on some instances, but not on all of them | Not clear. Ask. |
| One cloud with no scope word, on a block with more than one use | Not clear. Ask. |

The words in the markup are stronger than the position of the cloud. The answer of the user is stronger than both.

- **The scope is clear:** do not ask. Write the scope, the words that show it, and the counts in the preview.
- **The scope is not clear:** ask with AskUserQuestion before you change anything. Give the count. Example: "The marked bay `<name>` is used in 24 places. Where does this change apply?" Options: **This place only (Recommended)** / **All 24 places** / **A group of places**. Ask one question for each block. When it helps, show the other places on a plan picture (`plan-picture.md`).
- Never choose a scope in silence. Never explode a block to change one place.

## Step 4a: this place only, or a group

1. Look for a unique copy that already has the same change. Use it again. Do not make a second one.
2. Name the new definition by the naming pattern of the file. If there is no pattern, use `<original name>_<area>`. Stop if `doc.InstanceDefinitions.Find("<new name>")` finds a block.
3. Copy the content into the new definition. Write the origin in the description.
4. Move the marked instances to the new definition with `ReplaceInstanceObject`. The transform stays. Use one new definition for all marked places that get the same change.
5. Change the content of the new definition only (`ModifyGeometry`). Do not change the original definition.

```python
import Rhino
doc = __rhino_doc__

def make_unique(doc, instance_ids, idef, new_name, note):
    if doc.InstanceDefinitions.Find(new_name) is not None:
        return -1
    parts = list(idef.GetObjects())
    geometry = [p.Geometry.Duplicate() for p in parts]
    attributes = [p.Attributes.Duplicate() for p in parts]
    index = doc.InstanceDefinitions.Add(
        new_name, "Unique copy of %s. %s" % (idef.Name, note),
        Rhino.Geometry.Point3d.Origin, geometry, attributes)
    if index < 0:
        return -1
    failed = [i for i in instance_ids if not doc.Objects.ReplaceInstanceObject(i, index)]
    print("AM_RESULT " + repr({"index": index, "failed": [str(i) for i in failed]}))
    return index
```

**Nested blocks.** The marked part can be inside a block that is inside another block. Then one copy is not enough. Make a unique copy of each shared block on the path, from the inner block to the outer block. If you copy only the inner block and put it in a shared outer block, every use of the outer block changes.

## Step 4b: every place

1. Tell the user the count before the change.
2. Look for unique copies of this block (read the descriptions and the names). They do not get the change. List them, and ask if they must change too.
3. Change the definition one time with `doc.InstanceDefinitions.ModifyGeometry(index, geometry, attributes)`. Do not edit the instances one by one.
4. Check the fit at every place, not only at the marked place. A larger part can hit a neighbor at another place. A mirrored or scaled instance shows a mirrored or scaled change.

## Linked blocks

When `UpdateType` is `Linked` or `LinkedAndEmbedded`, the content comes from another file, and an update from that file replaces a local change. For every place, the change belongs in the source file: tell the user, and stop. For this place only, the unique copy is a local block with no link to the source file. Tell the user before you make it.

## Verify and report

Count again with a read-only script:

- This place only: the original definition has fewer uses, by the number of marked places. Its content is the same as before. The new definition has the marked places only.
- Every place: the number of uses is the same as before. Only the content is different.
- The transforms of all instances are the same as before.

Report the scope, the reason (the words of the markup or the answer of the user), the changed count, the count that stayed the same, and the name of each new definition.

The method and property names come from the RhinoCommon documentation of Rhino 8.30. The scripts are not tested live. Test on one instance first, in the new version file and in one undo record (see `design-iteration-method.md`).
