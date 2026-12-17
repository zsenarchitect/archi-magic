// Site traffic (issue #318): the Car Paths layer convention, the lane
// network, trips and manoeuvres, stall rows, and the five headless checks
// on a synthetic sample site. No rendering.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { core } from './load-core.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const SAMPLE = JSON.parse(readFileSync(resolve(here, 'scenes/sample-site.json'), 'utf8'));
const {
  CAR_PATH_KINDS, TRAFFIC, KENNEY_HANDOFF, parseCarPathLayer, carPathKind,
  buildTrafficNetwork, findTrafficRoute, projectOnLane, generateStallRows,
  stallCompanionPaths, leastSquaresSpine, createTrafficSim, vehicleModelScale,
} = core;

test('the layer convention: ten kinds, public names, unknown kinds named', () => {
  assert.deepEqual(CAR_PATH_KINDS, [
    'City Road', 'Site Road', 'Parking', 'Drop-off', 'EM Self-drive',
    'Ambulance', 'Loading', 'Parked', 'Parked Truck', 'Helipad',
  ]);
  assert.deepEqual(parseCarPathLayer('Site::Car Paths::City Road'), { kind: 'City Road' });
  assert.deepEqual(parseCarPathLayer('Car Path - Ambulance'), { kind: 'Ambulance' });
  assert.deepEqual(parseCarPathLayer('Site::Car Paths::Golf Cart'), { unknown: 'Golf Cart' });
  assert.equal(parseCarPathLayer('Option A::Walls'), null);
  assert.equal(carPathKind({ kind: 'Loading', points: [[0, 0]] }), 'Loading');
  assert.equal(carPathKind({ kind: 'car-path', layer: 'Car Path - Parking' }), 'Parking');
  assert.equal(TRAFFIC.linkToleranceFt, 8);
  assert.equal(TRAFFIC.maxTurnDeg, 100);
  assert.equal(TRAFFIC.queueCap, 3);
});

test('network: 8 ft links, turns over 100 degrees refused, edge entries and exits', () => {
  const net = buildTrafficNetwork(SAMPLE.paths);
  assert.deepEqual(net.entries.sort(), ['city-east', 'city-west']);
  assert.deepEqual(net.exits.sort(), ['city-east', 'city-west']);
  assert.ok(net.links.some(l => l.from === 'city-east' && l.to === 'drop-lane'),
    'a lane that starts on the main road is fed by it');
  assert.ok(net.links.some(l => l.from === 'drop-lane' && l.to === 'city-west'),
    'a lane that ends on another curve links onto it');
  // A lane that ends 20 ft from a curve does not link. A U-turn link is refused.
  const far = buildTrafficNetwork([
    { id: 'a', kind: 'City Road', points: [[0, 0], [100, 0]] },
    { id: 'b', kind: 'Site Road', points: [[100, 20], [100, 120]] },
    { id: 'c', kind: 'Site Road', points: [[60, 4], [0, 4]] },
  ]);
  assert.ok(!far.links.some(l => l.to === 'b'), '20 ft is past the 8 ft tolerance');
  assert.ok(far.refused.some(r => r.from === 'c' && r.turnDeg > 100),
    'the link back along the main road turns more than 100 degrees');
  assert.ok(!far.links.some(l => l.from === 'c' && l.to === 'a'));
});

test('each curve is one-way, and through routes weight minor roads', () => {
  const net = buildTrafficNetwork([
    { id: 'main', kind: 'City Road', points: [[0, 0], [300, 0], [300, 200]] },
    { id: 'minor', kind: 'Site Road', points: [[100, 0], [295, 185]] },
    { id: 'out', kind: 'City Road', points: [[300, 200], [420, 200]] },
  ]);
  const weighted = findTrafficRoute(net, { laneId: 'main', s: 0 }, { exit: true },
    { tripKind: 'through' });
  assert.ok(weighted.segments.every(s => s.kind !== 'Site Road'),
    'the weighted route stays on the main road');
  const plain = findTrafficRoute(net, { laneId: 'main', s: 0 }, { exit: true },
    { tripKind: 'through', minorWeight: 1 });
  assert.ok(plain.segments.some(s => s.kind === 'Site Road'),
    'without the weight the minor shortcut wins');
  assert.equal(findTrafficRoute(net, { laneId: 'out', s: 0 },
    { laneId: 'main', s: 0 }, {}), null, 'no route runs against a drawn direction');
});

test('a stop point projects onto the lane segment, not the nearest vertex', () => {
  const net = buildTrafficNetwork(SAMPLE.paths);
  const stop = net.stops.find(s => s.kind === 'Drop-off');
  assert.deepEqual(stop.projPoint, [0, 60, 0]);
  const lane = net.laneById['drop-lane'];
  const proj = projectOnLane(lane, [10, 66, 0]);
  assert.ok(Math.abs(proj.point[0] - 10) < 1 && Math.abs(proj.point[1] - 60) < 1);
});

