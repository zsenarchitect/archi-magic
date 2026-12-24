// Foot traffic (issue #321): surface walking, doors from geometry, a
// role rulebook engine with a configurable operating plan, dispatch,
// care teams, elevators, the efficiency card, heat map data and
// avoidance. The fixture is a synthetic hospital floor: a lobby with
// two elevators, corridors both ways, patient rooms, a station room,
// imaging and MEP. No client data.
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
  FOOT_TRAFFIC, DEFAULT_SIM, FOOT_TRAFFIC_PRESETS, mergeSimConfig,
  footTrafficConfig, isFootTrafficSurface, footSurfaceKind,
  buildWalkableGrid, nearestWalkableCell, routeOnGrid, findFootDoor,
  kMeansCareTeams, chooseDispatch, chooseAvoidanceHeading, heatScale,
  countAtHour, peopleByHour, rulebookText, buildFootTrafficModel,
  createFootTrafficSim, hasSimulation,
} = core;

let nextId = 1;
const quad = (name, layer, x0, y0, x1, y1, extra = {}) => ({
  id: nextId++, category: 'Generic', name, layer, params: {},
  mesh: { vertices: [x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0],
    indices: [0, 1, 2, 0, 2, 3] }, ...extra,
});
// Walkable outlines of the fixture, for the independent position check.
const WALKABLE_RECTS = [[0, 36, 68, 44], [68, 32, 92, 48], [92, 36, 160, 44],
  [76, 48, 84, 52]];
function planData(foot = {}) {
  nextId = 1;
  const elements = [
    quad('Corridor west', 'Plan::Corridor', 0, 36, 68, 44),
    quad('Lobby', 'Plan::Lobby', 68, 32, 92, 48),
    quad('Corridor east', 'Plan::Corridor', 92, 36, 160, 44),
    quad('Passage', 'Plan::Passage', 76, 48, 84, 52),
  ];
  for (let i = 0; i < 8; i++) {
    elements.push(quad('Room ' + (101 + i), 'Plan::Rooms', i * 20, 16, i * 20 + 20, 36));
  }
  for (const x of [0, 20, 40, 100, 120, 140]) {
    elements.push(quad('Room N' + x, 'Plan::Rooms', x, 44, x + 20, 64));
  }
  elements.push(quad('Elevator 1', 'Plan::Elevators', 68, 48, 80, 60));
  elements.push(quad('Elevator 2', 'Plan::Elevators', 84, 48, 92, 60));
  elements.push(quad('Nurse station', 'Plan::Support', 52, 44, 68, 60));
  elements.push(quad('Imaging', 'Plan::Imaging', 92, 44, 100, 60));
  elements.push(quad('MEP', 'Plan::MEP', 80, 52, 84, 64));
  // Fat-line trap: an edge line below the floor, isMesh true in three.js.
  elements.push({ id: nextId++, category: 'Generic', name: 'Edge',
    layer: 'Plan::Corridor', isLineSegments2: true,
    material: { type: 'LineMaterial' }, params: {},
    mesh: { vertices: [0, 36, -5, 160, 36, -5, 160, 44, -5, 0, 44, -5],
      indices: [0, 1, 2, 0, 2, 3] } });
  return { schema: 'am-model-viewer/1', units: 'ft',
    source: { title: 'Synthetic floor' }, elements,
    simulation: { seed: 7, footTraffic: { enabled: true, ...foot } } };
}
const runHours = (sim, hours, sample) => {
  // One schedule hour is 360 real seconds at the 10x clock.
  for (let t = 0; t < hours * 360; t += 10) {
    sim.step(10);
    if (sample) sample(sim);
  }
  return sim.card();
};

