// Walk-through from plan surfaces (issue #322): walls, doors, cores,
// ceiling, door signs, minimap and a follow camera that does not jump.
// The fixture is a synthetic plan: a corridor, rooms on both sides, a core,
// one elevator, one stair and an exterior outline. No client data.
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
  WALKTHROUGH, walkthroughConfig, planSurfaceKind, surfaceOutlineEdges, buildWalkthrough,
  wallPieces, wallBoxCorners, pairPartitionEnds, walkableAt, spaceAt, signVisible,
  easeFactor, angleDelta, createFollow, followStep, visiblePeople, pickPerson,
  roleColor, minimapLayout, minimapProject, fovConePoints, minimapDrawList,
  elevatorDoorState, walkthroughQuality, followPixelRatio, meanWalkableNormal,
} = core;

let nextId = 1;
const quad = (name, layer, x0, y0, x1, y1, category = 'Generic') => ({
  id: nextId++, category, name, layer, params: {},
  mesh: { vertices: [x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0], indices: [0, 1, 2, 0, 2, 3] },
});
function planData() {
  nextId = 1;
  return {
    schema: 'am-model-viewer/1', units: 'ft', source: { title: 'Synthetic plan' },
    elements: [
      quad('Corridor', 'Plan::Corridor', 0, 20, 70, 28),
      quad('Room 101', 'Plan::Rooms', 0, 0, 20, 20),
      quad('Room 102', 'Plan::Rooms', 20, 0, 40, 20),
      quad('Room 103', 'Plan::Rooms', 40, 0, 60, 20),
      quad('Room 201', 'Plan::Rooms', 0, 28, 30, 48),
      quad('Core', 'Plan::Core', 30, 28, 45, 48),
      quad('Elevator 1', 'Plan::Elevators', 45, 28, 55, 38),
      quad('Stair 1', 'Plan::Stairs', 55, 28, 70, 48),
      quad('Exterior walls', 'Plan::Exterior walls', 0, 0, 70, 48),
    ],
    paths: [{ kind: 'partition', points: [[10, 0, 0], [10, 20, 0]] }],
    simulation: { seed: 7 },
  };
}
const model = buildWalkthrough(planData());
const doorFor = label => model.doors.find(d => d.label === label);

test('classification: room walls are partitions, config layer map wins, old files have no walk-through', () => {
  assert.equal(planSurfaceKind({ layer: 'Plan::Room walls', name: 'x' }), 'partition',
    'a layer called room walls holds partitions, not rooms');
  assert.equal(planSurfaceKind({ layer: 'Rooms::Care::Room 101', name: 'x' }), 'room');
  assert.equal(planSurfaceKind({ category: 'Rooms', name: 'x' }), 'room');
  assert.equal(planSurfaceKind({ layer: 'Plan::Zone A', name: 'Zone' }), null);
  const cfg = walkthroughConfig({ simulation: { walkthrough: { layers: { room: ['Zone A'] } } } });
  assert.equal(planSurfaceKind({ layer: 'Plan::Zone A', name: 'Zone' }, cfg), 'room', 'the layer map wins');
  assert.equal(walkthroughConfig({ simulation: { walkthrough: { clearHeight: -2 } } }).clearHeight,
    WALKTHROUGH.clearHeight, 'bad values fall back');
  const old = { elements: [{ id: 1, category: 'Walls', name: 'W', mesh: { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0], indices: [0, 1, 2] } }] };
  assert.equal(buildWalkthrough(old).available, false, 'no plan surfaces: page stays as it was');
  assert.ok(validateData({ ...old, simulation: { walkthrough: [] } })
    .some(p => p.includes('"simulation.walkthrough" must be an object')));
  assert.deepEqual(validateData(planData()), []);
});

