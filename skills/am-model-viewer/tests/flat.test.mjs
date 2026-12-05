// Flat meshes face up, and each category has its own polygon offset rank (issue #288, follow-ups 4 and "pits").
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { core } from './load-core.mjs';

const { orientFlatMeshUp, isFlatMesh, polygonOffsetFor, OFFSET_RANK, buildElementGeometry } = core;

// A 10 x 10 square in the plane z = 5. Counter-clockwise from above: normal +Z.
const V = [0, 0, 5, 10, 0, 5, 10, 10, 5, 0, 10, 5];
const UP = [0, 1, 2, 0, 2, 3];
const DOWN = [0, 2, 1, 0, 3, 2];

function normalsZ(el) {
  const g = buildElementGeometry(THREE, el);
  const n = g.getAttribute('normal');
  const out = [];
  for (let i = 0; i < n.count; i++) out.push(n.getZ(i));
  return out;
}

test('A flat mesh that faces down is flipped to face up', () => {
  assert.equal(isFlatMesh(V), true);
  const zs = normalsZ({ mesh: { vertices: V, indices: DOWN } });
  assert.ok(zs.every(z => z > 0.999), 'all normals +Z, got ' + zs);
});

test('A flat mesh that faces up is left alone, and the input is never changed', () => {
  assert.equal(orientFlatMeshUp(V, UP), UP, 'same array back');
  const down = DOWN.slice();
  orientFlatMeshUp(V, down);
  assert.deepEqual(down, DOWN, 'input unchanged');
});

test('Flipping is idempotent: a second pass changes nothing', () => {
  const once = orientFlatMeshUp(V, DOWN);
  const twice = orientFlatMeshUp(V, once);
  assert.deepEqual(twice, once);
  assert.deepEqual(once, [0, 1, 2, 0, 2, 3]);
  const el = { mesh: { vertices: V, indices: DOWN } };
  assert.deepEqual(normalsZ(el), normalsZ(el), 'building twice from one element gives the same normals');
});

test('A mesh that is not flat keeps its triangle order (a wall, a sloped roof)', () => {
  const wall = [0, 0, 0, 10, 0, 0, 10, 0, 10, 0, 0, 10];
  assert.equal(isFlatMesh(wall), false);
  assert.equal(orientFlatMeshUp(wall, DOWN), DOWN);
  const slope = [0, 0, 0, 10, 0, 0, 10, 10, 3, 0, 10, 3];
  assert.equal(isFlatMesh(slope), false);
  assert.equal(orientFlatMeshUp(slope, DOWN), DOWN);
});

test('A flat mesh with mixed windings follows the larger area', () => {
  // Big square faces down, a small one at the same height faces up.
  const v = V.concat([20, 0, 5, 21, 0, 5, 21, 1, 5, 20, 1, 5]);
  const idx = DOWN.concat([4, 5, 6, 4, 6, 7]);
  const out = orientFlatMeshUp(v, idx);
  assert.deepEqual(out.slice(0, 6), [0, 1, 2, 0, 2, 3], 'big square flipped up');
});

test('Empty and degenerate meshes do not throw', () => {
  assert.equal(isFlatMesh([]), false);
  assert.deepEqual(orientFlatMeshUp([], []), []);
  assert.equal(isFlatMesh([1, 1, 1]), false);
});

test('Each category has its own offset rank: thin finishes are nearer the camera', () => {
  const ground = polygonOffsetFor('Topography'), wall = polygonOffsetFor('Walls');
  const floor = polygonOffsetFor('Floors'), plant = polygonOffsetFor('Planting');
  assert.ok(ground.factor > wall.factor && wall.factor > floor.factor && floor.factor > plant.factor,
    'ground is furthest back, planting is in front');
  assert.deepEqual(polygonOffsetFor('Unlisted Category'), polygonOffsetFor('Walls'), 'unlisted categories take the default rank');
  assert.deepEqual(polygonOffsetFor('toString'), polygonOffsetFor('Walls'), 'object prototype names are not categories');
  assert.deepEqual(polygonOffsetFor('Floors'), polygonOffsetFor('Floors'), 'the same category always gets the same rank');
});

test('The rank table does not give every listed category one shared value', () => {
  assert.ok(new Set(Object.values(OFFSET_RANK)).size >= 3);
});
