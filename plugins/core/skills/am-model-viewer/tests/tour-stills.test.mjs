// Guided tour, video record choice, stills and slide PDF (issue #324).
// The fixture is a synthetic floor: bounds plus lobby, station and
// room-door anchors. No client data.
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
  TOUR, STILLS, tourConfig, buildTour, createTourPlayer, tourEase,
  catmullRomPoint, recordMimeType, recordSize, stillView,
  statsCardLines, legendLines, slidePages, buildPdf, downloadName, planShellVisible, createFootTrafficSim, routeOnGrid,
  cameraPosition,
} = core;

const BOUNDS = { min: [0, 0, 0], max: [160, 64, 12] };
const ANCHORS = { bounds: BOUNDS, floorZ: 0, lobby: [80, 40],
  station: [80, 40], roomDoor: [30, 36],
  corridor: [[10, 40], [80, 40], [150, 40]] };

test('generic tour: seven shots, about 75 s, pilot camera rules', () => {
  const tour = buildTour(null, ANCHORS);
  assert.equal(tour.source, 'generic');
  assert.deepEqual(tour.shots.map(s => s.id),
    ['overview', 'arrival', 'station', 'room', 'corridor', 'follow',
      'plan-heat']);
  assert.equal(tour.totalSeconds, 75);
  assert.equal(tour.config.eyeHeightFt, 5.2);
  assert.equal(tour.config.lensDeg, 46);
  assert.equal(tour.config.fadeSec, 0.35);
  const corridor = tour.shots.find(s => s.id === 'corridor');
  assert.equal(corridor.clockHour, 18.8); // 18:48, shift change
  const plan = tour.shots.find(s => s.id === 'plan-heat');
  assert.equal(plan.heat, 'focus');
  assert.equal(plan.projection, 'parallel');
  for (const shot of tour.shots) {
    assert.ok(shot.caption.length > 0, shot.id + ' has a caption');
    assert.ok(shot.path.length >= 2, shot.id + ' has a path');
  }
});

test('config shots win; bad shots drop and count; values clamp', () => {
  const data = { simulation: { tour: { eyeHeightFt: 99, lensDeg: 1,
    shots: [
      { id: 'a', caption: 'First', seconds: 5, path: [[0, 0], [10, 0]],
        lookAt: [20, 0] },
      { id: 'bad', seconds: 5 },
      { at: [5, 5], lookAt: [9, 5], seconds: 3 },
    ] } } };
  const tour = buildTour(data, ANCHORS);
  assert.equal(tour.source, 'config');
  assert.equal(tour.shots.length, 2);
  assert.equal(tour.droppedShots, 1);
  assert.equal(tour.totalSeconds, 8);
  assert.equal(tour.config.eyeHeightFt, 8);
  assert.equal(tour.config.lensDeg, 20);
  assert.equal(tourConfig({ simulation: { tour: { enabled: false } } }).enabled,
    false);
});

test('player: easing, fades, level horizon, seek and freeze', () => {
  const player = createTourPlayer(buildTour(null, ANCHORS));
  assert.equal(tourEase(0), 0);
  assert.equal(tourEase(0.5), 0.5);
  assert.equal(tourEase(1), 1);
  const start = player.sample(0);
  assert.equal(start.shotId, 'overview');
  assert.ok(start.fade > 0.9, 'fade in at the first frame');
  const arrival = player.seek(15); // inside arrival (10-20 s)
  assert.equal(arrival.shotId, 'arrival');
  assert.equal(arrival.camera.pos[2], TOUR.eyeHeightFt);
  assert.equal(arrival.camera.target[2], TOUR.eyeHeightFt,
    'level horizon at eye height');
  assert.equal(arrival.camera.fov, 46);
  player.freeze(true);
  const t0 = player.get().time;
  player.step(5);
  assert.equal(player.get().time, t0, 'frozen time does not move');
  player.freeze(false);
  const end = player.seek(75);
  assert.equal(end.done, true);
  assert.equal(player.get().done, true);
});

test('player: heading turn is capped on eye-level shots', () => {
  const data = { simulation: { tour: { turnRateDegSec: 10, shots: [
    { id: 'turn', seconds: 10, path: [[0, 0], [1, 0]],
      lookPath: [[10, 0], [0, 10]] },
  ] } } };
  const player = createTourPlayer(buildTour(data, ANCHORS));
  let prev = player.step(0).heading;
  for (let i = 0; i < 20; i++) {
    const now = player.step(0.1);
    const delta = Math.abs(Math.atan2(Math.sin(now.heading - prev),
      Math.cos(now.heading - prev)));
    assert.ok(delta <= 10 * Math.PI / 180 * 0.1 + 1e-9,
      'turn ' + delta + ' rad in 0.1 s is over the cap');
    prev = now.heading;
  }
});

test('follow shot rides behind the person at eye height', () => {
  const player = createTourPlayer(buildTour(null, ANCHORS));
  const now = player.seek(55, { follow: { pos: [50, 40, 0], heading: 0 } });
  assert.equal(now.shotId, 'follow');
  assert.deepEqual(now.camera.pos, [43, 40, TOUR.eyeHeightFt]);
  assert.deepEqual(now.camera.target, [56, 40, TOUR.eyeHeightFt]);
});

