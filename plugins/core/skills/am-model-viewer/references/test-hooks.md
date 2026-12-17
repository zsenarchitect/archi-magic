# am-model-viewer test hooks and UI interaction checklist

Every interactive viewer feature exposes a block under `window.__bim.<feature>` so browser checks and agents can drive it without timers:

- **`get()`**: return the current state as plain data.
- **`step(...)`**: advance the feature by hand for a given time step or input.
- **`freeze(on)`** (or `pause(on)`): stop and resume live animation or timer loops.

Use the shared obstacle scene `tests/scenes/obstacles.json` (main floor, 0.6 ft step, 2.0 ft ledge, 2.0 ft gap, wall with a 4 ft doorway, sealed pen, obstacle column) to test camera, walk, pet, and collision changes on one deterministic model.

Before you finish any new click, hover, or drag interaction, check every item in this list:

1. **Cursor**: add or reuse a shape in `CURSOR_SHAPES` for idle, hover, and active states.
2. **Hover and press state**: show clear feedback when the pointer enters or presses the target.
3. **Echo or toast**: show a brief visual echo or toast message on action or refusal.
4. **Help row**: add the shortcut or gesture to `helpRows()` in `template.html`.
5. **Test hook**: expose `get`, manual `step`, and `freeze` under `window.__bim.<feature>`.
6. **Table of limits**: document all numeric limits (step height, jump height, collision distance, export caps) and any model-scale rule in `SKILL.md`.
7. **Design system check**: read `design/DESIGN-SYSTEM.md` before writing UI code. Keep CSS inside the monochrome tokens; call out any exception (hue, rounded card, or mascot) in the PR.

The simulation foundation (issue #324) follows the same shape: `__bim.sim`
holds `get()`, `step(wallSeconds)` and `freeze(on)`, plus `paths()`,
`frame(t)`, `reset()`, `onStep(fn)` and `onReset(fn)`. `__bim.debug.frame(t)`
steps the simulation to time `t` in whole fixed steps and renders; a `t`
behind the clock resets and replays. With no simulation in the file, both
are no-ops and the page renders on demand. See
[simulation.md](simulation.md). Site traffic (issue #318) follows the same
shape: `__bim.traffic` holds `get()`, `step(dt)` and `freeze(on)`, plus
`pause(on)`, `cars(on)`, `follow(id, driver)`, `following()` and
`vehicles()`. See [site-traffic.md](site-traffic.md).

Foot traffic (issue #321) follows the same shape: `__bim.footTraffic`
holds `get()`, `step(dt)` and `freeze(on)`, plus `jumpTo(hour)`,
`people()`, `calls()`, `card()`, `heat()`, `rulebook()`,
`heatFocus(on)` and `reset()`. With no `simulation.footTraffic` plan
in the file, `get().enabled` is false and the page stays as it was.
See [foot-traffic.md](foot-traffic.md).

Entourage figures (issue #323) follow the same shape:
`__bim.figures` holds `get()`, `step(dt)` and `freeze(on)`, plus
`variants()`, `passCounts()`, `overrideCheck()`,
`wrapOverridePass(pass)`, `registerFigure(name, mesh)` and
`loadGlb(url, name, opts)`. See [entourage.md](entourage.md).

The walk-through mode (issue #322) follows the same shape:
`__bim.walkthrough` holds `get()`, `step(dt)` and `freeze(on)`, plus
`follow(id)`, `stop()`, `setPeople(list)`, `setCalls(list)`, `pick(x, y)`,
`minimap()`, `model()` and `debugAim(aim)`. Walls, ceiling, signs and the
minimap show only while following. With no plan surfaces in the file,
`get().available` is false and follow is a toast, not an error. See
[walkthrough.md](walkthrough.md).
