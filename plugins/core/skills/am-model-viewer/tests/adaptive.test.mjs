// Adaptive resolution (issue #319): GPU-timed samples in, a pixel-ratio scale out. No browser needed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { core } from './load-core.mjs';

const { ADAPT, createAdaptive, adaptGpuSample, adaptGapSample, adaptCheck, adaptPixelRatio } = core;

// One check window: n GPU samples of ms each, then a check at time t (s).
function windowOf(a, ms, t, n = ADAPT.minGpu) {
  for (let i = 0; i < n; i++) adaptGpuSample(a, ms);
  return adaptCheck(a, t * 1000);
}

test('Two slow seconds lower the scale by 20%; one slow second does not', () => {
  const a = createAdaptive();
  assert.equal(windowOf(a, 20, 1), 1, 'one slow check (often a shader compile) keeps the scale');
  assert.equal(windowOf(a, 20, 2), ADAPT.down, 'the second slow check in a row lowers it');
  const b = createAdaptive();
  windowOf(b, 20, 1); windowOf(b, 9, 2); // fast in between: the slow count starts again
  assert.equal(windowOf(b, 20, 3), 1, 'slow, fast, slow is not two slow checks in a row');
});

test('The scale never goes below its floor, and the pixel ratio never below 0.75', () => {
  const a = createAdaptive();
  for (let t = 1; t <= 40; t++) windowOf(a, 50, t);
  assert.equal(a.scale, ADAPT.minScale);
  assert.equal(adaptPixelRatio(1, a.scale), ADAPT.minRatio);
  assert.equal(adaptPixelRatio(2, 0.5), 1);
  assert.equal(adaptPixelRatio(3, 1), 2, 'device ratio capped at 2, as before');
});

test('Headroom raises the scale only while 1.44 x the pixels still fit in the raise limit', () => {
  const a = createAdaptive();
  windowOf(a, 20, 1); windowOf(a, 20, 2);
  assert.equal(a.scale, 0.8);
  // 7.5 ms x 1.44 = 10.8 ms < 11 ms: raise. 8 ms x 1.44 = 11.5 ms: hold.
  assert.equal(windowOf(a, 8, 3), 0.8, '8 ms would cost 11.5 ms at the next step');
  assert.ok(Math.abs(windowOf(a, 7.5, 4) - 0.96) < 1e-9, '7.5 ms fits: up 20%');
  assert.equal(windowOf(a, 1, 5), 1, 'capped at 1');
  assert.equal(windowOf(a, 1, 6), 1, 'no raise above 1');
});

test('At most one check a second, and only with enough samples', () => {
  const a = createAdaptive();
  windowOf(a, 20, 1);
  windowOf(a, 20, 1.5);                 // too soon: no check, samples kept
  assert.equal(a.slow, 1);
  assert.equal(windowOf(a, 20, 2.0), ADAPT.down);
  const b = createAdaptive();
  windowOf(b, 20, 1, ADAPT.minGpu - 1); // too few samples
  assert.equal(b.slow, 0);
});

test('Disjoint and invalid GPU samples are dropped', () => {
  const a = createAdaptive();
  assert.equal(adaptGpuSample(a, 30, true), false);
  assert.equal(adaptGpuSample(a, NaN), false);
  assert.equal(adaptGpuSample(a, -1), false);
  assert.equal(a.gpu.length, 0);
  assert.equal(adaptGpuSample(a, 4.2), true);
  assert.equal(a.lastGpuMs, 4.2);
});

test('Without a timer: frame gaps over 22 ms are slow; gaps of 250 ms and more never count', () => {
  const gaps = (a, ms, t) => { for (let i = 0; i < ADAPT.minGaps; i++) adaptGapSample(a, ms); return adaptCheck(a, t * 1000); };
  const a = createAdaptive();
  gaps(a, 40, 1);
  assert.equal(gaps(a, 40, 2), ADAPT.down, '40 ms gaps (25 fps) lower the scale');
  const b = createAdaptive();
  assert.equal(adaptGapSample(b, 250), false);
  assert.equal(adaptGapSample(b, 2000), false, 'a hidden tab is not slowness');
  assert.equal(gaps(b, 500, 1), 1);
  assert.equal(b.gaps.length, 0);
  const c = createAdaptive();
  gaps(c, 16, 1);
  assert.equal(gaps(c, 16, 2), 1, '60 fps is not slow');
  // Gaps never raise the scale: only a GPU time proves headroom.
  c.scale = 0.8;
  assert.equal(gaps(c, 8, 3), 0.8);
});

test('GPU time wins over frame gaps when both are present', () => {
  const a = createAdaptive();
  for (let t = 1; t <= 2; t++) {
    for (let i = 0; i < ADAPT.minGaps; i++) adaptGapSample(a, 60);
    windowOf(a, 9, t);
  }
  assert.equal(a.scale, 1, 'slow gaps but a fast GPU: keep the scale');
});
