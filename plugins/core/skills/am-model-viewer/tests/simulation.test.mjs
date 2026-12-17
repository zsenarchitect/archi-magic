// Simulation foundation (issue #324, steps 1 and 2): optional element layer,
// optional top-level paths and simulation config, a fixed-step clock with a
// seeded random source, debug.frame(t) stepping, and the shared stats shape.
// Old files with none of the new fields load and stay on demand.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { core } from './load-core.mjs';
import { buildViewerHtml, validateData } from '../../../../../mods/am-model-viewer/viewer/build.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../../../../..');
const TEMPLATE = readFileSync(resolve(root, 'mods/am-model-viewer/viewer/template.html'), 'utf8');
const CORE_SRC = readFileSync(resolve(root, 'mods/am-model-viewer/viewer/viewer-core.mjs'), 'utf8');
const {
  SIM, elementLayer, groupElementsByLayer, normalizePath, normalizePaths, pathsByKind,
  simulationConfig, hasSimulation, createSeededRng, createSimClock, advanceSimClock,
  createSimStats, recordSimEvent, addSimCheck, simStatsSnapshot, createSimulation,
} = core;

const OLD = {
  schema: 'am-bim-viewer/1', units: 'ft', source: { title: 'Old', view: '3D' },
  elements: [{ id: 1, category: 'Walls', name: 'W', params: {}, mesh: { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0], indices: [0, 1, 2] } }],
};
const CAR = { id: 'p1', kind: 'car-path', name: 'Entry', layer: 'Site::Roads', points: [[0, 0], [40, 0, 2]], speedLimit: 15 };

test('old JSON without layer, paths or simulation loads unchanged and stays on demand', () => {
  assert.deepEqual(validateData(OLD), []);
  assert.equal(elementLayer(OLD.elements[0]), null);
  assert.deepEqual(normalizePaths(OLD), { paths: [], dropped: 0, errors: [] });
  assert.equal(hasSimulation(OLD), false);
  const sim = createSimulation({ data: OLD });
  assert.equal(sim.enabled, false);
  assert.equal(sim.advance(1), 0, 'no loop steps without a simulation');
  assert.equal(sim.frame(10).time, 0, 'frame(t) is a no-op without a simulation');
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data: OLD });
  assert.ok(html.includes('"am-bim-viewer/1"'), 'old schema name passes through');
});

test('element layer reads, trims and groups; a non-string layer fails the build check', () => {
  assert.equal(elementLayer({ layer: '  Rooms::Care::Room 101 ' }), 'Rooms::Care::Room 101');
  assert.equal(elementLayer({ layer: '   ' }), null);
  assert.equal(elementLayer({ layer: 7 }), null);
  assert.equal(elementLayer(null), null);
  const groups = groupElementsByLayer([{ id: 1, layer: 'A::Walls' }, { id: 2 }, { id: 3, layer: 'A::Walls' }]);
  assert.deepEqual(Object.keys(groups).sort(), ['', 'A::Walls']);
  assert.equal(groups['A::Walls'].length, 2);
  const bad = { ...OLD, elements: [{ ...OLD.elements[0], layer: 7 }] };
  assert.ok(validateData(bad).some(p => p.includes('"layer" must be a string')));
});

test('paths normalize: z defaults to 0, unknown keys pass through, kinds group', () => {
  const r = normalizePaths({ paths: [CAR, { kind: 'station', points: [[5, 6, 7]] }] });
  assert.equal(r.dropped, 0);
  assert.deepEqual(r.paths[0].points, [[0, 0, 0], [40, 0, 2]]);
  assert.equal(r.paths[0].speedLimit, 15, 'unknown keys pass through for #318');
  assert.equal(pathsByKind(r.paths)['car-path'].length, 1);
  assert.equal(pathsByKind(r.paths).station[0].points.length, 1, 'a 1-point path is a point');
  assert.equal(hasSimulation({ paths: [CAR] }), true, 'valid paths switch the loop on');
});

test('invalid paths are dropped and counted with reasons, never thrown', () => {
  const r = normalizePaths({ paths: [
    CAR,
    { points: [[0, 0], [1, 1]] },                                  // no kind
    { kind: 'car-path', points: [] },                              // no points
    { kind: 'car-path', points: [[0, 0], [NaN, 1]] },             // bad point
    { kind: 'loop', closed: true, points: [[0, 0], [1, 1]] },     // closed, 2 points
    { kind: 'x', points: [[0, 0]], layer: 3 },                     // bad layer
    'not an object',
  ] });
  assert.equal(r.paths.length, 1);
  assert.equal(r.dropped, 6);
  assert.equal(r.errors.length, 6);
  assert.ok(r.errors.every(e => typeof e.reason === 'string' && e.reason.length > 0));
  assert.deepEqual(normalizePaths({ paths: 'nope' }).dropped, 1);
  assert.equal(hasSimulation({ paths: [{ points: [[0, 0]] }] }), false, 'only invalid paths: no loop');
  assert.equal(normalizePath({ kind: 'a', points: [[0, 0]], '__proto__': { x: 1 } }).path.x, undefined);
});

