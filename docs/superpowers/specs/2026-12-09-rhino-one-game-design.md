# Setback: one Rhino game with three scales

Date: 2026-12-09. Status: design, waiting for approval.

## Intent

The user wants one game in the Rhino 8 viewport instead of three small ones. Today the repo has three separate game mods:

- `mods/am-rhino-city` (Plot Twist): a zoning game.
- `mods/am-rhino-fps` (Atrium Sweep): a first-person shooter.
- `mods/am-rhino-buildlings` (Buildlings): a creature collector.

The new game puts a city-building experience, a car chase and first-person combat into one city, against one enemy: monsters. The user described the feel with three genres: a modern city builder, an open-world car chase and a tactical first-person shooter. The game must be original: it takes the genres only, not the names, characters, maps, art, music or look of any existing game.

The user's own words for the core idea: the city grows organically in the background, but the player also destroys the city, so the game is an endless balance.

## Goals

1. **One city, three scales.** The player can switch between the scales at any time:
   - **Plan scale** (top-down): the player makes high-level decisions only. The player does not draw zones or roads.
   - **Street scale** (driving): the player drives through the city and chases monsters.
   - **Ground scale** (first person): the player fights monsters on foot.
2. **The city grows by itself.** The simulation clock runs in all three scales. Streets, blocks and building heights appear by their own rules.
3. **The enemies are monsters.** Monsters damage buildings and lower the city's health.
4. **The player also damages the city.** A car that hits buildings or street objects, and shots that miss, damage the city. Fighting too hard destroys the city. Fighting too little lets the monsters destroy it. The game is the balance between the two.
5. **Endless play.** No win state. The game ends only when the city is destroyed. The player can keep playing as long as the city survives.
6. **A beaten monster gives a choice** (the user said "either way", so this is my call):
   - **Recruit**: the monster joins the player's party and helps. It blocks a fleeing monster during a chase and fights beside the player on foot. Party help does accurate damage with little collateral damage, so it is the tool for keeping the balance.
   - **Scrap**: the player turns the monster into budget. Budget pays for repairs and plan-scale decisions.

## Plan-scale decisions

These are my call, based on the user's "high-level only" answer. The builder may adjust the list.

- **Growth bias**: per district, prefer housing, shops or industry.
- **Defense**: spend budget on a district edge to slow monster damage there.
- **Repair**: spend budget to restore damaged blocks.
- **Respond**: pick a block where a monster is active and switch to street scale there.

Budget comes from city taxes and from scrapped monsters.

## Lose condition and difficulty (my call)

- **City health** is a single number from the share of intact buildings and the citizens' happiness. When it reaches 0, the city is destroyed and the game ends.
- Monsters come in waves. A larger city draws more and stronger monsters, so success always brings pressure.
- The end screen shows months survived, peak population and monsters recruited.

## Non-goals

- No hand-placed zoning or roads (the user chose high-level only).
- No story, no dialogue, no characters from any existing game.
- No multiplayer and no save games in v1.
- No Revit version in v1. (The repo treats Rhino and Revit as first-class, but this request is for Rhino.)

## Anti-goals (a failure even if it works)

- Anything that runs when the user did not start it: no hooks, no startup script, no background task. `scripts/check-skills.ps1` enforces this for game mods and must stay green.
- Anything left running after exit: the display conduit stays on, the sticky key stays set, or a timer keeps firing.
- Any change to the user's Rhino document: no objects added or deleted, no save, the modified flag unchanged. The view camera (including the camera target), projection, display mode, grid and axes must be restored on exit. PR #423 fixed a camera-target drift; do not bring it back.
- A Raytraced display mode. Use the current mode or a Shaded/Rendered mode only.
- A recognizable copy of any existing game or franchise in names, characters, art or layout.

## Constraints