test('surfaces: walkable layers, destinations, fat lines filtered, floor from surface tops', () => {
  const data = planData();
  assert.equal(footSurfaceKind(data.elements[0]), 'corridor');
  assert.equal(footSurfaceKind(data.elements[1]), 'lobby');
  assert.equal(footSurfaceKind(data.elements[3]), 'passage');
  const line = data.elements[data.elements.length - 1];
  assert.equal(isFootTrafficSurface(line), false, 'LineSegments2 is not floor');
  assert.equal(isFootTrafficSurface({ ...line, isLineSegments2: false,
    isLine2: true, material: null }), false, 'Line2 is not floor');
  assert.equal(isFootTrafficSurface({ ...line, isLineSegments2: false,
    material: { type: 'LineMaterial' } }), false, 'LineMaterial is not floor');
  const model = buildFootTrafficModel(data);
  assert.equal(model.available, true);
  assert.equal(model.floorZ, 0, 'the line at z=-5 does not pull the floor down');
  assert.equal(model.filteredLines, 1);
  assert.equal(model.rooms.length, 14);
  assert.deepEqual(model.destinations.filter(d => d.kind !== 'room')
    .map(d => d.kind).sort(), ['elevator', 'elevator', 'imaging', 'mep', 'support']);
  assert.deepEqual(model.noDoor, []);
  assert.equal(hasSimulation(data), true, 'a foot-traffic plan switches the loop on');
  assert.deepEqual(validateData(data), []);
  assert.ok(validateData({ ...data, simulation: { footTraffic: [] } })
    .some(p => p.includes('"simulation.footTraffic" must be an object')));
  const old = { elements: [{ id: 1, category: 'Walls', name: 'W',
    mesh: { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0], indices: [0, 1, 2] } }] };
  assert.equal(buildFootTrafficModel(old).available, false);
  assert.equal(createFootTrafficSim({ data: old }).enabled, false);
});

test('grid: 2 ft rasterize, erode one cell, BFS with no corner cutting, LOS straighten', () => {
  const model = buildFootTrafficModel(planData());
  const grid = model.grid;
  assert.equal(grid.cellSize, 2);
  assert.equal(grid.eroded, true);
  // Corridor rows at y=37 and y=43 erode away outside the lobby.
  const cellAt = (x, y) => {
    const c = Math.floor((x - grid.origin[0]) / 2);
    const r = Math.floor((y - grid.origin[1]) / 2);
    return grid.cells[r * grid.cols + c];
  };
  assert.equal(cellAt(10, 37), 0, 'eroded off the wall');
  assert.equal(cellAt(10, 39), 1);
  assert.equal(cellAt(10, 41), 1);
  assert.equal(cellAt(10, 43), 0, 'eroded off the wall');
  const route = routeOnGrid(grid, [5, 40], [155, 40]);
  assert.ok(route && route.length > 140 && route.length < 175);
  assert.ok(route.points.length <= 6, 'line of sight straightens the route');
  // No corner cutting: a diagonal step needs both side cells walkable.
  const corner = { origin: [0, 0], cellSize: 2, cols: 3, rows: 3,
    cells: new Uint8Array([1, 0, 0, 0, 1, 0, 0, 0, 1]), raw: null, kindAt: [] };
  assert.equal(routeOnGrid(corner, [1, 1], [5, 5]), null,
    'the diagonal through a corner is refused');
  const open = { ...corner, cells: new Uint8Array(9).fill(1) };
  assert.ok(routeOnGrid(open, [1, 1], [5, 5]));
  assert.ok(nearestWalkableCell(grid, [70, 36]).center[1] >= 37);
});

test('doors: 3 ft outside the midpoint, longest corridor edge, partition strips centred', () => {
  const model = buildFootTrafficModel(planData());
  const room = model.rooms.find(r => r.label === 'Room 101');
  assert.deepEqual(room.door, [10, 36], 'midpoint of the 20 ft corridor edge');
  assert.ok(room.cell[1] > 36 && room.cell[1] < 44, 'goal is the nearest walkable cell');
  const elevator = model.elevators[0];
  assert.equal(elevator.door[1], 48, 'elevator door faces the lobby');
  // A short edge facing the corridor loses to the long edge.
  nextId = 500;
  const zoned = {
    elements: [
      quad('Corridor', 'Plan::Corridor', 0, 20, 50, 28),
      quad('Zone', 'Plan::Zone', 0, 0, 50, 20),
    ],
    paths: [2, 10, 22, 30].map(x => ({ kind: 'partition',
      points: [[x, 0, 0], [x, 20, 0]] })),
    simulation: { footTraffic: { enabled: true } },
  };
  const fronts = buildFootTrafficModel(zoned);
  assert.deepEqual(fronts.rooms.map(r => r.door[0]).sort((a, b) => a - b), [6, 16, 26],
    'doors centred between partition ends, wide room included');
  const surface = { edges: [{ a: [0, 0], b: [10, 0] }, { a: [10, 0], b: [10, 30] }],
    center: [5, 15] };
  const walk = [{ kind: 'corridor', polygons: [[[0, -10], [20, -10], [20, -1], [0, -1]],
    [[13, 0], [20, 0], [20, 30], [13, 30]]] }];
  const door = findFootDoor(surface, walk, null);
  assert.deepEqual(door.center, [10, 15], 'the longest corridor edge wins');
});

