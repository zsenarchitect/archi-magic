// Rhino source app handling ("Copy changes for Revit" visibility) and obstacle scene fixture.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from 'three';
import { core } from './load-core.mjs';
import { buildViewerHtml, validateData } from '../../../../../mods/am-model-viewer/viewer/build.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../../../../..');
const TEMPLATE = readFileSync(resolve(root, 'mods/am-model-viewer/viewer/template.html'), 'utf8');
const CORE_SRC = readFileSync(resolve(root, 'mods/am-model-viewer/viewer/viewer-core.mjs'), 'utf8');
const OBSTACLES = JSON.parse(readFileSync(resolve(here, 'scenes/obstacles.json'), 'utf8'));

test('sourceApp and isRevitSource: legacy exports read as Revit; Rhino hides Revit hand-off', () => {
  assert.equal(core.sourceApp({ source: { app: 'revit' } }), 'revit');
  assert.equal(core.isRevitSource({ source: { app: 'revit' } }), true);

  assert.equal(core.sourceApp({ source: { title: 'Legacy model' } }), 'revit');
  assert.equal(core.isRevitSource({ source: { title: 'Legacy model' } }), true);
  assert.equal(core.isRevitSource({}), true);
  assert.equal(core.isRevitSource(null), true);

  assert.equal(core.sourceApp({ source: { app: 'rhino' } }), 'rhino');
  assert.equal(core.isRevitSource({ source: { app: 'rhino' } }), false);
  assert.equal(core.sourceApp({ source: { app: 'Rhino' } }), 'rhino');
  assert.equal(core.isRevitSource({ source: { app: 'Rhino' } }), false);
  assert.equal(core.isRevitSource({ source: { app: 'ifc' } }), false);
});

test('template hides Copy changes for Revit when source.app is not revit', () => {
  assert.ok(TEMPLATE.includes('const revitSource = isRevitSource(DATA);'));
  assert.ok(TEMPLATE.includes('if (!revitSource)'));
  assert.ok(TEMPLATE.includes('copyRevitBtn.hidden = true'));
  assert.ok(TEMPLATE.includes('copyRevitBtn.disabled = !revitSource || list.length === 0'));
});

test('Rhino model with GUID ids and optional layers/rooms builds a viewer page', () => {
  const rhinoData = {
    schema: 'am-model-viewer/1',
    units: 'ft',
    source: { title: 'Rhino Massing', view: 'Perspective', generator: 'export_rhino_json.py', app: 'rhino' },
    elements: [{
      id: '12345678-1234-4123-8123-1234567890ab',
      category: 'Walls',
      name: '',
      params: {},
      mesh: { vertices: [0, 0, 0, 10, 0, 0, 0, 10, 0], indices: [0, 1, 2] },
    }],
    layers: [{ name: 'Walls' }],
    rooms: [{ name: 'Lobby', area_sq_ft: 300 }],
    annotations: [],
  };
  assert.deepEqual(validateData(rhinoData), []);
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data: rhinoData });
  assert.ok(html.includes('12345678-1234-4123-8123-1234567890ab'));
  assert.ok(html.includes('"app":"rhino"'));
  // Selection and edits accept string GUID ids.
  const edits = core.createEdits();
  const drag = core.beginGumballDrag(edits, rhinoData.elements[0]);
  drag.update({ move: [2, 0, 0] });
  drag.commit();
  assert.equal(core.pendingEdits(edits)[0].id, '12345678-1234-4123-8123-1234567890ab');
});

test('obstacles.json scene fixture validates and supports walk floor/wall collision queries', () => {
  assert.deepEqual(validateData(OBSTACLES), []);
  const html = buildViewerHtml({ template: TEMPLATE, core: CORE_SRC, data: OBSTACLES });
  assert.ok(html.includes('Obstacle test scene'));

  const meshes = OBSTACLES.elements.map(el => {
    const m = new THREE.Mesh(core.buildElementGeometry(THREE, el), new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
    m.userData.el = el;
    m.updateMatrixWorld(true);
    return m;
  });
  const down = new THREE.Raycaster();
  const across = new THREE.Raycaster();
  const FLOOR_CATS = new Set(['Floors']);
  const WALL_CATS = new Set(['Walls', 'Columns']);
  const floorZ = (x, y, zFrom) => {
    down.set(new THREE.Vector3(x, y, zFrom), new THREE.Vector3(0, 0, -1));
    down.far = 1e5;
    const hits = down.intersectObjects(meshes.filter(m => FLOOR_CATS.has(m.userData.el.category)), false);
    return hits.length ? hits[0].point.z : null;
  };
  const hitDist = (o, dir, max) => {
    across.set(new THREE.Vector3(o[0], o[1], o[2] - core.WALK.eye + 3), new THREE.Vector3(dir[0], dir[1], 0));
    across.far = max;
    const hits = across.intersectObjects(meshes.filter(m => WALL_CATS.has(m.userData.el.category)), false);
    return hits.length ? hits[0].distance : null;
  };

  // Floor heights: main floor (0), low step (0.6), jump ledge (2.0), gap (null), island (0).
  assert.equal(floorZ(2, 2, 10), 0);
  assert.ok(Math.abs(floorZ(7, 4, 10) - 0.6) < 1e-6);
  assert.ok(Math.abs(floorZ(7, 11, 10) - 2.0) < 1e-6);
  assert.equal(floorZ(31, 12, 10), null);
  assert.equal(floorZ(38, 12, 10), 0);

  // Wall collision: heading east (+X) at y=5 hits south divider wall at x=16, stops 1 ft before (x <= 15).
  const wBlocked = { pos: [14, 5, core.WALK.eye], yaw: 0, pitch: 0, vel: [0, 0], eyeOffset: 0, isCollision: true, saved: {} };
  for (let i = 0; i < 20; i++) core.walkStep(wBlocked, { forward: true }, 0.1, { floorZ, hitDist });
  assert.ok(wBlocked.pos[0] <= 15.05 && wBlocked.pos[0] >= 14.9, 'stopped ~1 ft before wall: ' + wBlocked.pos[0]);

  // Doorway: heading east (+X) at y=12 passes right through the 4 ft doorway (x > 18).
  const wDoor = { pos: [14, 12, core.WALK.eye], yaw: 0, pitch: 0, vel: [0, 0], eyeOffset: 0, isCollision: true, saved: {} };
  for (let i = 0; i < 20; i++) core.walkStep(wDoor, { forward: true }, 0.1, { floorZ, hitDist });
  assert.ok(wDoor.pos[0] > 18, 'walked through doorway: ' + wDoor.pos[0]);
});