test('walls: shared edges merge once, corridor makes none, partitions become walls, thick pieces have caps', () => {
  assert.equal(model.available, true);
  const shared = model.walls.filter(w => Math.abs(w.a[0] - 20) < 0.01 && Math.abs(w.b[0] - 20) < 0.01
    && Math.min(w.a[1], w.b[1]) === 0 && Math.max(w.a[1], w.b[1]) === 20);
  assert.equal(shared.length, 1, 'the shared edge of Room 101 and 102 is one wall');
  assert.equal(shared[0].sources.length, 2, 'both rooms are named as sources');
  assert.equal(model.walls.filter(w => w.kinds.every(k => k === 'corridor')).length, 0,
    'corridor surfaces make no walls');
  assert.ok(model.walls.some(w => w.kinds.includes('partition')
    && Math.abs(w.a[0] - 10) < 0.01 && Math.abs(w.b[0] - 10) < 0.01), 'the partition line is a wall');
  assert.ok(model.walls.every(w => Math.abs(w.thickness - 5 / 12) < 1e-9
    && w.z0 === 0 && w.z1 === 12), 'about 5 in thick, floor to clear height');
  const box = wallBoxCorners({ a: [0, 0], b: [10, 0], z0: 0, z1: 12, thickness: 5 / 12 });
  assert.equal(box.corners.length, 8);
  assert.equal(box.faces.length, 6, 'two faces, top, bottom and two end caps');
  const ys = box.corners.map(c => c[1]);
  assert.ok(Math.abs(Math.max(...ys) - Math.min(...ys) - 5 / 12) < 1e-9, 'the two faces are 5 in apart');
  // A triangulated L outline merges collinear boundary pieces into long edges.
  const lShape = { mesh: { vertices: [0, 0, 0, 20, 0, 0, 20, 10, 0, 10, 10, 0, 10, 20, 0, 0, 20, 0],
    indices: [0, 1, 2, 0, 2, 3, 0, 3, 5, 3, 4, 5] } };
  const edges = surfaceOutlineEdges(lShape);
  assert.equal(edges.length, 6, 'six outline edges, no triangulation edges');
  assert.ok(edges.some(e => Math.abs(Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]) - 20) < 1e-9));
});

test('doors: one per room on the longest corridor-facing edge, gap with a 7.5 ft head', () => {
  for (const label of ['Room 101', 'Room 102', 'Room 103', 'Room 201']) {
    assert.ok(doorFor(label), label + ' has a door');
  }
  assert.deepEqual(doorFor('Room 101').center, [10, 20]);
  assert.deepEqual(doorFor('Room 201').center, [15, 28], 'centered on the 30 ft corridor edge');
  assert.equal(doorFor('Room 101').head, 7.5);
  assert.equal(doorFor('Room 101').width, 3);
  assert.ok(Math.abs(doorFor('Room 101').normal[1] - 1) < 1e-9, 'normal points into the corridor');
  assert.ok(Math.abs(doorFor('Room 201').normal[1] + 1) < 1e-9);
  assert.deepEqual(model.noDoorRooms, []);
  const heads = wallPieces(model).filter(p => p.kind === 'head');
  assert.ok(heads.some(p => p.z0 === 7.5 && p.z1 === 12
    && Math.abs(Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1]) - 3) < 0.01),
    'a head piece fills above the 3 ft gap');
  // A room with no corridor edge is named, not hidden.
  nextId = 100;
  const cutOff = buildWalkthrough({ elements: [
    quad('Corridor', 'Plan::Corridor', 0, 20, 40, 28),
    quad('Room 900', 'Plan::Rooms', 0, 40, 20, 60),
  ] });
  assert.equal(cutOff.doors.length, 0);
  assert.deepEqual(cutOff.noDoorRooms.map(r => r.label), ['Room 900']);
});

test('partition ends: nearest plus opposite-direction nearest, so no room in the run loses its door', () => {
  const ends = [10, 20, 30, 40].map(x => ({ point: [x, 20], dir: [0, 1] }));
  const { pairs, unpaired } = pairPartitionEnds(ends);
  assert.deepEqual(pairs.map(p => p.center[0]).sort((a, b) => a - b), [15, 25, 35],
    'three fronts from four evenly spaced ends');
  // Two close pairs with a wide room between them: nearest-only pairing
  // pairs the close ends two by two and the wide room gets no door. The
  // opposite-direction neighbour is what adds its front.
  const close = [0, 8, 20, 28].map(x => ({ point: [x, 20], dir: [0, 1] }));
  assert.deepEqual(pairPartitionEnds(close).pairs.map(p => p.center[0]).sort((a, b) => a - b),
    [4, 14, 24], 'the wide room between the close pairs gets a front too');
  assert.deepEqual(unpaired, []);
  // The same plan with one zone surface and partition lines gets front doors.
  nextId = 200;
  const zoned = buildWalkthrough({
    elements: [quad('Corridor', 'Plan::Corridor', 0, 20, 50, 28), quad('Zone', 'Plan::Zone', 0, 0, 50, 20)],
    paths: [2, 10, 22, 30].map(x => ({ kind: 'partition', points: [[x, 0, 0], [x, 20, 0]] })),
  });
  assert.deepEqual(zoned.doors.map(d => d.center[0]).sort((a, b) => a - b), [6, 16, 26],
    'the wide room between the close partition pairs gets a door');
  assert.ok(zoned.walls.some(w => w.kinds.includes('partition-front')), 'the room front is a wall');
  assert.ok(wallPieces(zoned).filter(p => p.kind === 'head').length >= 3, 'each front door has a head');
});

