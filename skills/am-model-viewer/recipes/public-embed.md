# Recipe: public embed page for a whiteboard (issue #288, first step)

Use this recipe when the user wants one model in a whiteboard frame (for example Miro), with no sign-in.

Status: the URL settings and the link checks are a script with tests (`scripts/embed_settings.py`). The viewer page in this skill does not yet have display modes, quick views, idle spin or the option morph. Build those in the custom embed page, with the pitfalls below.

## 1. Agree what is public

- An embed link opens with no sign-in. Anyone with the link sees the model. Ask the user to confirm that the project allows this. Model data is project data.
- Publish only an export made for the embed (geometry and option names). Leave out parameters, element ids and names that the frame does not need.

## 2. Use the URL settings

Each whiteboard frame keeps only its link. So the page reads its state from the URL:

| Setting | Values | Default |
|---|---|---|
| `option` | design option number, 1 to 99 | 1 |
| `bar` | 0 hides the option switch | 1 |
| `view` | `3d`, `plan` (site plan), `n`, `e`, `s`, `w` (elevations) | `3d` |
| `display` | `clay`, `shaded`, `pen` | `clay` |
| `spin` | 0 stops the idle spin | 1 |

- Read a link: `python "<this skill dir>\scripts\embed_settings.py" parse "<link>"`. A bad value falls back to its default with a warning, so the frame always opens.
- Write the shortest link for a state: `python "<this skill dir>\scripts\embed_settings.py" build --option 2 --bar 0 --view e`.
- Use the same rules in the page script. The test file `tests/test_embed_settings.py` is the contract.

## 3. Open the public route safely

- Allow exact files only, one rule for each file. Do not use a prefix rule: an encoded `..%2f` path can reach private pages through it. Check each path with `embed_settings.py check-path <path> --allow <file>`.
- Guard the public folder too, file by file, also inside the asset folders (car models, figures). Keep the allowed files in a list, one on each line, and run `embed_settings.py check-folder <public folder> --allow-file <list>` before each deploy. It fails on a stray file, a link, a missing file, or a list entry that is a folder, prefix or pattern. A folder alone is never a stray. Break it once on purpose (add a stray file, drop one name from the list) and see it fail before you trust it.
- Send `Referrer-Policy: no-referrer` and `X-Robots-Tag: noindex` on every embed response. `missing_headers()` in the script names any that are missing.
- Use a long random file name for each model. To revoke a link, remove its file and its allowlist rule. Then check that the old link fails.
- Check the deployed version, not the merged code. Open the link in a private window with no session, and inside the whiteboard. A merge does not prove a deploy.

## 4. three.js pitfalls (each cost one debug round)

- A `LineMaterial` (wide lines) made after the last `resize()` keeps a 1 x 1 resolution and draws huge arcs. Give each new line material the current canvas size.
- `EffectComposer` (needed for ambient occlusion) drops the anti-aliasing of the renderer. Pass a multisampled `WebGLRenderTarget` (`samples: 4`).
- A style pass that changes `material.color` in place also changes cached display-mode materials. Apply the display mode again after each style pass.
- A switch between parallel and perspective draws one wrong frame. Set up the target camera fully before the switch.
- A white `MeshBasicMaterial` turns gray under ACES tone mapping. Use `toneMapped: false` in the line-drawing modes.
- In a hidden Browser pane, animation frames stop and screenshots lag one step. Drive frames by hand in tests. Read the active camera again on each frame, because a stored reference goes stale when the camera type changes.

## 4b. More pitfalls from live projects (issue #288, follow-ups)

### Ambient occlusion and surfaces

- **Set the AO thickness about equal to the radius.** With three.js `GTAOPass` at building and site scale (model diagonal about 3,000 ft), a radius of 0.012 x diagonal and a thickness of 0.4 x radius darkened about 2% of the massing area. A thickness equal to the radius (0.025 x diagonal, `distanceExponent` 1, `scale` 1.5) darkened about 10%. Now the corners where the massing meets the ground read clearly. Start from these values. Tune them on your own model: not verified on models much smaller than a site.
- **Measure AO by pixel readback.** Render one frame with the pass off. Call `gl.readPixels` in the same task. Render one frame with the pass on. Read the pixels again. Count the pixels that changed. Do not compare screenshots: a screenshot from a Browser pane lags one frame or more, and it gave false "no change" results.
- **A flat surface that faces down reads as a pit.** Lawn and walk meshes with normals that point down (-z) look like holes with dark rims. Raising the lawn or turning AO off changes nothing. A raycast through the pixel shows the cause. Print layer, z and normal for each hit. Fix: when you load a flat mesh (z extent near 0) with mostly downward normals, swap the triangle order so it faces up. Make the fix idempotent, because display modes can share one geometry. The viewer in this skill does this at load (`orientFlatMeshUp` in `viewer-core.mjs`).
- **Give coplanar layers different offsets.** One `polygonOffset` value on every mesh does not separate them. Rank each category (thin finishes in front), or lift near-flat meshes by a small step that scales with the model. The viewer in this skill ranks the categories (`polygonOffsetFor`).

### Picking, scale and timing

- **Call `computeBoundingSphere()` before you pick moving instances.** three.js caches the bounding sphere of an `InstancedMesh` at the first raycast. The instances move on every frame, so later rays fail the sphere test, and a click on a moving car does nothing. Call `computeBoundingSphere()` on each instanced mesh before you pick. Take the nearest hit over all the meshes. Check: aim rays at moving instances. In one test 38 of 40 rays returned the aimed-at car. The other 2 hit a nearer car in front, which is correct.
- **Scale toy-proportioned vehicle kits on each axis.** A low-poly CC0 car kit gave a sedan that was 8 ft tall at its true length. Scale length, width and height separately to real sizes. Keep a fallback (plain boxes and a console warning) if the models fail to load.
- **Clamp the animation clock.** Use `dt = Math.max(0, now - last)`. A clock that jumps back ran the simulation backwards in a test that fed future time stamps and then real ones.

### Layout

- **Measure the top bars. Do not use a width breakpoint.** With 4 option buttons, the centred option switch ran under the view buttons in a frame about 1,000 px wide. A 760 px breakpoint did not catch it, and it breaks again each time you add a button. After each bar update and on each resize, compare the `getBoundingClientRect()` of the switch with the view buttons and the title. If they overlap, move the switch to a second row. Check: no overlap at 1,000 px (switch on row 2) and at 1,700 px (one row), also with extra buttons shown.

### Republish

- **Keep the page config across a republish.** A page can hold its own config (a stats card, a simulation plan, option names). A publish script that writes only the options drops the rest without a message. Merge the existing config into the new one, or warn and stop. Check: publish twice and compare the config keys before and after.

## 5. Acceptance checks

- The link opens in a private window and inside the whiteboard with no sign-in.
- `?option=2&bar=0&view=e&display=clay` opens on that state.
- An option switch does not move the camera. A quick-view flight turns a few degrees per frame at most.
- Edges stay smooth in the modes with ambient occlusion.
