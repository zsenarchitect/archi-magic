// Plan config panel logic, project-independent presets and station
// read-back (issue #324). The fixture is a synthetic floor. No
// client data.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { core } from './load-core.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../../../../..');
const TEMPLATE = readFileSync(
  resolve(root, 'mods/am-model-viewer/viewer/template.html'), 'utf8');
const {
  FOOT_TRAFFIC_PRESETS, footTrafficConfig, createFootTrafficSim,
  buildFootTrafficModel, stationsFromPaths, peopleByHour, rulebookText,
  PLAN_FIELDS, applyPlanEdit, planFieldValue, parseStationsText,
  formatStationsText, createPlanStore, comparePlanCards,
  runPlanComparison, roleColor,
} = core;

let nextId = 1;
const quad = (name, layer, x0, y0, x1, y1) => ({
  id: nextId++, category: 'Generic', name, layer, params: {},
  mesh: { vertices: [x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0],
    indices: [0, 1, 2, 0, 2, 3] },
});
function planData(foot = {}, paths = []) {
  nextId = 1;
  const elements = [
    quad('Corridor', 'Plan::Corridor', 0, 36, 160, 44),
    quad('Lobby', 'Plan::Lobby', 68, 32, 92, 48),
  ];
  for (let i = 0; i < 8; i++) {
    elements.push(quad('Room ' + (101 + i), 'Plan::Rooms',
      i * 20, 16, i * 20 + 20, 36));
  }
  for (const x of [0, 20, 40, 100, 120, 140]) {
    elements.push(quad('Room N' + x, 'Plan::Rooms', x, 44, x + 20, 64));
  }
  elements.push(quad('Station room', 'Plan::Support', 72, 48, 88, 60));
  elements.push(quad('Elevator', 'Plan::Elevator', 76, 48, 84, 52));
  return { schema: 'am-model-viewer/1', units: 'ft',
    source: { title: 'Synthetic', app: 'rhino' }, elements, paths,
    simulation: { seed: 7, footTraffic: foot } };
}

test('presets: office, school, lab and transit have content', () => {
  for (const id of ['office', 'school', 'lab', 'transit']) {
    const preset = FOOT_TRAFFIC_PRESETS[id];
    assert.ok(preset.roles.length >= 3, id + ' roles');
    assert.ok(preset.primaryRole, id + ' primary role');
    assert.ok(preset.plan && preset.agenda, id + ' plan and agenda');
    assert.match(preset.sources.join(' '), /experience-default/,
      id + ' numbers are labeled experience defaults');
    const cfg = footTrafficConfig(planData({ preset: id }));
    assert.equal(cfg.preset, id);
    assert.match(cfg.label, new RegExp(preset.label.split(' ')[0]));
    assert.ok(cfg.speeds[preset.primaryRole] > 0, id + ' primary speed');
  }
});

test('each preset runs: people move, card and rulebook read', () => {
  for (const id of ['office', 'school', 'lab', 'transit']) {
    const sim = createFootTrafficSim({ data: planData({ preset: id }),
      seed: 7 });
    assert.equal(sim.enabled, true, id + ' enabled');
    sim.jumpTo(10);
    sim.step(60);
    const card = sim.card();
    assert.ok(card.peopleOnFloor > 0, id + ' people on floor');
    assert.equal(card.preset, id);
    assert.ok(card.byRole[FOOT_TRAFFIC_PRESETS[id].primaryRole] > 0,
      id + ' primary role present');
    const people = sim.people();
    assert.ok(people.some(p => p.distanceFt > 0), id + ' people walk');
    const rules = sim.rulebook().join('\n');
    assert.match(rules, /experience-default/, id + ' rulebook source');
    const hours = peopleByHour({ preset: id }, 14);
    assert.equal(hours.length, 24);
    assert.ok(Math.max(...hours.map(h => h.total)) > 0, id + ' timeline');
    assert.match(rulebookText({ preset: id }, 14).join('\n'),
      /Calls:/, id + ' call rule');
  }
});

test('preset switch keeps the typed name and resets the numbers', () => {
  const edited = applyPlanEdit({ label: 'Option B',
    staffing: { roomsPerNurseDay: 9 } }, 'preset', 'office');
  assert.equal(edited.error, null);
  assert.equal(edited.config.preset, 'office');
  assert.equal(edited.config.label, 'Option B');
  assert.equal(edited.config.staffing.roomsPerNurseDay, 1);
  assert.match(applyPlanEdit({}, 'preset', 'castle').error, /unknown preset/);
});

test('plan edits clamp, validate and never change the input', () => {
  const base = footTrafficConfig(planData({}));
  const edited = applyPlanEdit(base, 'staffing.roomsPerNurseDay', 3);
  assert.equal(edited.config.staffing.roomsPerNurseDay, 3);
  assert.equal(base.staffing.roomsPerNurseDay, 5, 'input unchanged');
  assert.equal(applyPlanEdit(base, 'occupancy', 5).config.occupancy, 1);
  assert.match(applyPlanEdit(base, 'occupancy', 'x').error, /must be a number/);
  assert.match(applyPlanEdit(base, 'nope', 1).error, /unknown plan field/);
  assert.equal(planFieldValue(edited.config, 'staffing.roomsPerNurseDay'), 3);
  assert.ok(PLAN_FIELDS.some(f => f.key === 'calls.perPatientDay'));
  assert.ok(PLAN_FIELDS.some(f => f.key === 'stations'));
});