test('elevator: steel door pair on the lobby face only; stairs: door and two flights', () => {
  assert.equal(model.elevators.length, 1);
  const car = model.elevators[0];
  assert.deepEqual(car.center, [50, 28], 'on the corridor (lobby) face');
  assert.equal(car.panels.length, 2, 'a pair of sliding steel panels');
  assert.ok(car.panels.every(p => Math.abs(p.width - 1.75) < 1e-9));
  assert.ok(!model.openings.some(o => Math.abs(o.center[1] - 38) < 0.01),
    'the shaft face away from the lobby stays a plain wall');
  assert.equal(model.stairs.length, 1);
  assert.equal(model.stairs[0].flights.length, 2, 'two flights');
  assert.ok(model.stairs[0].flights.every(f => f.steps.length >= 10));
  const top = Math.max(...model.stairs[0].flights[1].steps.map(s => s.z1));
  assert.ok(Math.abs(top - 15) < 0.01, 'two flights rise one floor-to-floor');
  assert.ok(doorFor('Stair 1'), 'the stair has a door');
});

test('elevator cycle: open 1.2 s, hold 4-7 s, close 1.2 s, away 15-40 s, seeded', () => {
  assert.equal(elevatorDoorState(0, 0, 7).phase, 'opening');
  assert.ok(Math.abs(elevatorDoorState(0.6, 0, 7).open - 0.5) < 1e-9);
  const hold = elevatorDoorState(2, 0, 7);
  assert.equal(hold.phase, 'hold');
  assert.equal(hold.open, 1);
  assert.ok(hold.hold >= 4 && hold.hold <= 7 && hold.away >= 15 && hold.away <= 40);
  assert.deepEqual(elevatorDoorState(30, 0, 7), elevatorDoorState(30, 0, 7), 'same time, same state');
  const phases = new Set();
  for (let t = 0; t < 120; t += 0.5) phases.add(elevatorDoorState(t, 0, 7).phase);
  assert.deepEqual([...phases].sort(), ['away', 'closing', 'hold', 'opening']);
});

test('ceiling at the clear height from the floor surfaces; signs are wall planes with HTML-tag anchors', () => {
  assert.equal(model.ceiling.z, 12, '12 ft clear');
  assert.ok(model.ceiling.triangles.length > 0);
  assert.ok(model.ceiling.triangles.every(t => t.every(p => p[2] === 12)));
  const sign = model.signs.find(s => s.text === 'Room 101');
  assert.ok(sign, 'a sign over the door');
  assert.ok(Math.abs(sign.center[0] - 10) < 0.01 && sign.center[1] > 20 && sign.center[1] < 20.5,
    'mounted on the corridor face of the wall');
  assert.ok(Math.abs(sign.center[2] - 8.2) < 1e-9, 'over the 7.5 ft door head');
  assert.ok(Math.abs(sign.normal[1] - 1) < 1e-9);
  const mean = meanWalkableNormal(model, [10, 20], [0, -1]);
  assert.ok(mean[1] > 0.9, 'the mean walkable direction points into the corridor');
  assert.equal(signVisible(sign, [10, 26, 5.5], [0, -1, 0], false), true, 'readable from the corridor');
  assert.equal(signVisible(sign, [10, 10, 5.5], [0, 1, 0], false), false, 'not through the wall');
  assert.equal(signVisible(sign, [10, 20, 80], [0, 0, -1], true), true, 'readable in plan from above');
});