test('config: DEFAULT_SIM sources, objects merge, arrays replace, rulebook from numbers', () => {
  assert.equal(DEFAULT_SIM.calls.perPatientDay, 6.43);
  assert.equal(DEFAULT_SIM.tasks.medWindowMinutes, 60);
  assert.equal(DEFAULT_SIM.alarms.monitoredShare, 0.4);
  assert.equal(DEFAULT_SIM.alarms.proneShare, 0.25);
  assert.equal(DEFAULT_SIM.alarms.proneAlarmShare, 0.71);
  const merged = mergeSimConfig(DEFAULT_SIM, {
    label: 'Lean plan', calls: { perPatientDay: 12 },
    staffing: { counts: { visitor: [[0, 24, 2]] } },
  });
  assert.equal(merged.calls.perPatientDay, 12);
  assert.equal(merged.calls.answerMinutes.length, 2, 'objects merge');
  assert.deepEqual(merged.staffing.counts.visitor, [[0, 24, 2]], 'arrays replace');
  assert.equal(DEFAULT_SIM.calls.perPatientDay, 6.43, 'the base plan is not changed');
  const text = rulebookText(merged, 14).join('\n');
  assert.ok(text.includes('Lean plan'));
  assert.ok(text.includes('12 calls per patient-day'), 'rulebook reads the new number');
  assert.ok(text.includes('+/-60 min'));
  assert.ok(text.includes('40% of beds monitored'));
  assert.ok(text.includes('14 patient rooms'));
  const cfg = footTrafficConfig(planData({ startHour: 14 }), { label: 'Page plan' });
  assert.equal(cfg.startHour, 14);
  assert.equal(cfg.label, 'Page plan', 'page overrides win over the file');
  assert.equal(countAtHour([[10, 13, 8], [13, 17, 14]], 14), 14);
  assert.equal(countAtHour([[22, 6, 3]], 2), 3, 'ranges wrap midnight');
  const timeline = peopleByHour({}, 90);
  assert.equal(timeline.length, 24);
  assert.ok(timeline[14].total > timeline[2].total, 'day is busier than night');
  assert.deepEqual(FOOT_TRAFFIC_PRESETS.hospital.roles,
    ['nurse', 'doctor', 'visitor', 'patient', 'support', 'wheelchair']);
  for (const id of ['office', 'school', 'lab', 'transit']) {
    assert.ok(FOOT_TRAFFIC_PRESETS[id].roles.length >= 3,
      id + ' preset has content (issue #324)');
    assert.ok(FOOT_TRAFFIC_PRESETS[id].agenda, id + ' agenda');
  }
});

test('care teams: k-means seeded at far ends, station tint surface and tag', () => {
  const rooms = [0, 10, 20, 100, 110, 120].map((x, i) => ({
    id: 'r' + i, center: [x, 0] }));
  const teams = kMeansCareTeams(rooms, 2);
  assert.equal(teams.length, 2);
  const seeds = teams.map(t => t.seed[0]).sort((a, b) => a - b);
  assert.ok(seeds[0] <= 20 && seeds[1] >= 100, 'seeds at the far ends: ' + seeds);
  assert.deepEqual(teams.map(t => t.rooms.length).sort(), [3, 3]);
  const model = buildFootTrafficModel(planData({ stationRoomsPerTeam: 7 }));
  assert.equal(model.stations.length, 2, 'one station per care team');
  assert.ok(model.stations.every(s => s.tag && s.tag.text === s.label));
  assert.ok(model.stations.some(s => s.surfaceId !== null),
    'a station room is named for the tint');
  const numbers = model.rooms.map(r => r.number).sort((a, b) => a - b);
  assert.deepEqual(numbers, Array.from({ length: 14 }, (_, i) => 101 + i),
    'rooms numbered from the elevator lobby');
  const nearest = model.rooms.find(r => r.number === 101);
  assert.ok(Math.abs(nearest.door[0] - 80) <= 20, '101 is by the lobby');
});