test('simulation config: defaults, clamps, and enabled wins over paths', () => {
  assert.deepEqual(simulationConfig({}), { enabled: undefined, seed: 1, step: SIM.step, speed: 1, startTime: 0 });
  const cfg = simulationConfig({ simulation: { seed: 'ward-a', step: 5, speed: -2, startTime: 3600 } });
  assert.equal(cfg.seed, 'ward-a');
  assert.equal(cfg.step, SIM.maxStep, 'step clamped');
  assert.equal(cfg.speed, 1, 'bad speed falls back');
  assert.equal(cfg.startTime, 3600);
  assert.equal(hasSimulation({ paths: [CAR], simulation: { enabled: false } }), false);
  assert.equal(hasSimulation({ simulation: { enabled: true } }), true);
  assert.ok(validateData({ ...OLD, paths: 'x' }).some(p => p.includes('"paths" must be an array')));
  assert.ok(validateData({ ...OLD, simulation: [] }).some(p => p.includes('"simulation" must be an object')));
  assert.deepEqual(validateData({ ...OLD, paths: [CAR], simulation: { seed: 7 } }), []);
});

test('seeded RNG: same seed, same sequence; reset replays; helpers stay in range', () => {
  const a = createSeededRng(42), b = createSeededRng(42), c = createSeededRng(43);
  const seqA = [a(), a(), a()], seqB = [b(), b(), b()];
  assert.deepEqual(seqA, seqB);
  assert.notDeepEqual(seqA, [c(), c(), c()]);
  a.reset(42);
  assert.deepEqual([a(), a(), a()], seqA, 'reset replays the sequence');
  const s1 = createSeededRng('ward-a'), s2 = createSeededRng('ward-a');
  assert.equal(s1(), s2(), 'string seeds hash the same way');
  const r = createSeededRng(7);
  for (let i = 0; i < 200; i++) {
    const v = r.range(2, 3); assert.ok(v >= 2 && v < 3);
    const n = r.int(1, 6); assert.ok(Number.isInteger(n) && n >= 1 && n <= 6);
    assert.ok(['a', 'b'].includes(r.pick(['a', 'b'])));
  }
  assert.equal(r.pick([]), undefined);
});

test('fixed-step clock: wall time accumulates into whole steps only', () => {
  const clock = createSimClock({ step: 0.1 });
  const seen = [];
  assert.equal(advanceSimClock(clock, 0.05, t => seen.push(t)), 0);
  assert.equal(advanceSimClock(clock, 0.06, t => seen.push(t)), 1);
  assert.deepEqual(seen, [0], 'the step callback gets the time at the start of the step');
  assert.ok(Math.abs(clock.time - 0.1) < 1e-9);
  assert.ok(Math.abs(clock.alpha - 0.1) < 1e-9, 'leftover is the interpolation share');
  assert.equal(advanceSimClock(clock, NaN), 0);
  assert.equal(advanceSimClock(clock, -1), 0);
});

test('spiral guard: owed steps past the cap are dropped and counted', () => {
  const clock = createSimClock({ step: 0.1 });
  const ran = advanceSimClock(clock, 10, () => {});
  assert.equal(ran, SIM.maxStepsPerFrame);
  assert.ok(clock.droppedSteps > 0 && clock.droppedTime > 0);
  assert.ok(clock.accumulator < clock.step, 'only the sub-step remainder stays');
});

function walkerRun(seed) {
  const pos = [0, 0];
  const sim = createSimulation({
    data: { paths: [CAR], simulation: { seed, step: 0.1 } },
    onStep: ({ rng, stats }) => {
      pos[0] += rng.range(0, 1); pos[1] += rng.range(0, 1);
      recordSimEvent(stats, { kind: 'trip', group: 'nurse', wait: rng.range(0, 60), totals: { distanceFt: 10 } });
    },
    onReset: () => { pos[0] = 0; pos[1] = 0; },
  });
  return { sim, pos };
}

