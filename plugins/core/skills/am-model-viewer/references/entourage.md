# Entourage figures (issue #323)

People draw as neutral figures.
Each figure walks with a rig in the vertex shader.
Clothing colour comes from the role in the data.
The pure logic is the entourage section at the end of
`viewer/viewer-core.mjs`.
The tests are `tests/entourage.test.mjs`, on the procedural figures
and a synthetic GLB file.
The schema and loop are in [simulation.md](simulation.md).
The follow camera and minimap are in [walkthrough.md](walkthrough.md).
Foot traffic supplies the people. See [foot-traffic.md](foot-traffic.md).
The method and the traps stay in
[recipes/simulated-presentation.md](../recipes/simulated-presentation.md),
section 5.

## Figures and roles

No avatar library is in the repo.
A downloaded library tied one look to each role in the pilot.
The team rejected it as stereotyped.
Roles stay in data here, so any figure can take any role.

Three procedural figures ship as the default assets:

| Figure | Shape |
|---|---|
| `standing-a` | standing figure, short hair |
| `standing-b` | standing figure, slimmer, long hair |
| `wheelchair` | seated figure, seat, back, frame and wheels |

The seed of the person picks the standing figure.
The role never picks it.
The wheelchair is equipment, so the `wheelchair` role gets that figure.
A person record can name a figure with `figure`.
Use the standing figure for walkers.
A baked walking pose plus a rig bent a knee backward in the pilot.

An external figure loads from a GLB file:

```js
await __bim.figures.loadGlb('figures/standing.glb', 'standing-c');
__bim.walkthrough.setPeople([
  { id: 'n1', role: 'nurse', figure: 'standing-c', pos: [30, 24, 0], heading: 0 },
]);
```

The loader reads the GLB JSON first.
It reports the `skins` and `animations` counts.
The pilot files held 0 skins and 0 animations.
Check before you build on an assumption.
The shader rig does the walking either way.
Only the first mesh primitive loads.
The loader scales it to the figure height and grounds the feet.
It converts glTF Y-up, forward -Z, to the viewer frame.
A figure with no normals is refused.
Keep the modelled normals.
Normals from a triangle list give flat shading.
Interleaved GLB attributes are not supported.
A project page can also register a decoded mesh directly with
`__bim.figures.registerFigure(name, { positions, normals, indices })`.
The mesh frame is x forward, y to the left, z up, feet at z = 0, in feet.

## The rig

`SkinnedMesh` does not instance, so the rig is in the vertex shader.
Each vertex holds two rig attributes.
`aRig` is leg weight, leg side (+1 or -1), shin weight and arm weight.
`aRig2` is arm side, elbow weight, ankle weight and a spare.
Each instance holds a gait attribute.
The phase comes from the ground covered.
The amplitude comes from the speed.
A still person holds the standing pose.

Joints are shares of the figure height, measured on the pilot meshes:

| Joint | Share |
|---|---|
| Crotch | 47% |
| Hip pivot | 50% |
| Knee | 28% |
| Armpit | 72% |

The leg weight fades over the hips.
The shin weight is full below the knee.
Arms come from mesh connectivity.
Below the armpit, each arm is its own connected piece.
The rest of the body is the largest piece.
Shoulder and elbow pivots are measured on each mesh.
When no arm piece separates, the arms stay still.
The segment result says so with `armsFound: false`.
Do not fake a gait by mirroring.
A negative scale flips the normals, so the light jumps each step.

The gait, at full amplitude:

| Part | Motion |
|---|---|
| Thigh | plus and minus 23 degrees |
| Knee | 6 to 60 degrees, peak in the swing |
| Ankle | toe lift in the swing |
| Arms | swing against the legs, more elbow bend forward |
| Body | rises at mid-stance |

The shader rotates the shin about the knee, then the leg about the hip.
The colour material and the shadow depth material share one
deformation chunk, so shadows walk with the figure.
Shadow maps stay off in this page today.
The depth material is ready for a page that turns them on.

## Clothing by role

Segmentation splits each mesh by height bands and connected pieces.
The labels are hair, head, neck, torso, arm, hand, hips, leg and shoe.
A wheelchair adds seat, back, frame, wheel and caster, by piece size
and position.
One palette per role gives the vertex colours:

