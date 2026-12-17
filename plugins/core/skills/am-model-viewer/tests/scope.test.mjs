// Scope and clip-range guards (issue #288, follow-up item 1).
//
// A project viewer declared `function frame()` twice in one scope. In JavaScript the later
// declaration wins, so the camera fit never ran and no error showed. The camera kept its
// constructor clip range, flat surfaces flickered and ambient occlusion had no depth.
//
// 1. Each function name is declared once in the core and the page template together. The template
//    inlines the core at the core marker, so both share one module scope. A repeat inside a
//    function body is legal JavaScript, so only a check like this one finds it.
// 2. After a fit, the clip range is tight (far / near under 1e6) and holds the whole model.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from 'three';
import { core, corePath } from './load-core.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const templatePath = process.env.AM_TEMPLATE_PATH || resolve(here, '../../../../../mods/am-model-viewer/viewer/template.html');

// Blank out comments, strings, template text and regular expressions, so a name in a comment or a
// string is never read as a declaration. Line breaks stay, so line numbers stay correct.
export function codeOnly(src) {
  let out = '';
  let i = 0;
  let prev = ''; // last code character that is not white space
  const blank = s => s.replace(/[^\n]/g, ' ');
  while (i < src.length) {
    const c = src[i], n = src[i + 1];
    let j = -1;
    if (c === '/' && n === '/') j = (k => (k < 0 ? src.length : k))(src.indexOf('\n', i));
    else if (c === '/' && n === '*') j = (k => (k < 0 ? src.length : k + 2))(src.indexOf('*/', i + 2));
    else if (c === '"' || c === "'" || c === '`' || (c === '/' && (prev === '' || '(,=:[!&|?{};+-*%<>~^'.includes(prev)))) {
      let k = i + 1, inClass = false;
      while (k < src.length) {
        const ch = src[k];
        if (ch === '\\') { k += 2; continue; }
        if (c === '/' && ch === '[') inClass = true;
        else if (c === '/' && ch === ']') inClass = false;
        else if (ch === c && !inClass) break;
        else if (ch === '\n' && c !== '`') break;
        k++;
      }
      j = k + 1;
    }
    if (j >= 0) { out += blank(src.slice(i, j)); i = j; continue; }
    out += c;
    if (!/\s/.test(c)) prev = c;
    i++;
  }
  return out;
}

export function declaredFunctions(src, file) {
  const code = codeOnly(src);
  const found = [];
  const re = /\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(/g;
  let m;
  while ((m = re.exec(code))) found.push({ name: m[1], file, line: code.slice(0, m.index).split('\n').length });
  return found;
}

export function repeatedNames(decls) {
  const by = new Map();
  for (const d of decls) by.set(d.name, [...(by.get(d.name) || []), d]);
  return [...by.values()].filter(list => list.length > 1)
    .map(list => list[0].name + ' at ' + list.map(d => d.file + ':' + d.line).join(', '));
}

test('the blanking step keeps code and drops comments, strings and regular expressions', () => {
  const src = [
    'function real() {}',
    '// function inComment() {}',
    '/* function inBlock() {} */',
    "const s = 'function inString() {}';",
    'const t = `function inTemplate() {}`;',
    String.raw`const r = /^[0-9.+\-'"]$/; function afterRegex() {}`,
  ].join('\n');
  assert.deepEqual(declaredFunctions(src, 'x').map(d => d.name), ['real', 'afterRegex']);
  assert.deepEqual(declaredFunctions(src, 'x').map(d => d.line), [1, 6]);
});

test('a repeat in one function body is found (legal JavaScript, so nothing else reports it)', () => {
  const src = 'function setup() {\n  function frame() { fit(); }\n  function frame() { draw(); }\n}\n';
  assert.deepEqual(repeatedNames(declaredFunctions(src, 'page')), ['frame at page:2, page:3']);
});

test('each function name is declared once in the core and the template together', () => {
  const coreDecls = declaredFunctions(readFileSync(corePath, 'utf8'), 'viewer-core.mjs');
  const pageDecls = declaredFunctions(readFileSync(templatePath, 'utf8'), 'template.html');
  // A broken read or blanking step would find nothing and pass. Both files have many functions.
  assert.ok(coreDecls.length > 50, 'core declarations found: ' + coreDecls.length);
  assert.ok(pageDecls.length > 50, 'template declarations found: ' + pageDecls.length);
  assert.deepEqual(repeatedNames([...coreDecls, ...pageDecls]), []);
});

test('the live page exposes its clip range and browser-check asserts far / near under 1e6', () => {
  // The offline tests below prove applyView; only the built page proves the fit ran on load.
  // Guard the hook and the assertion so neither can be removed in silence.
  const template = readFileSync(templatePath, 'utf8');
  assert.ok(template.includes('camera: () => ({ projection: state.projection, near: activeCam.near, far: activeCam.far })'),
    'template.html must expose __bim.camera() with the live near and far');
  const check = readFileSync(resolve(here, 'browser-check.js'), 'utf8');
  assert.ok(check.includes('cm.far / cm.near < 1e6'), 'browser-check.js must assert far / near < 1e6');
  assert.ok(check.includes('results.clipRangePerspective') && check.includes('results.clipRangeParallel'),
    'browser-check.js must check the clip range in both projections');
});

// Clip range after a fit, on the demo building and on a site-scale model (diagonal about 3,000 ft).
const MODELS = {
  demo: { min: [0, 0, -1], max: [60, 50, 24] },
  site: { min: [-1200, -900, -5], max: [1300, 800, 160] },
};

for (const [label, bounds] of Object.entries(MODELS)) {
  for (const view of Object.keys(core.NAMED_VIEWS)) {
    for (const projection of ['perspective', 'parallel']) {
      test('clip range after a fit: ' + label + ', ' + view + ', ' + projection, () => {
        const state = core.setNamedView(core.createViewState(), view, bounds);
        state.projection = projection;
        const cams = { persp: new THREE.PerspectiveCamera(), ortho: new THREE.OrthographicCamera() };
        const cam = core.applyView(THREE, state, cams, 1.5);
        assert.ok(cam.near > 0, 'near ' + cam.near);
        assert.ok(cam.far / cam.near < 1e6, 'far / near = ' + (cam.far / cam.near).toExponential(2));
        // Every corner of the model is inside the clip range (depth along the view direction).
        const dir = new THREE.Vector3();
        cam.getWorldDirection(dir);
        for (const x of [bounds.min[0], bounds.max[0]]) for (const y of [bounds.min[1], bounds.max[1]]) {
          for (const z of [bounds.min[2], bounds.max[2]]) {
            const depth = new THREE.Vector3(x, y, z).sub(cam.position).dot(dir);
            assert.ok(depth > cam.near && depth < cam.far, 'corner ' + [x, y, z] + ' depth ' + depth.toFixed(2) + ' not in ' + cam.near + '..' + cam.far);
          }
        }
      });
    }
  }
}