test('determinism: same seed and same frame(t) give the same state and stats', () => {
  const one = walkerRun(9), two = walkerRun(9), other = walkerRun(10);
  const r1 = one.sim.frame(10), r2 = two.sim.frame(10), r3 = other.sim.frame(10);
  assert.equal(r1.steps, 100);
  assert.ok(Math.abs(r1.time - 10) < 1e-9);
  assert.deepEqual(one.pos, two.pos);
  assert.deepEqual(r1.stats, r2.stats);
  assert.notDeepEqual(one.pos, other.pos, 'a different seed walks a different run');
  assert.equal(r1.stats.counts.trip, 100);
  assert.equal(r1.stats.totals.distanceFt, 1000);
  assert.equal(r1.stats.byGroup.nurse.counts.trip, 100);
});

test('debug.frame(t): whole steps only, seek back resets and replays, bad t throws', () => {
  const { sim, pos } = walkerRun(9);
  sim.frame(10);
  const atTen = pos.slice();
  const back = sim.frame(5);
  assert.equal(back.steps, 50);
  sim.frame(10);
  assert.deepEqual(pos, atTen, 'replay from the start lands on the same state');
  assert.equal(sim.frame(10.05).steps, 100, 'a t between steps stops at the last whole step');
  assert.throws(() => sim.frame(-1), RangeError);
  assert.throws(() => sim.frame(NaN), RangeError);
});

test('advance and frame(t) agree: wall frames land on the deterministic state', () => {
  const byFrame = walkerRun(9), byWall = walkerRun(9);
  byFrame.sim.frame(2);
  for (let i = 0; i < 20; i++) byWall.sim.advance(0.1);
  assert.deepEqual(byWall.pos, byFrame.pos);
  assert.deepEqual(byWall.sim.get().stats, byFrame.sim.get().stats);
});

test('advance uses the config speed and clamps one wall frame', () => {
  const sim = createSimulation({ data: { simulation: { enabled: true, step: 0.1, speed: 2 } } });
  assert.equal(sim.advance(0.1), 2, '0.1 wall seconds at speed 2 is 2 steps of 0.1');
  const slow = createSimulation({ data: { simulation: { enabled: true, step: 0.1 } } });
  slow.advance(60);
  assert.ok(slow.clock.time <= SIM.maxWallDt + 1e-9, 'a hidden tab does not jump the clock');
});

test('stats shape: counts, totals, waits and checks snapshot as plain data', () => {
  const stats = createSimStats({ seed: 3, step: 0.1 });
  for (let i = 1; i <= 10; i++) recordSimEvent(stats, { kind: 'call', group: 'nurse', wait: i * 10, totals: { distanceFt: 5 } });
  recordSimEvent(stats, { kind: 'arrival', group: 'car' });
  addSimCheck(stats, { id: 'wait-p90', label: 'Wait p90', pass: true, value: 90, limit: 120, unit: 's' });
  addSimCheck(stats, { id: 'wait-p90', pass: false, value: 130, limit: 120, unit: 's' });
  const snap = simStatsSnapshot(stats, createSimClock({ step: 0.1 }));
  assert.equal(snap.schema, 'am-sim-stats/1');
  assert.equal(snap.counts.call, 10);
  assert.equal(snap.totals.distanceFt, 50);
  assert.deepEqual(snap.waits, { count: 10, mean: 55, p90: 90, max: 100 });
  assert.equal(snap.byGroup.car.counts.arrival, 1);
  assert.equal(snap.checks.length, 1, 'a check id replaces, not duplicates');
  assert.equal(snap.checks[0].pass, false);
  assert.deepEqual(JSON.parse(JSON.stringify(snap)), snap, 'snapshot is plain JSON data');
  assert.throws(() => recordSimEvent(stats, { wait: -1 }), TypeError);
  assert.throws(() => addSimCheck(stats, { id: 'x' }), TypeError);
  assert.deepEqual(simStatsSnapshot(createSimStats({})).waits, { count: 0, mean: null, p90: null, max: null });
});

test('template: loop starts only with a simulation; debug.frame and sim hooks exist', () => {
  assert.ok(TEMPLATE.includes('if (!simulation.enabled || simFrozen || simRaf) return;'),
    'the continuous loop is gated on a simulation being present');
  assert.ok(TEMPLATE.includes('debug: { frame:'), '__bim.debug.frame(t) hook');
  assert.ok(TEMPLATE.includes('sim: {'), '__bim.sim hook block');
  assert.ok(TEMPLATE.includes('droppedPaths'), 'dropped paths are loud in the console');
  const data = { ...OLD, elements: [{ ...OLD.elements[0], layer: 'Rooms::Care::Room 101' }], paths: [CAR], simulation: { seed: 7 } };
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data });
  assert.ok(html.includes('Rooms::Care::Room 101'), 'layer passes through the build');
  assert.ok(html.includes('car-path'), 'paths pass through the build');
});