test('catmull-rom passes through its points', () => {
  const pts = [[0, 0, 0], [10, 0, 0], [20, 10, 0], [30, 10, 5]];
  assert.deepEqual(catmullRomPoint(pts, 0), [0, 0, 0]);
  const mid = catmullRomPoint(pts, 1 / 3);
  assert.ok(Math.hypot(mid[0] - 10, mid[1]) < 1e-9);
  assert.deepEqual(catmullRomPoint(pts, 1), [30, 10, 5]);
  assert.deepEqual(catmullRomPoint([[1, 2, 3]], 0.5), [1, 2, 3]);
});

test('record format prefers MP4, then WebM; size reaches 1080 tall', () => {
  assert.equal(recordMimeType(() => true), 'video/mp4;codecs=avc1.640028');
  assert.equal(recordMimeType(t => t === 'video/webm'), 'video/webm');
  assert.equal(recordMimeType(() => false), null);
  assert.equal(recordMimeType(null), null);
  const size = recordSize(800, 450);
  assert.ok(size.height >= 1080 && size.height % 2 === 0);
  assert.ok(Math.abs(size.width / size.height - 800 / 450) < 0.01);
  assert.equal(recordSize(1920, 1080).height, 1080);
});

test('still views: plan parallel top, axon parallel iso, eye level', () => {
  const plan = stillView('plan', BOUNDS);
  assert.equal(plan.projection, 'parallel');
  assert.ok(Math.abs(plan.elevation - Math.PI / 2) < 1e-9);
  const axon = stillView('axon', BOUNDS);
  assert.equal(axon.projection, 'parallel');
  assert.ok(axon.elevation > 0.5 && axon.elevation < 0.7);
  const eye = stillView('eye', BOUNDS,
    { floorZ: 0, at: [80, 20], lookAt: [80, 40] });
  assert.equal(eye.projection, 'perspective');
  assert.equal(eye.elevation, 0);
  assert.equal(eye.target[2], TOUR.eyeHeightFt);
  const pos = cameraPosition(eye);
  assert.ok(Math.hypot(pos[0] - 80, pos[1] - 20) < 1e-6,
    'eye camera stands at the at point');
  assert.throws(() => stillView('side', BOUNDS), /Unknown still view/);
  assert.deepEqual(STILLS.views, ['plan', 'axon', 'eye']);
});

test('stats lines and legend come from the card, never invented', () => {
  assert.deepEqual(statsCardLines(null), []);
  const lines = statsCardLines({ label: 'Option B', clock: '14:00',
    nurseMiles12h: 2.5, benchmarkMiles12h: [3, 4.2], visitsPerShift: 40,
    roomsPerRN: 5, callWaitAvgMin: 3, callWaitP90Min: 9, callsMade: 10,
    callsAnswered: 8, callsWaiting: 2, dischargesPerHour: 1.5,
    peopleOnFloor: 30, peopleVisible: 12,
    heat: { lobbyAvg: 90, corridorAvg: 40 } });
  const text = lines.map(x => x.join(': ')).join('\n');
  assert.match(text, /plan: Option B/);
  assert.match(text, /nurse miles \/ 12 h: 2\.50 \(benchmark 3-4\.2\)/);
  assert.match(text, /call wait avg \/ p90: 3\.0 \/ 9\.0 min/);
  const legend = legendLines(['nurse', 'visitor']);
  assert.equal(legend.length, 3);
  assert.ok(legend[0].color && legend[2].color === null);
  const pages = slidePages({ title: 'Model A',
    stills: STILLS.views.map(view => ({ view })),
    card: { label: 'Option B' }, roles: ['nurse'] });
  assert.equal(pages.length, 3);
  assert.ok(pages.every(p => p.stats.length && p.legend.length));
});

const fakeJpeg = () => new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3,
  0xff, 0xd9]);

test('PDF pack: valid header, xref offsets, text and images', () => {
  const pdf = buildPdf([
    { jpeg: fakeJpeg(), width: 1920, height: 1340, title: 'Model - plan',
      lines: [['plan', 'Option B'], 'heat: time per cell'] },
    { jpeg: fakeJpeg(), width: 1920, height: 1340, title: 'Model - axon',
      lines: [] },
  ]);
  const text = new TextDecoder('latin1').decode(pdf);
  assert.ok(text.startsWith('%PDF-1.4'));
  assert.ok(text.trimEnd().endsWith('%%EOF'));
  assert.match(text, /\/Count 2/);
  assert.match(text, /\(Model - plan\) Tj/);
  assert.match(text, /\(plan: Option B\) Tj/);
  assert.equal((text.match(/\/DCTDecode/g) || []).length, 2);
  const xrefAt = Number(/startxref\n(\d+)/.exec(text)[1]);
  assert.equal(text.slice(xrefAt, xrefAt + 4), 'xref');
  for (const m of text.matchAll(/^(\d{10}) 00000 n $/gm)) {
    const at = Number(m[1]);
    assert.match(text.slice(at, at + 12), /^\d+ 0 obj/,
      'xref offset ' + at + ' points at an object');
  }
  assert.throws(() => buildPdf([]), /at least one page/);
  assert.throws(() => buildPdf([{ jpeg: new Uint8Array([1, 2]) }]),
    /no JPEG/);
  assert.equal(downloadName('Model A / Option B', 'pdf'),
    'model-a-option-b.pdf');
});

