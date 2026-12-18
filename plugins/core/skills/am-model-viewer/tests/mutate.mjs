// Mutation check: break the shipped core in known ways and prove the tests go
// red for each one, and stay green for an unchanged copy (control).
// Usage: node tests/mutate.mjs   (exit 1 if any mutant survives)
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const shipped = resolve(here, '../../../../../mods/am-model-viewer/viewer/viewer-core.mjs');
const source = readFileSync(shipped, 'utf8');
const outDir = join(tmpdir(), 'am-model-viewer-mutants');
mkdirSync(outDir, { recursive: true });

const MUTANTS = [
  ['control (no change)', null, null],
  ['typed arithmetic: + and - evaluated before * and /',
    "if (op === '*' || op === '/') {", "if (false) {"],
  ['typed arithmetic: operators without spaces split feet-inches',
    String.raw`const OP_SPLIT = /\s+([+\-*/])\s+/;`, String.raw`const OP_SPLIT = /\s*([+\-*/])\s*/;`],
  ['typing during a drag ignores digits',
    String.raw`export function dragTypingStart(key) { return /^[0-9.+\-'"]$/.test(String(key)) ? String(key) : null; }`, 'export function dragTypingStart(key) { return null; }'],
  ['three.js default Y-up camera (camera.up = +Y, lookAt)',
    'cam.quaternion.setFromRotationMatrix(m);',
    'cam.up.set(0, 1, 0); cam.lookAt(state.target[0], state.target[1], state.target[2]);'],
  ['flip camera.up to -Z and use lookAt',
    'cam.quaternion.setFromRotationMatrix(m);',
    'cam.up.set(0, 0, -1); cam.lookAt(state.target[0], state.target[1], state.target[2]);'],
  ['swap Y and Z axes in the camera direction',
    'const d = [ce * ca, ce * sa, se];', 'const d = [ce * ca, se, ce * sa];'],
  ['mirror: left-handed basis (u = r x d)', 'const u = cross(d, r);', 'const u = cross(r, d);'],
  ['negate screen right', 'const r = [-sa, ca, 0];', 'const r = [sa, -ca, 0];'],
  ['orbit direction reversed', 'state.azimuth -= dx * ORBIT_RAD_PER_PX;', 'state.azimuth += dx * ORBIT_RAD_PER_PX;'],
  ['parallel views rotate on plain right drag', "return isParallel ? 'pan' : 'rotate';", "return 'rotate';"],
  ['Ctrl+right drag pans instead of zooming', "if (ctrl) return 'zoom';", "if (ctrl) return 'pan';"],
  ['wheel zooms about the center, not the cursor', 'const p = add(add(state.target, r, ndcX * hh * aspect), u, ndcY * hh);', 'const p = state.target;'],
  ['parallel camera depth tied to zoom (camera dives into the model)',
    'const back = off + state.sceneRadius * 2 + hh;', 'const back = Math.max(state.distance, hh * 4);'],
  ['pick the farthest hit instead of the nearest',
    'return hits.length ? hits[0].object : null;', 'return hits.length ? hits[hits.length - 1].object : null;'],
  ['picking ignores hidden categories', 'meshes.filter(m => m.visible)', 'meshes'],
  ['double-click on empty space keeps the current zoom',
    'return fitBounds(end, pickedEl ? elementBounds(pickedEl) : modelBounds);', 'return pickedEl ? fitBounds(end, elementBounds(pickedEl)) : end;'],
  ['frame ignores a narrow viewport (aspect)',
    'state.viewHeight = (radius * 2) / Math.min(1, aspect);', 'state.viewHeight = radius * 2;'],
  ['ground grid at mid-height instead of the base',
    'z: bounds.min[2] - extent * 1e-4,', 'z: (bounds.min[2] + bounds.max[2]) / 2,'],
  ['repeat click on the selected element counts as a change',
    'isChanged: String(id) !== String(currentId)', 'isChanged: true'],
  ['gumball: screen y not flipped (Y arrow drags south)',
    'const d = [b.x - a.x, -(b.y - a.y)];', 'const d = [b.x - a.x, b.y - a.y];'],
  ['gumball: rotate ring clockwise-positive',
    'deg = ((t * 180) / Math.PI) * Math.sign(se);', 'deg = ((t * 180) / Math.PI) * -Math.sign(se);'],
  ['gumball: move ignores the 1/2 ft snap',
    'move[k] = isFree ? amount : snapTo(amount, GUMBALL.moveSnap);', 'move[k] = amount;'],
  ['gumball: Esc keeps the previewed drag',
    'cancel() { if (isNew) undoEdit(edits, el.id); else reset(); },', 'cancel() {},'],
  ['gumball: export keeps no-op records',
    'return edits.order.map(k => edits.byId[k]).filter(r => !isIdentity(r));', 'return edits.order.map(k => edits.byId[k]);'],
  ['typed input: inches read as feet (inch conversion broken)',
    'const v = Number(m[2] || 0) + inches / 12;', 'const v = Number(m[2] || 0) + inches;'],
  ['typed input: metric divisor wrong (mm read as cm)',
    'mm: 304.8, cm: 30.48', 'mm: 30.48, cm: 30.48'],
  ['typed input: snapped like a drag',
    "  else { const move = [0, 0, 0]; move[AXIS_INDEX[handle]] = value; d.update({ move }); }", "  else { const move = [0, 0, 0]; move[AXIS_INDEX[handle]] = snapTo(value, GUMBALL.moveSnap); d.update({ move }); }"],
  ['view cube: FRONT and BACK swapped (front camera on the north side)',
    'front: { n: [0, -1, 0],', 'front: { n: [0, 1, 0],'],
  ['view cube: BOTTOM with north down',
    "azimuth = d[2] > 0 ? -90 * DEG : 90 * DEG;", "azimuth = -90 * DEG;"],
  ['walk: mouse look yaw sign flipped (+x turns left)',
    'w.yaw -= dx * WALK.lookRadPerPx;', 'w.yaw += dx * WALK.lookRadPerPx;'],
  ['walk: collision stops at the wall face, not 1 ft before',
    'const allowed = Math.max(0, hit - WALK.stopAt);', 'const allowed = Math.max(0, hit);'],
  ['walk: eye at the floor, not 5.5 ft above it',
    'pos: [x, y, f === null || f === undefined ? z0 + WALK.eye : f + WALK.eye],', 'pos: [x, y, f === null || f === undefined ? z0 + WALK.eye : f],'],
  ['adaptive: one slow second lowers the resolution (shader compile)', 'slowChecks: 2,', 'slowChecks: 1,'],
  ['adaptive: disjoint GPU samples kept',
    'if (isDisjoint || !Number.isFinite(ms) || ms < 0) return false;', 'if (!Number.isFinite(ms) || ms < 0) return false;'],
  ['adaptive: hidden-tab frame gaps count as slow',
    'if (!(gapMs > 0) || gapMs >= ADAPT.gapIgnoreMs) return false;', 'if (!(gapMs > 0)) return false;'],
  ['adaptive: raise ignores the 1.44 x pixel cost of the next step',
    'g * ADAPT.up * ADAPT.up < ADAPT.raiseMs', 'g < ADAPT.raiseMs'],
  ['scope: a function name declared twice in one body (the later one wins, no error)',
    'export function dragTypingStart(key) { return', 'export function dragTypingStart(key) { function fit() {} function fit() {} return'],
  ['clip: perspective near plane fixed at 0.01 (far / near too large, depth fights)',
    'cam.near = Math.max(0.01, state.distance / 1000);', 'cam.near = 0.01;'],
  ['clip: parallel near plane fixed at 0.01',
    'cam.near = Math.max(0.01, back * 1e-4);', 'cam.near = 0.01;'],
  ['clip: parallel far plane cuts the back of the model',
    'cam.far = back * 2 + state.sceneRadius * 2;', 'cam.far = back;'],
  ['flat: down-facing flat meshes are not flipped', 'if (!(nz < 0)) return indices;', 'return indices;'],
  ['flat: a flat mesh is flipped even when it already faces up', 'if (!(nz < 0)) return indices;', 'if (false) return indices;'],
  ['flat: sloped meshes count as flat (tolerance far too large)', '<= xy * 1e-4;', '<= xy * 10;'],
  ['offset: one shared rank for every category', 'return { factor: 1 - rank, units: 1 - rank };', 'return { factor: 1, units: 1 };'],
  ['offset: thin finishes behind thick ones (rank sign flipped)', 'return { factor: 1 - rank, units: 1 - rank };', 'return { factor: 1 + rank, units: 1 + rank };'],
  ['source: Rhino models treated as Revit (Revit hand-off stays shown)', "return sourceApp(data) === 'revit';", 'return true;'],
  ['sim: invalid paths kept instead of dropped and counted',
    'if (r.path) paths.push(r.path);\n    else { dropped++; errors.push({ index, reason: r.error }); }',
    'paths.push(r.path || entry); if (!r.path) { dropped++; errors.push({ index, reason: r.error }); }'],
  ['sim: simulation.enabled false ignored when paths exist',
    'if (cfg.enabled !== undefined) return cfg.enabled;', 'if (cfg.enabled) return true;'],
  ['sim: seeded RNG ignores the seed',
    'let state = hash(seed === undefined ? SIM.defaultSeed : seed);', 'let state = 1;'],
  ['sim: frame(t) seek back does not reset and replay',
    'if (t < sim.clock.time - 1e-9) sim.reset();', 'if (false) sim.reset();'],
  ['sim: accumulator remainder dropped each frame',
    'clock.accumulator -= clock.step;\n    ran++;', 'clock.accumulator = 0;\n    ran++;'],
  ['sim: wait p90 reads the max instead',
    'const p90 = sorted.length ? sorted[Math.ceil(0.9 * sorted.length) - 1] : null;',
    'const p90 = sorted.length ? sorted[sorted.length - 1] : null;'],
  ['traffic: link tolerance 35 ft links opposite lanes',
    'linkToleranceFt: 8,', 'linkToleranceFt: 35,'],
  ['traffic: U-turn links allowed',
    'maxTurnDeg: 100,', 'maxTurnDeg: 180,'],
  ['traffic: stop queues uncapped',
    'queueCap: 3,', 'queueCap: 99,'],
  ['traffic: minor roads unweighted for through traffic',
    'minorWeight: 3,', 'minorWeight: 1,'],
  ['walkthrough: corridor surfaces make walls',
    "if (s.kind === 'corridor') continue; // corridor surfaces make no walls", 'if (false) continue;'],
  ['walkthrough: shared edges are not merged (one wall per room)',
    "const key = [wtKey(a), wtKey(b)].sort().join('|') + '|' + Math.round(s.z * 100);",
    "const key = [wtKey(a), wtKey(b)].sort().join('|') + '|' + Math.round(s.z * 100) + '|' + s.sourceId;"],
  ['walkthrough: partition ends pair nearest only (every other room loses its door)',
    'if (opposite) add(opposite.j);', 'if (false) add(opposite.j);'],
  ['walkthrough: heading eases the long way round on a U-turn',
    'export function angleDelta(a, b) { return wrapAngle(b - a); }',
    'export function angleDelta(a, b) { return b - a; }'],
  ['walkthrough: chase camera steps back through walls (no walkable check)',
    'let clear = walkableAt(model, cand[0], cand[1]);', 'let clear = true;'],
  ['walkthrough: minimap south up (cone disagrees with the view)',
    'layout.originY + (layout.bounds.max[1] - y) * layout.scale',
    'layout.originY + (y - layout.bounds.min[1]) * layout.scale'],
  // Foot traffic mutants run the foot-traffic tests only (4th entry),
  // so the full list does not pay the foot-traffic run 66 times.
  ['foot: no erosion, people walk on the wall line',
    'if (ok) eroded[r * cols + c] = 1;', 'if (true) eroded[r * cols + c] = 1;',
    ['foot-traffic.test.mjs']],
  ['foot: BFS cuts corners diagonally',
    'if (dc && dr && (!ftCellWalkable(grid, c + dc, r) || !ftCellWalkable(grid, c, r + dr))) continue;',
    'if (false) continue;', ['foot-traffic.test.mjs']],
  ['foot: dispatch skips the nearest staffed station',
    'if (stations.length) {\n    const nearest = freeAt(stations[0].index);',
    'if (false) {\n    const nearest = freeAt(stations[0].index);',
    ['foot-traffic.test.mjs']],
  ['foot: med pass spikes on the hour (no CMS spread)',
    'const offsetMin = offsetRng.range(-cfg.tasks.medWindowMinutes,',
    'const offsetMin = 0 * offsetRng.range(-cfg.tasks.medWindowMinutes,',
    ['foot-traffic.test.mjs']],
  ['foot: heat scale at the max cell, not the 98th percentile',
    'heatPercentile: 0.98,', 'heatPercentile: 1,', ['foot-traffic.test.mjs']],
  // Entourage mutants run the entourage tests only.
  ['figures: thigh swing removed',
    'thighDeg: 23,', 'thighDeg: 0,', ['entourage.test.mjs']],
  ['figures: nurse navy swapped for light blue (confused with a gown)',
    "nurse: { primary: '#1b3a6b',", "nurse: { primary: '#7fb3d5',", ['entourage.test.mjs']],
  ['figures: arms swing with the legs, not against them',
    'armLeft: -a * ENTOURAGE.armDeg', 'armLeft: a * ENTOURAGE.armDeg',
    ['entourage.test.mjs']],
  ['figures: override pass keeps rigged meshes visible (AO ghost)',
    'saved.forEach(([m]) => { m.visible = false; });',
    'saved.forEach(([m]) => { m.visible = true; });', ['entourage.test.mjs']],
  ['tour: eye height drops to the floor',
    'eyeHeightFt: 5.2,', 'eyeHeightFt: 0.2,', ['tour-stills.test.mjs']],
  ['tour: record prefers WebM over MP4',
    "const types = ['video/mp4;codecs=avc1.640028',",
    "const types = ['video/webm', 'video/mp4;codecs=avc1.640028',",
    ['tour-stills.test.mjs']],
  ['stills: plan view is not parallel',
    "setNamedView(state, 'top', b);",
    "setNamedView(state, 'perspective', b);", ['tour-stills.test.mjs']],
  ['plan: station read-back ignored',
    'const modelStations = stationsFromPaths(data);',
    'const modelStations = [];', ['plan-presets.test.mjs']],
  ['plan: preset default plan not merged',
    'let cfg = mergeSimConfig(DEFAULT_SIM, presetPlan);',
    'let cfg = mergeSimConfig(DEFAULT_SIM, {});',
    ['plan-presets.test.mjs']],
  ['plan: saved plans do not persist',
    'plans[clean] = footTrafficConfig(null, config);',
    'delete plans[clean];', ['plan-presets.test.mjs']],
  ['foot: avoidance keeps left, not right',
    'const keepRight = Math.max(0, offset) * 0.8;',
    'const keepRight = Math.max(0, -offset) * 0.8;', ['foot-traffic.test.mjs']],
];
const tests = ['orientation.test.mjs', 'camera-input.test.mjs', 'interaction.test.mjs', 'gumball.test.mjs', 'typed.test.mjs', 'viewcube.test.mjs', 'walk.test.mjs', 'adaptive.test.mjs', 'pet.test.mjs', 'scope.test.mjs', 'flat.test.mjs', 'source.test.mjs', 'simulation.test.mjs', 'traffic.test.mjs', 'walkthrough.test.mjs'].map(f => join(here, f));
let survivors = 0;
for (const [name, from, to, only] of MUTANTS) {
  let text = source;
  if (from !== null) {
    const n = source.split(from).length - 1;
    if (n !== 1) throw new Error('Mutation "' + name + '" matched ' + n + ' times; update the table.');
    text = source.replace(from, () => to);
  }
  const file = join(outDir, name.replace(/[^a-z0-9]+/gi, '-') + '.mjs');
  writeFileSync(file, text);
  const runTests = only ? only.map(f => join(here, f)) : tests;
  const run = spawnSync(process.execPath, ['--test', '--test-reporter=tap', ...runTests], {
    env: { ...process.env, AM_CORE_PATH: file }, encoding: 'utf8', cwd: resolve(here, '..'),
  });
  const pass = Number((run.stdout.match(/^# pass (\d+)/m) || [])[1]);
  const fail = Number((run.stdout.match(/^# fail (\d+)/m) || [])[1]);
  const isControl = from === null;
  const ok = isControl ? fail === 0 && pass > 0 : fail > 0;
  if (!ok) survivors++;
  console.log((ok ? 'OK   ' : 'BAD  ') + name.padEnd(52) + ' pass=' + pass + ' fail=' + fail + (isControl ? ' (must be all green)' : ' (must go red)'));
}
console.log(survivors === 0 ? 'All mutants killed; control green.' : survivors + ' mutant(s) survived.');
process.exit(survivors === 0 ? 0 : 1);