test('dispatch: nearest staffed station, then own nurse, then next station', () => {
  const nurses = [
    { id: 'own', stationIndex: 1, atStation: false, busy: false, assignedRoomIds: ['r1'] },
    { id: 'near', stationIndex: 0, atStation: true, busy: false, assignedRoomIds: [] },
    { id: 'far', stationIndex: 1, atStation: true, busy: false, assignedRoomIds: [] },
  ];
  const stations = [{ index: 0, distance: 30 }, { index: 1, distance: 90 }];
  assert.deepEqual(chooseDispatch({ nurses, stations, roomId: 'r1' }),
    { nurseId: 'near', source: 'nearest-station', stationIndex: 0 });
  nurses[1].busy = true;
  assert.equal(chooseDispatch({ nurses, stations, roomId: 'r1' }).source, 'own-nurse');
  nurses[0].busy = true;
  assert.equal(chooseDispatch({ nurses, stations, roomId: 'r1' }).source, 'next-station');
  nurses[2].busy = true;
  const queued = chooseDispatch({ nurses, stations, roomId: 'r1' });
  assert.equal(queued.source, 'own-nurse-queued');
  assert.equal(queued.queued, true);
});

test('avoidance: 14 ft fan, 3 s prediction, 11 headings, keep-right and wall costs', () => {
  assert.equal(FOOT_TRAFFIC.avoidFanFt, 14);
  assert.equal(FOOT_TRAFFIC.avoidPredictSec, 3);
  assert.equal(FOOT_TRAFFIC.avoidHeadings, 11);
  const headOn = chooseAvoidanceHeading({ pos: [0, 0], goalHeading: 0, speed: 4,
    neighbours: [{ pos: [10, 0], velocity: [-4, 0] }],
    walkableAtPoint: () => true });
  assert.ok(headOn.offset < 0, 'steps right of a head-on walker, offset ' + headOn.offset);
  assert.ok(headOn.parts.closeness >= 0 && headOn.parts.keepRight === 0);
  const clear = chooseAvoidanceHeading({ pos: [0, 0], goalHeading: 0, speed: 4,
    neighbours: [], walkableAtPoint: () => true });
  assert.ok(clear.offset <= 0, 'keep-right breaks the tie');
  const walled = chooseAvoidanceHeading({ pos: [0, 0], goalHeading: 0, speed: 4,
    neighbours: [{ pos: [10, 0], velocity: [-4, 0] }],
    walkableAtPoint: (x, y) => y > -2 });
  assert.ok(walled.offset > headOn.offset, 'the wall on the right pushes the choice left');
  const far = chooseAvoidanceHeading({ pos: [0, 0], goalHeading: 0, speed: 4,
    neighbours: [{ pos: [30, 0], velocity: [-4, 0] }],
    walkableAtPoint: () => true });
  assert.equal(far.neighbours, 0, 'outside the 14 ft fan');
});

test('heat scale: 98th percentile of nonzero cells', () => {
  const values = Array.from({ length: 100 }, (_, i) => i + 1);
  assert.equal(heatScale(values), 98);
  assert.equal(heatScale([0, 0, 5]), 5);
  assert.equal(heatScale([]), 0);
});

test('acceptance: sampled walker positions fall inside the corridor outlines', () => {
  const sim = createFootTrafficSim({ data: planData({ startHour: 14 }) });
  assert.equal(sim.enabled, true);
  let sampled = 0, inside = 0;
  const card = runHours(sim, 3, s => {
    for (const p of s.people()) {
      if (p.hidden) continue;
      sampled++;
      if (WALKABLE_RECTS.some(r => p.pos[0] >= r[0] && p.pos[0] <= r[2]
        && p.pos[1] >= r[1] && p.pos[1] <= r[3])) inside++;
    }
  });
  assert.ok(sampled > 400, 'sampled ' + sampled + ' visible positions');
  assert.ok(inside / sampled >= 0.99,
    'inside share ' + (inside / sampled) + ' (' + inside + '/' + sampled + ')');
  assert.ok(card.sampledInsideShare >= 0.99);
  assert.ok(card.peopleVisible > 0);
  assert.ok(card.insideShare > 0 && card.insideShare < 1,
    'some people are inside rooms, some are out: ' + card.insideShare);
});