test('walkable cells: corridor and door thresholds, not rooms', () => {
  assert.equal(walkableAt(model, 10, 24), true, 'corridor');
  assert.equal(walkableAt(model, 10, 10), false, 'inside a room');
  assert.equal(walkableAt(model, 10, 20), true, 'door threshold');
  assert.equal(walkableAt(model, -5, 24), false, 'outside the plan');
  assert.equal(spaceAt(model, 10, 10).label, 'Room 101');
  assert.equal(spaceAt(model, 10, 24), null, 'corridor is not a parked space');
});

test('follow camera: chase behind the heading, parked at the door inside a room', () => {
  const person = { id: 'p1', role: 'nurse', pos: [30, 24, 0], heading: 0 };
  const follow = createFollow(person, model);
  assert.deepEqual(follow.pos, [22, 24, 5.5], '8 ft behind, at eye height');
  assert.equal(follow.parked, false);
  person.pos = [10, 10, 0];
  for (let i = 0; i < 180; i++) followStep(follow, person, 1 / 60, model);
  assert.equal(follow.parked, true, 'inside Room 101 the camera parks at the door');
  assert.ok(Math.abs(follow.pos[0] - 10) < 0.1 && Math.abs(follow.pos[1] - 24) < 0.1,
    'parked on the corridor side of the door: ' + follow.pos);
  assert.ok(Math.abs(follow.target[1] - 10) < 0.1, 'still looking at the person');
});

test('follow camera does not jump: frame-rate independent easing, short-way heading, turn cap', () => {
  assert.ok(Math.abs(easeFactor(1 / 30, 4) - (1 - (1 - easeFactor(1 / 60, 4)) ** 2)) < 1e-12,
    'two half frames ease as far as one whole frame');
  assert.ok(Math.abs(angleDelta(170 * Math.PI / 180, -170 * Math.PI / 180) - 20 * Math.PI / 180) < 1e-12,
    'a U-turn eases 20 degrees the short way, not 340');
  const person = { id: 'p2', role: 'nurse', pos: [35, 24, 0], heading: Math.PI * 0.95 };
  const follow = createFollow(person, model);
  person.heading = -Math.PI * 0.95; // instant U-turn in the data
  let prev = follow.heading, prevPos = follow.pos.slice();
  for (let i = 0; i < 120; i++) {
    followStep(follow, person, 1 / 60, model);
    assert.ok(Math.abs(angleDelta(prev, follow.heading)) <= WALKTHROUGH.turnRateCap / 60 + 1e-9,
      'turn rate is capped');
    assert.ok(Math.hypot(follow.pos[0] - prevPos[0], follow.pos[1] - prevPos[1]) < 0.5,
      'the camera pose never jumps in one frame');
    prev = follow.heading; prevPos = follow.pos.slice();
  }
  assert.ok(Math.abs(angleDelta(follow.heading, person.heading)) < 0.05, 'heading settles on the new course');
});

test('chase camera steps back only over walkable cells', () => {
  const person = { id: 'p3', role: 'nurse', pos: [30, 24, 0], heading: 0 };
  const follow = createFollow(person, model);
  person.pos = [1, 24, 0]; // at the west end; 8 ft behind is outside the plan
  for (let i = 0; i < 180; i++) followStep(follow, person, 1 / 60, model);
  assert.equal(walkableAt(model, follow.wantedPos[0], follow.wantedPos[1]), true,
    'the wanted pose stays on walkable cells: ' + follow.wantedPos);
  assert.ok(follow.pos[0] >= 0 && follow.pos[0] < 3, 'camera eased to the corridor end, not through the wall');
});

test('picking: nearest person to the ray within 18 px at their distance', () => {
  const people = [
    { id: 'near-ray', role: 'nurse', pos: [20, 0.2, 0], heading: 0 },
    { id: 'far-off', role: 'doctor', pos: [20, 4, 0], heading: 0 },
    { id: 'behind', role: 'doctor', pos: [-5, 0, 0], heading: 0 },
  ];
  const hit = pickPerson(people, [0, 0, 3], [1, 0, 0], { viewportHeightPx: 800, fovDeg: 70 });
  assert.equal(hit.person.id, 'near-ray');
  assert.ok(hit.pixelDistance <= 18);
  assert.equal(pickPerson(people, [0, 30, 3], [1, 0, 0], { viewportHeightPx: 800, fovDeg: 70 }), null,
    'nobody within 18 px of this ray');
  const planHit = pickPerson(people, [20, -10, 3], [0, 1, 0], { worldPerPixel: 0.05 });
  assert.equal(planHit.person.id, 'near-ray', 'plan picking uses the parallel scale');
});