| Role | Colour |
|---|---|
| nurse | navy scrubs |
| doctor | white coat over dark trousers |
| patient | rose gown, light socks |
| visitor | orange top, seeded shade |
| support | green |
| wheelchair | gold frame and wheels |

Pick role colours by hue distance.
Navy next to a light-blue gown was confused at plan scale.
Reserve the violet accent colour for the interface.
A purple wheelchair clashed with it in the pilot.
Visitor orange and wheelchair gold sit close in hue.
Lightness separates them: saturated cloth against a light metal frame.
Skin and hair vary by a seeded look.
One instanced mesh draws each figure, role and look variant.
The variants share the position, normal and rig buffers.
Only the colours cost memory per variant.
The look count caps the variants.
The minimap dot, the legend and the figure use the same role colour.

Role colours are a design exception to the gray-only viewer.
A gray figure does not read by role at plan scale.
The interface itself stays gray.
The walk-through minimap dots already hold this exception.

## Override passes and the ghost rule

This page has no post-processing composer and no ambient occlusion.
The rule is a hook and a convention for any pass that comes later.
Any pass that renders with an override material must apply the same
vertex deformation, or leave the deformed meshes out.
AO, outlines, picking and depth pre-passes all count.
In the pilot, an AO pass drew each figure in its rest pose.
A still ghost stood behind every walker.

`createOverrideGuard` in the core holds the rule.
The page registers every figure variant mesh with the guard.
Wrap a GTAO-style pass once:

```js
__bim.figures.wrapOverridePass(aoPass);
```

The wrap hides the rigged meshes for that pass only.
Real shadows still come from the rigged depth material.
The check is a count, not a screenshot.
`scene.onBeforeRender` counts the figure meshes visible in each pass.
Read it with `__bim.figures.passCounts()`.
Expect 0 in an override pass and every variant in the main pass.
`__bim.figures.overrideCheck()` runs the hide and restore check by hand.

## Level of detail and the budget

Detail drops by distance and by count:

| Level | When | Draw |
|---|---|---|
| full | nearest 100 people, within 160 ft | rigged figure |
| simple | within 420 ft | simple figure, role colour |
| dot | farther | dot pillar, role colour |

The budget is 100 full figures at a steady frame.
A procedural figure holds about 1,000 triangles.
One hundred figures hold about 100k triangles.
Each variant present costs one draw call.
Three looks cap the variant count.
People inside a room are not drawn.
People within 3 ft of an eye-level camera are not drawn.
Heat focus hides people, as before.
Follow, picking and the minimap read the people list, not the meshes.
They work the same at every level of detail.

Config sits in the model file. Every field is optional:

```json
"simulation": { "figures": {
  "enabled": true, "heightFt": 5.7, "looks": 3,
  "maxFull": 100, "fullDistFt": 160, "simpleDistFt": 420
} }
```

Bad values fall back to the defaults, field by field.
The build check rejects only a `figures` value that is not an object.
Foot traffic people carry `speed` and `distanceFt`.
The gait phase and amplitude read them directly.
A person from `setPeople` can carry the same two fields.
Without them, the page measures movement between calls.

## Test hooks

`__bim.figures` holds `get()`, `step(dt)` and `freeze(on)`, in the
shared shape.
It also holds `variants()`, `passCounts()`, `overrideCheck()`,
`wrapOverridePass(pass)`, `registerFigure(name, mesh)` and
`loadGlb(url, name, opts)`.
`get()` returns plain data: the config, the figures, the variants
with counts, the level-of-detail counts, the budget and the pass
counts. See [test-hooks.md](test-hooks.md).

## Not verified

- Frame rate on a real integrated GPU at 100 figures.
  The headless tests hold the triangle and variant counts.
  They do not prove a steady frame.
- Arm swing look from the side at four phases in a real browser.
  The pose math is tested; the page feel is not.
- Seated poses at the bedside and children's figures.
- An external GLB figure from a real asset file.
  The loader is tested on a synthetic GLB only.
- A real AO or outline pass. The page has no composer today.
  The guard and the counter are tested with fakes.