test('acceptance: staffing, stations and call rate change the efficiency card', () => {
  const base = runHours(createFootTrafficSim({ data: planData({ startHour: 14 }) }), 3);
  const lean = runHours(createFootTrafficSim({ data: planData({
    startHour: 14, label: 'Lean plan', stations: [[5, 40]],
    staffing: { roomsPerNurseDay: 14, roomsPerNurseNight: 14 },
    calls: { perPatientDay: 25.72 },
  }) }), 3);
  assert.equal(lean.label, 'Lean plan');
  assert.ok(lean.roomsPerRN > base.roomsPerRN,
    'rooms per RN rises: ' + base.roomsPerRN + ' -> ' + lean.roomsPerRN);
  assert.ok(lean.callsMade > base.callsMade,
    'calls made rises: ' + base.callsMade + ' -> ' + lean.callsMade);
  assert.ok(lean.callWaitAvgMin > base.callWaitAvgMin,
    'call wait rises: ' + base.callWaitAvgMin + ' -> ' + lean.callWaitAvgMin);
  assert.ok(lean.callWaitP90Min > base.callWaitP90Min);
  assert.ok(base.nurseMiles12h > 0 && base.visitsPerShift > 0);
  assert.deepEqual(base.benchmarkMiles12h, [3, 4.2]);
  assert.ok(base.dispatchSources['nearest-station'] > 0,
    'calls dispatch from the nearest staffed station');
});

test('acceptance: the lobby is the hottest area with elevator traffic', () => {
  const sim = createFootTrafficSim({ data: planData({ startHour: 16 }) });
  const card = runHours(sim, 3);
  assert.ok(card.arrivals > 10 && card.departures > 10,
    'elevator traffic ran: ' + card.arrivals + ' in, ' + card.departures + ' out');
  assert.ok(card.heat.lobbyAvg > card.heat.corridorAvg,
    'lobby ' + card.heat.lobbyAvg + ' > corridor ' + card.heat.corridorAvg);
  assert.equal(card.heat.hottest, 'lobby');
  assert.ok(card.arrivalGroups.every(n => n >= 1 && n <= 5));
  assert.ok(card.arrivalGroups.some(n => n >= 2), 'arrivals step out in groups');
  assert.ok(card.departureWaitAvgSec >= 15 && card.departureWaitAvgSec <= 55,
    'departure wait in the design band: ' + card.departureWaitAvgSec);
  const heat = sim.heatData();
  assert.equal(heat.values.length, heat.cols * heat.rows);
  assert.ok(Math.max(...heat.values) <= 1 && heat.scale > 0);
});

test('determinism: same seed, same people, card and heat; jump respawns spread', () => {
  const a = createFootTrafficSim({ data: planData({ startHour: 14 }) });
  const b = createFootTrafficSim({ data: planData({ startHour: 14 }) });
  runHours(a, 1);
  runHours(b, 1);
  assert.deepEqual(a.people(), b.people());
  assert.deepEqual(a.card(), b.card());
  assert.deepEqual(a.heatData().values, b.heatData().values);
  const stats = a.statsSnapshot();
  assert.equal(stats.schema, 'am-sim-stats/1');
  assert.ok(stats.byGroup.nurse.totals.distanceFt > 0);
  assert.ok(stats.checks.some(c => c.id === 'inside-corridor' && c.pass));
  assert.ok(stats.checks.some(c => c.id === 'lobby-hottest'));
  const night = a.jumpTo(2);
  assert.equal(night.dayNight, 'night');
  assert.equal(night.byRole.visitor || 0, 0, 'no visitors at night');
  assert.equal(night.byRole.doctor || 0, 0);
  assert.ok(night.visible > 0 && night.people > night.visible,
    'jump respawns people spread out, some inside rooms');
  const day = a.jumpTo(14);
  assert.equal(day.dayNight, 'day');
  assert.ok(day.byRole.visitor > 0 && day.byRole.doctor > 0);
  assert.equal(a.card().elapsedHours < 0.01, true, 'the card restarts at the jump');
});