test('stall rows: least squares spine, pavement only, off sidewalks, companion shape', () => {
  const spine = leastSquaresSpine([[0, 1], [50, -1], [100, 1]]);
  assert.ok(Math.abs(spine.dir[1]) < 0.05, 'the spine fits the trace, not one segment');
  const stalls = generateStallRows({
    traces: [{ points: [[0, 0], [90, 0]], width: 6, side: 1 }],
    pavement: [[[-10, -5], [100, -5], [100, 40], [-10, 40]]],
    sidewalks: [[[36, 4], [54, 4], [54, 30], [36, 30]]],
  });
  assert.ok(stalls.length >= 6, 'a row of stalls along the walk');
  assert.ok(stalls.every(s => s.center[1] > 10), 'offset past the walk edge');
  assert.ok(stalls.every(s => s.center[0] < 36 || s.center[0] > 54),
    'stalls on the sidewalk are dropped');
  const offPavement = generateStallRows({
    traces: [{ points: [[0, 0], [90, 0]], width: 6, side: 1 }],
    pavement: [[[-10, -5], [40, -5], [40, 40], [-10, 40]]],
  });
  assert.ok(offPavement.every(s => s.corners.every(c => c[0] <= 40)),
    'only stalls fully on pavement stay');
  const companion = stallCompanionPaths(stalls, 'Site::Car Paths::Parked');
  assert.equal(companion[0].kind, 'Parked');
  assert.equal(companion[0].layer, 'Site::Car Paths::Parked');
  assert.equal(companion[0].points.length, 1);
  assert.ok(Number.isFinite(companion[0].heading) && companion[0].stall.length === 4);
});

test('manoeuvres run: ambulance flashing, delivery, parking, helicopter', () => {
  const sim = createTrafficSim({ data: SAMPLE, seed: 7 });
  let flashing = false, parked = false, heliWait = false, deliveryDwell = false;
  for (let t = 0; t < 300; t += 0.1) {
    sim.step(0.1);
    const snap = sim.get();
    flashing = flashing || snap.cars.some(c => c.trip === 'ambulance' && c.flashing);
    parked = parked || snap.cars.some(c => c.trip === 'parking' && c.state === 'dwell');
    deliveryDwell = deliveryDwell ||
      snap.cars.some(c => c.trip === 'delivery' && c.state === 'dwell');
    heliWait = heliWait || (snap.helicopter && snap.helicopter.phase === 'wait');
  }
  assert.ok(flashing, 'the ambulance waits in the bay with flashing lights');
  assert.ok(parked, 'parking cars pull in and stay');
  assert.ok(deliveryDwell, 'the delivery truck unloads at the dock');
  assert.ok(heliWait, 'the helicopter lands, waits and leaves');
  const byGroup = sim.get().stats.byGroup;
  for (const trip of ['through', 'drop-off', 'em', 'parking', 'ambulance', 'delivery']) {
    assert.ok(byGroup[trip].counts.exit > 0, trip + ' cars leave at an exit');
  }
});

test('the queue cap gates spawns before one stop', () => {
  const sim = createTrafficSim({
    data: SAMPLE, seed: 3,
    config: { intervals: { through: 9999, 'drop-off': 1, em: 9999, parking: 9999,
      ambulance: 9999, delivery: 9999, helicopter: 9999 },
      dwells: { 'drop-off': 60 } },
  });
  for (let t = 0; t < 120; t += 0.1) sim.step(0.1);
  const check = sim.get().checks.find(c => c.id === 'queue-bounded');
  assert.ok(check.pass && check.value <= 3, 'at most 3 cars before the stop');
});

test('the five headless checks pass on the sample site over 10 minutes', () => {
  const sim = createTrafficSim({ data: SAMPLE, seed: 7 });
  for (let t = 0; t < 600; t += 0.1) sim.step(0.1);
  const snap = sim.get();
  assert.equal(snap.stats.schema, 'am-sim-stats/1');
  assert.deepEqual(snap.checks.map(c => c.id),
    ['exits-only', 'no-stuck', 'queue-bounded', 'main-road', 'heading']);
  for (const check of snap.checks) {
    assert.ok(check.pass, check.id + ' value ' + check.value + ' limit ' + check.limit);
  }
  assert.ok(snap.stats.counts.spawn > 100 && snap.stats.counts.exit > 100);
});

test('the same seed repeats, and box cars are the unbundled fallback', () => {
  const run = () => {
    const sim = createTrafficSim({ data: SAMPLE, seed: 11 });
    for (let t = 0; t < 120; t += 0.1) sim.step(0.1);
    return sim.get().cars;
  };
  assert.deepEqual(run(), run());
  assert.equal(KENNEY_HANDOFF.bundled, false);
  assert.deepEqual(vehicleModelScale([1, 1, 2], 'through'), [15, 6, 2.5],
    'a supplied model scales per axis to real size');
});
