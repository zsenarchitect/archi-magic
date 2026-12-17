// Material colour mode (issue #288): an element "color" is [r, g, b], whole numbers 0..255.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { core } from './load-core.mjs';

const { materialColor, hasMaterialColors, elementColorRgb } = core;

test('A valid color comes back as a copy', () => {
  const el = { color: [200, 30, 0] };
  const c = materialColor(el);
  assert.deepEqual(c, [200, 30, 0]);
  c[0] = 1;
  assert.deepEqual(el.color, [200, 30, 0], 'the element is not changed');
});

test('A missing or broken color is no color', () => {
  for (const bad of [undefined, null, 'red', '#ff0000', [], [1, 2], [1, 2, 3, 4], [1, 2, '3'], [1.5, 2, 3], [-1, 0, 0], [0, 256, 0], [NaN, 0, 0], { r: 1, g: 2, b: 3 }]) {
    assert.equal(materialColor({ color: bad }), null, JSON.stringify(bad));
  }
  assert.equal(materialColor(null), null);
  assert.equal(materialColor({}), null);
});

test('hasMaterialColors is true when one element has a usable color', () => {
  assert.equal(hasMaterialColors([{}, { color: [1, 2, 3] }]), true);
  assert.equal(hasMaterialColors([{}, { color: [1, 2] }]), false);
  assert.equal(hasMaterialColors([]), false);
});

test('Material mode uses the element color and falls back to the category color', () => {
  const cat = [154, 154, 150];
  assert.deepEqual(elementColorRgb({ color: [10, 120, 40] }, 'material', cat), [10, 120, 40]);
  assert.equal(elementColorRgb({}, 'material', cat), cat, 'no color: category color');
  assert.equal(elementColorRgb({ color: [0, 0, 999] }, 'material', cat), cat, 'bad color: category color');
  assert.equal(elementColorRgb({ color: [10, 120, 40] }, 'category', cat), cat, 'category mode ignores the color');
  assert.equal(elementColorRgb({ color: [10, 120, 40] }, 'other', cat), cat, 'unknown mode is category');
});