- Rhino 8, Python 3 script(s), drawn with a `DisplayConduit`. No document geometry.
- Input follows what the existing games already use: Eto `UITimer` for the frame loop, a modal Eto control bar that holds focus, and `GetAsyncKeyState` polling for keys (see `_run_interactive` in `mods/am-rhino-fps/game/atrium_sweep.py`).
- A self-playing demo (`INPUTS = {"demo_seconds": N, "capture": path}`, one `AM_RESULT {json}` line) so an agent can test it through rhino-mcp, the same pattern as Plot Twist.
- The game logic must be testable without Rhino (plain Python tests in the mod's `tests/` folder, run by CI `windows-pytest`).
- The panel and HUD must fit a narrow viewport (about 600 px wide). PR #423 fixed this for Buildlings.

## Decided by the user

- One game replaces the three old games. **Delete** `mods/am-rhino-city`, `mods/am-rhino-fps` and `mods/am-rhino-buildlings`, with their marketplace entries, README rows and install-table rows.
- Plan scale: high-level decisions only; the city grows by itself.
- Endless; lose only when the city is destroyed.
- The player and the monsters both damage the city.
- A beaten monster: either outcome is acceptable (see goal 6).
- **One continuous 3D world.** All three scales show the same world: the same streets, the same building boxes, the same monsters at the same positions. When the player leaves the car at block X, the player stands in that street. Build one shared world model, one collision set and one monster simulation, used by all three scales. Ground scale does not load a separate arena; Atrium Sweep's hand-made ASCII level is not used.
- **Chase and fight flow.** In street scale, the player catches a fleeing monster and rams it a few times. That forces it to stop (cornered). The game then switches to ground scale automatically, and the player defeats the monster on foot. A monster cannot be defeated in street scale. Monsters the player is not dealing with keep roaming and damaging the city while the player is in any scale. Monster states: roaming, attacking a building, fleeing, cornered, fighting, beaten.
- **Rollout.** Finish the full spec first, then build the whole game: all three scales in one release. The release that adds Setback also deletes the three old mods. No staged release.

## My calls (the user can change these)

- **Name**: *Setback*. It is an architecture term (the step-back of a tall building) and also what the player suffers. Mod folder `mods/am-rhino-setback`, slash command `/am-rhino-setback`.
- **Reuse**: start from the existing code, not from zero.
  - City growth and the plan view come from Plot Twist (`City`, the grid and the zoning logic), changed from player-placed zones to automatic growth.
  - Ground scale comes from Atrium Sweep (ray hits, circle-versus-box movement, bot steering, view save and restore). The bots become monsters. The collision boxes are the city's own building boxes, not a separate level.
  - Monster species, wireframe drawing and the type chart come from Buildlings (`creature_wire`, `multiplier`, the species list). The turn-based battle is replaced by real-time combat; recruiting replaces "commissioning".
  - Street scale (driving and chase) is new: a chase camera behind a simple car on the city's street grid, with arcade physics and collisions against the building boxes.
- **Switch keys**: `1` plan, `2` street, `3` ground, plus the "Respond" action in plan scale. Switching keeps the simulation clock running.

## More of my calls (from the builder check)

- **City health and growth.** The city grows four kinds of plots by itself: housing, shops, civic and park. Plot Twist has no industry, so growth bias offers housing, shops and civic/park. Health = intact-building share x happiness, and happiness keeps Plot Twist's civic and park reach rules.
- **Material types.** Keep Buildlings' material chart, but lightly: each monster and each recruited party member has a material. A party member does extra damage to a weak material. The player's gun and car are neutral. The player picks which one party member follows them (one key cycles the party). No separate party screen.
- **Ground-scale feel.** Like Atrium Sweep today: move, look, fire, reload, limited ammo. No cover system and no party commands; the party member follows and fights on its own.
- **Plan-scale picking.** One modal Eto control bar for all three scales. In plan scale, picking uses the mouse: the cursor position is projected into the viewport, and the buttons are read with `GetAsyncKeyState`. No Rhino `GetPoint` (it cannot run while the modal bar is open).
- **Performance.** At least 30 fps in the demo on a typical office laptop, measured by `measured_fps`. The city starts at Plot Twist's 16 x 16 plots and may grow to at most 32 x 32 plots. Meshes are cached per block or chunk and rebuilt only where something changed, never all at once.
- **Check tests.** `scripts/tests/test-checks.ps1` break cases 5d and 5e name `mods\am-rhino-city` and `mods\am-rhino-fps` (lines 124-133). When those mods are deleted, point both cases at `mods\am-rhino-setback`.

## Left to the builder

- File split: one file or a small package under `game/`.
- Tuning numbers: growth rate, wave size, damage values and costs.
- Exact HUD layout, inside the narrow-viewport constraint.
- The car model and handling, inside "simple and arcade".
- How to split the one release into PRs (for example the game, then the deletion right after it), provided `check-skills.ps1` and `scripts/tests/test-checks.ps1` stay green. Note that `test-checks.ps1` derives the mod and game counts since #366, so deleting mods must not need a count edit there.