test('med pass spreads over the CMS window; alarms dispatch amber', () => {
  const sim = createFootTrafficSim({ data: planData({
    startHour: 12, staffing: { counts: { visitor: [[0, 24, 0]] } },
  }) });
  const card = runHours(sim, 3);
  assert.ok(card.medStarts.length >= 2, 'med passes started: ' + card.medStarts);
  assert.ok(card.medStarts.every(h => h >= 12 && h <= 14.1),
    'starts inside 13:00 +/- 1 h: ' + card.medStarts);
  assert.ok(Math.max(...card.medStarts) - Math.min(...card.medStarts) > 0.1,
    'starts spread, no spike on the hour: ' + card.medStarts);
  assert.ok(card.alarmsMade > 0 && card.alarmsAnswered > 0);
  const alarmSim = createFootTrafficSim({ data: planData({
    startHour: 14, alarms: { perMonitoredBedDay: 400 },
  }) });
  runHours(alarmSim, 0.5);
  const alarms = alarmSim.callsList().filter(c => c.kind === 'alarm');
  if (alarms.length) assert.equal(alarms[0].color, '#d97706', 'alarms show amber');
});

test('throughput: discharge, terminal clean first, one wheelchair trip at a time', () => {
  const sim = createFootTrafficSim({ data: planData({
    startHour: 13,
    throughput: { dischargesPerDay: 130, wheelchairConcurrent: 1 },
  }) });
  const card = runHours(sim, 6);
  assert.ok(card.discharges > 0, 'discharges completed: ' + card.discharges);
  assert.ok(card.terminalCleans > 0, 'terminal cleans ran');
  assert.ok(card.dischargesPerHour <= 3.2,
    'one trip at a time caps the rate: ' + card.dischargesPerHour + '/h');
  assert.ok(card.maxRoomsWaitingClean <= 3,
    'rooms waiting for a clean stay bounded: ' + card.maxRoomsWaitingClean);
});

test('template: heat in the floor shader, card, timeline, station tags, hooks', () => {
  assert.ok(TEMPLATE.includes('onBeforeCompile'), 'heat paints in the floor shader');
  assert.ok(TEMPLATE.includes('#include <colorspace_fragment>'),
    'heat mixes in before the colour-space step');
  assert.ok(TEMPLATE.includes('vHeatWorld'), 'heat samples by world x/y');
  assert.ok(!TEMPLATE.includes('heatPlane'), 'no separate heat plane');
  assert.ok(TEMPLATE.includes('id="footsec"') && TEMPLATE.includes('id="footcard"'));
  assert.ok(TEMPLATE.includes('id="foottimeline"') && TEMPLATE.includes('id="footjump"'),
    '24 h clock with a timeline bar and jump slider');
  assert.ok(TEMPLATE.includes('id="heatlegend"'), 'heat bar for heat focus');
  assert.ok(TEMPLATE.includes('stationTint') && TEMPLATE.includes('stationtag'),
    'station rooms tinted with an HTML tag');
  assert.ok(TEMPLATE.includes('wtSetPeople(footSim.people())'),
    'people wire into the walk-through');
  assert.ok(TEMPLATE.includes('wtSetCalls(footSim.callsList())'),
    'calls and alarms wire into the walk-through');
  assert.ok(TEMPLATE.includes('footTraffic: {'), '__bim.footTraffic hook block');
  assert.ok(TEMPLATE.includes('sun.intensity'), 'day and night light follows the clock');
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data: planData() });
  assert.ok(html.includes('footTraffic'), 'the plan passes through the build');
  assert.ok(CORE_SRC.includes('Hendrich 2008') && CORE_SRC.includes('Tzeng 2012')
    && CORE_SRC.includes('Tipping 2010') && CORE_SRC.includes('California Title 22')
    && CORE_SRC.includes('MIL-HDBK-1191'), 'defaults carry their sources');
});

test('advance: the same state as step, with no results object', () => {
  const stepped = createFootTrafficSim({ data: planData() });
  const advanced = createFootTrafficSim({ data: planData() });
  for (let i = 0; i < 1800; i++) {
    stepped.step(0.5);
    assert.equal(advanced.advance(0.5), undefined);
  }
  assert.deepEqual(advanced.people(), stepped.people());
  assert.deepEqual(advanced.card(), stepped.card());
  assert.deepEqual(advanced.heatData(), stepped.heatData());
});