test('people within 3 ft of an eye-level camera are not drawn', () => {
  const people = [{ id: 'a', pos: [10, 24, 0] }, { id: 'b', pos: [20, 24, 0] }];
  assert.deepEqual(visiblePeople(people, [11, 24, 5.5]).map(p => p.id), ['b']);
  assert.equal(visiblePeople(people, null).length, 2);
});

test('minimap: north up, corridors and walls, role dots, call rings, camera cone', () => {
  const layout = minimapLayout(model.bounds, 612, 440, 16);
  const ne = minimapProject(layout, 70, 48), sw = minimapProject(layout, 0, 0);
  assert.ok(ne[0] > sw[0] && ne[1] < sw[1], 'east is right and north is up');
  const cone = fovConePoints([30, 24], 0, 70, 18);
  assert.deepEqual(cone[0], [30, 24]);
  assert.ok(cone.slice(1).every(p => p[0] > 30), 'heading east: the cone opens east');
  const list = minimapDrawList(model,
    [{ id: 'p1', role: 'nurse', pos: [30, 24, 0] }, { id: 'p2', role: 'doctor', pos: [10, 10, 0] }],
    [{ id: 'c1', pos: [10, 12, 0] }],
    { pos: [22, 24, 5.5], heading: 0, fovDeg: 70 }, layout, 1);
  assert.equal(list.corridors.length, 1);
  assert.equal(list.walls.length, model.walls.length);
  assert.equal(list.people.length, 2);
  assert.notEqual(list.people[0].color, list.people[1].color, 'roles read by colour');
  assert.equal(roleColor('nurse'), roleColor('nurse'), 'a role keeps its colour');
  assert.equal(list.calls.length, 1);
  assert.ok(list.calls[0].radius >= 6 && list.calls[0].radius <= 9, 'a call is a ring');
  assert.ok(list.cone.length > 2 && list.camera.at[0] < list.people[0].at[0],
    'the cone apex sits behind the followed person, opening toward them');
});

test('eye-level quality: MSAA on, no SMAA or AO pass in this viewer, supersample with headroom', () => {
  assert.deepEqual(walkthroughQuality(), { msaa: true, smaa: false, ambientOcclusion: false,
    shadows: false, supersampleCap: 1.6 });
  assert.equal(followPixelRatio(1, 1, 5), 1.6, 'headroom raises a 1x display to 1.6x');
  assert.equal(followPixelRatio(1, 1, 30), 1, 'slow frames drop back to the adaptive ratio');
  assert.equal(followPixelRatio(1, 0.8, null), 0.8, 'no GPU time: no supersampling');
  assert.equal(followPixelRatio(2, 1, 5), 2, 'a 2x display stays at the cap');
});

test('template: follow button, minimap in the right column, signs as HTML tags, hooks', () => {
  assert.ok(TEMPLATE.includes('id="followbtn"'), 'follow button');
  assert.ok(TEMPLATE.includes('id="minimapsec"'), 'minimap section in the right column');
  assert.ok(TEMPLATE.includes('id="minimap"'), 'minimap canvas');
  assert.ok(TEMPLATE.includes("d.className = 'tag doorsign'"), 'door signs are HTML tags, not sprites');
  assert.ok(!TEMPLATE.includes('THREE.Sprite'), 'no sprites in the page');
  assert.ok(TEMPLATE.includes('renderer.shadowMap.enabled = false'), 'no wall or ceiling shadows');
  assert.ok(TEMPLATE.includes('wtGroup.visible = planShellVisible({ following: !!wtFollow'), 'walls follow the eye-level rule');
  assert.ok(TEMPLATE.includes('walkthrough: {'), '__bim.walkthrough hook block');
  assert.ok(TEMPLATE.includes('debugAim:'), 'test camera trick hook');
  assert.ok(TEMPLATE.includes('visiblePeople(wtPeople'), 'near-camera people are hidden');
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data: planData() });
  assert.ok(html.includes('Room 101'), 'plan data passes through the build');
});
