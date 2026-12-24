// The one-command share pack (issue #324): the public copy, the private
// text check and the missing-browser line. No browser runs here.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { core } from './load-core.mjs';
import { publicModel, privateWords, findLeaks, modelStrings, pdfTexts } from '../scripts/public_model.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const script = resolve(here, '../scripts/share-pack.mjs');
let id = 0;
const quad = (name, layer, x0, y0, x1, y1, extra) => ({ id: 'guid-' + (++id), category: 'Generic', name, layer,
  mesh: { vertices: [x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0], indices: [0, 1, 2, 0, 2, 3] }, ...extra });
const input = () => ({
  schema: 'am-model-viewer/1', units: 'ft',
  source: { title: 'Zorblat Tower', view: 'Quux view', app: 'rhino' },
  annotations: [{ text: 'Zorblat note', position: [0, 0, 0] }],
  elements: [
    quad('Corridor Zorblat', 'Zorblat::Corridor', 0, 36, 68, 44),
    quad('East lobby', 'Zorblat::Lobby', 68, 32, 92, 48),
    quad('R1', 'Plan::Rooms', 0, 16, 20, 36, { params: { Mark: 'QX-77' }, family: 'Zorblat room' }),
    quad('Elevator 1', 'Plan::Elevators', 68, 48, 80, 60),
    quad('Nurse station', 'Plan::Support', 52, 44, 68, 60),
  ],
  paths: [{ kind: 'station', name: 'Zorblat desk', team: 'Blue Zorblat', points: [[40, 40, 0]] },
    { kind: 'zorblat-route', points: [[0, 0, 0], [1, 1, 0]] }],
  simulation: { seed: 7, footTraffic: { label: 'Zorblat plan', staffing: { roomsPerNurseDay: 4, 'Zorblat crew': 2 } },
    tour: { shots: [{ id: 'z', caption: 'Zorblat entry', path: [[0, 0], [1, 1]] }] } },
});

test('public copy: no private word passes, the plan surfaces stay', () => {
  const data = input();
  const before = JSON.stringify(data);
  const { model, dropped } = publicModel(data);
  assert.equal(JSON.stringify(data), before, 'the input does not change');
  assert.doesNotMatch(JSON.stringify(model), /zorblat|quux|qx-77|guid-/i);
  assert.deepEqual(model.elements.map(core.footSurfaceKind), data.elements.map(core.footSurfaceKind));
  assert.deepEqual(model.elements.map(el => core.planSurfaceKind(el)), data.elements.map(el => core.planSurfaceKind(el)));
  assert.deepEqual(dropped, { kindChanged: 0, paths: 1 });
  assert.equal(model.paths.length, 1);
  assert.equal(model.simulation.footTraffic.staffing.roomsPerNurseDay, 4);
  assert.deepEqual(findLeaks(modelStrings(model), { words: privateWords(data) }), []);
});

test('check: finds a private word, a deny term and PDF text', () => {
  const words = privateWords(input());
  assert.ok(words.includes('zorblat') && words.includes('qx-77'));
  assert.deepEqual(findLeaks(['Level QX-77 door'], { words }), ['qx-77']);
  assert.deepEqual(findLeaks(['xxZorblatxx'], { deny: ['Zorblat'] }), ['zorblat']);
  const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xd9]);
  const pdf = core.buildPdf([{ jpeg, width: 1920, height: 1340, title: 'Zorblat (A)', lines: ['clock: 07:00'] }]);
  assert.deepEqual(pdfTexts(pdf), ['Zorblat (A)', 'clock: 07:00']);
  // The still keeps its shape on the slide.
  const m = Buffer.from(pdf).toString('latin1').match(/q ([\d.]+) 0 0 ([\d.]+) [\d.]+ [\d.]+ cm/);
  assert.ok(Math.abs(m[1] / m[2] - 1920 / 1340) < 0.001);
});

const run = (args, env) => spawnSync(process.execPath, [script, ...args], { encoding: 'utf8', env: { ...process.env, ...env } });

test('command: a private title stops it, and a missing browser gives one line', () => {
  const dir = mkdtempSync(join(tmpdir(), 'share-'));
  try {
    const file = join(dir, 'in.json');
    const out = join(dir, 'out');
    writeFileSync(file, JSON.stringify(input()));
    const leak = run([file, out, '--title', 'Zorblat Tower']);
    assert.equal(leak.status, 1);
    assert.match(leak.stderr, /Private text is in the public model/);
    // A browser path that does not exist: the launch fails on every machine.
    const none = run([file, out, '--browser', join(dir, 'no-such-browser')]);
    assert.equal(none.status, 1);
    assert.equal(none.stderr.trim().split('\n').length, 1);
    assert.match(none.stderr, /^No local browser:/);
    assert.equal(existsSync(out), false, 'no output is written');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