test('station text parses, drops bad lines and counts them', () => {
  const parsed = parseStationsText('20, 40\n140 40\njunk\n\n80,40');
  assert.deepEqual(parsed.points, [[20, 40], [140, 40], [80, 40]]);
  assert.equal(parsed.dropped, 1);
  assert.equal(formatStationsText([[20, 40], [140, 40]]), '20, 40\n140, 40');
  const edited = applyPlanEdit({}, 'stations', '20, 40\njunk');
  assert.deepEqual(edited.config.stations, [[20, 40]]);
  assert.match(edited.error, /1 station line/);
  assert.equal(applyPlanEdit({}, 'stations', '').config.stations, null);
});

test('named plans save, list, load and remove in injected storage', () => {
  const memory = {};
  const storage = { getItem: k => (k in memory ? memory[k] : null),
    setItem: (k, v) => { memory[k] = v; } };
  const store = createPlanStore(storage);
  assert.deepEqual(store.list(), []);
  assert.equal(store.save('Lean nights',
    { staffing: { roomsPerNurseNight: 8 } }).error, null);
  store.save('Day heavy', { staffing: { roomsPerNurseDay: 3 } });
  assert.deepEqual(store.list(), ['Day heavy', 'Lean nights']);
  assert.equal(store.get('Lean nights').staffing.roomsPerNurseNight, 8);
  assert.equal(store.get('missing'), null);
  assert.match(store.save('  ', {}).error, /needs a name/);
  assert.deepEqual(store.remove('Day heavy'), ['Lean nights']);
  memory['am-model-viewer.plans/1'] = '{bad json';
  assert.deepEqual(store.list(), [], 'corrupt store reads as empty');
});

test('two plans compare side by side with card and heat', () => {
  const result = runPlanComparison(planData({}),
    { label: 'Base' },
    { label: 'Lean', staffing: { roomsPerNurseDay: 10 } },
    { seconds: 60, seed: 7 });
  assert.equal(result.a.enabled, true);
  assert.equal(result.b.enabled, true);
  assert.ok(result.a.heat.values.length > 0);
  assert.equal(result.a.heat.values.length, result.b.heat.values.length);
  const roomsRow = result.rows.find(r => r[0] === 'rooms per staff');
  assert.ok(Number(roomsRow[2]) > Number(roomsRow[1]),
    'lean plan has more rooms per staff: ' + roomsRow.join(' '));
  assert.ok(result.rows.every(r => r.length === 4));
  assert.deepEqual(comparePlanCards(null, null)[0],
    ['people on floor', '--', '--', '--']);
});

test('station points read back from the model and move the teams', () => {
  const paths = [
    { kind: 'station', name: 'West station', team: 'Team West',
      points: [[20, 40, 0]] },
    { kind: 'station', name: 'East station', points: [[140, 40, 0]] },
  ];
  assert.deepEqual(stationsFromPaths(planData({}, paths)).map(s => s.label),
    ['West station', 'East station']);
  const model = buildFootTrafficModel(planData({}, paths));
  assert.equal(model.stations.length, 2);
  assert.equal(model.stations[0].source, 'model');
  assert.equal(model.stations[0].team, 'Team West');
  assert.ok(Math.abs(model.stations[0].point[0] - 20) <= 2,
    'west station at the moved point');
  assert.ok(Math.abs(model.stations[1].point[0] - 140) <= 2);
  assert.equal(model.teams[0].label, 'Team West');
  assert.ok(model.stations.every(s => s.rooms.length > 0),
    'rooms join the nearest station team');
  // Move the west point east: the next publish follows it.
  const moved = buildFootTrafficModel(planData({}, [
    { kind: 'station', name: 'West station', points: [[60, 40, 0]] },
    paths[1],
  ]));
  assert.ok(moved.stations[0].point[0] > model.stations[0].point[0] + 20,
    'moved point moves the station');
  // Config points still win over model points.
  const config = buildFootTrafficModel(
    planData({ stations: [[80, 40]] }, paths));
  assert.equal(config.stations.length, 1);
  assert.equal(config.stations[0].source, 'config');
  // No points anywhere: k-means teams, as before.
  const auto = buildFootTrafficModel(planData({}));
  assert.ok(auto.stations.length >= 1);
  assert.equal(auto.stations[0].source, undefined);
});

test('new roles have distinct colours clear of the interface violet', () => {
  const roles = ['worker', 'teacher', 'student', 'researcher',
    'technician', 'staff', 'passenger'];
  const colors = roles.map(r => roleColor(r));
  assert.equal(new Set(colors).size, roles.length);
  assert.ok(!colors.includes('#7d3c98'));
});

test('template wires the plan panel, save and compare', () => {
  for (const id of ['planpanel', 'planfields', 'plansave',
    'plancompare-a', 'plancompare-b', 'plancomparebtn', 'plancompare',
    'planheat-a', 'planheat-b', 'planheat-live']) {
    assert.ok(TEMPLATE.includes('id="' + id + '"'), id + ' in the page');
  }
  assert.ok(TEMPLATE.includes('applyPlanEdit'), 'edits go through the core');
  assert.ok(TEMPLATE.includes('footApplyPlan(result.config, true)'),
    'an edit rebuilds the sim at the same hour');
  assert.ok(TEMPLATE.includes('createPlanStore'), 'named plans save');
  assert.ok(TEMPLATE.includes('runPlanComparison'), 'two plans compare');
  assert.ok(TEMPLATE.includes('plan: {'), '__bim.plan hook');
});