test('template wires tour, record, stills and slides with hooks', () => {
  for (const id of ['tourbtn', 'recordbtn', 'stillsbtn', 'slidesbtn',
    'tourcaption', 'tourfade']) {
    assert.ok(TEMPLATE.includes('id="' + id + '"'), id + ' in the page');
  }
  assert.ok(TEMPLATE.includes('MediaRecorder'), 'record uses MediaRecorder');
  assert.ok(TEMPLATE.includes('captureStream(30)'), 'composite canvas stream');
  assert.ok(TEMPLATE.includes('recordMimeType'), 'MP4 first, WebM fallback');
  assert.ok(TEMPLATE.includes("classList.add('touring')"),
    'side panels step aside');
  assert.ok(TEMPLATE.includes('tourStop(true)'), 'esc restores');
  assert.ok(TEMPLATE.includes('tour: {') && TEMPLATE.includes('stills: {'),
    '__bim.tour and __bim.stills hooks');
  assert.ok(TEMPLATE.includes('buildPdf(pages)'), 'slides pack a PDF');
  assert.ok(TEMPLATE.includes("toBlob(blob => { if (blob) downloadBlob"),
    'stills download PNG');
});

test('pdf: every line stays on the page', () => {
  const lines = Array.from({ length: 30 }, (_, i) => 'line ' + i + ': a value of a normal width');
  const pdf = buildPdf([{ jpeg: new Uint8Array([0xff, 0xd8, 0xff, 0xd9]), title: 'T', lines }]);
  const drawn = [...new TextDecoder('latin1').decode(pdf)
    .matchAll(/BT \/F1 ([\d.]+) Tf ([\d.]+) (-?[\d.]+) Td \(([^)]*)\) Tj/g)];
  assert.deepEqual(drawn.slice(1).map(m => m[4]), lines);
  for (const [, size, x, y, text] of drawn.slice(1)) {
    assert.ok(Number(y) >= 2 && Number(y) + Number(size) <= 108, 'line under the image: ' + text);
    assert.ok(Number(x) + text.length * size * 0.55 <= 960, 'line inside the page: ' + text);
  }
});

test('walls: drawn in follow, tour eye level and the eye still only', () => {
  assert.equal(planShellVisible({}), false);
  for (const key of ['following', 'tourEyeLevel', 'stillEyeLevel']) {
    assert.equal(planShellVisible({ [key]: true }), true, key);
    assert.equal(planShellVisible({ [key]: true, hideWalls: true }), false, key);
  }
  assert.ok(TEMPLATE.includes('wtGroup.visible = planShellVisible('));
  assert.ok(TEMPLATE.includes("stillEyeLevel = view === 'eye';"));
});

test('generic tour on a plan: eye-level shots walk the floor, not through walls', () => {
  let id = 0;
  const quad = (name, x0, y0, x1, y1) => ({ id: ++id, category: 'Generic', name,
    mesh: { vertices: [x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0], indices: [0, 1, 2, 0, 2, 3] } });
  const floor = [[0, 36, 68, 44], [68, 32, 92, 48], [92, 36, 160, 44]];
  const elements = [quad('corridor', ...floor[0]), quad('lobby', ...floor[1]), quad('corridor', ...floor[2])];
  for (let i = 0; i < 8; i++) elements.push(quad('room', i * 20, 16, i * 20 + 20, 36));
  const model = createFootTrafficSim({ data: { elements, simulation: { footTraffic: {} } } }).model;
  // The station sits in the lobby: a straight line from there crosses rooms.
  const tour = buildTour(null, { bounds: { min: [0, 16, 0], max: [160, 48, 0] }, floorZ: 0,
    lobby: model.lobby.center, station: model.stations[0].point,
    roomDoor: model.rooms[0].door, roomCell: model.rooms[0].cell,
    stops: model.rooms.map(r => r.cell),
    route: (a, b) => routeOnGrid(model.grid, a, b)?.points || null });
  const inside = p => floor.some(([x0, y0, x1, y1]) => p[0] >= x0 && p[0] <= x1 && p[1] >= y0 && p[1] <= y1);
  const player = createTourPlayer(tour);
  const eye = new Set();
  for (let t = 0; t <= tour.totalSeconds; t += 0.5) {
    const now = player.seek(t);
    if (!now.eyeLevel) continue;
    eye.add(now.shotId);
    assert.ok(inside(now.camera.pos), now.shotId + ' at ' + t + ' s: ' + now.camera.pos);
  }
  assert.deepEqual([...eye], ['arrival', 'station', 'room', 'corridor', 'follow']);
});
