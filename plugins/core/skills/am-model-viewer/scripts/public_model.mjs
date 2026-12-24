// A public copy of a model file, built from an allow-list (issue #324).
// Only geometry, colours, known category and kind words, and numbers
// pass. Every other word from the file is left behind: element names,
// families, types, levels, layers, parameters, annotations, station
// and team names, plan labels and tour captions.
import * as core from '../viewer/viewer-core.mjs';

const {
  footSurfaceKind, planSurfaceKind, walkthroughConfig, normalizePaths, carPathKind,
  DEFAULT_SIM, FOOT_TRAFFIC_PRESETS, TOUR_SHOT_KINDS, WALKTHROUGH, TRAFFIC, CAR_PATH_KINDS,
} = core;

const CATEGORIES = ['Walls', 'Floors', 'Roofs', 'Ceilings', 'Doors', 'Windows', 'Columns',
  'Structural Columns', 'Structural Framing', 'Structural Foundations', 'Curtain Walls',
  'Curtain Panels', 'Curtain Wall Mullions', 'Stairs', 'Ramps', 'Railings', 'Rooms', 'Spaces',
  'Areas', 'Furniture', 'Furniture Systems', 'Casework', 'Specialty Equipment',
  'Plumbing Fixtures', 'Lighting Fixtures', 'Mechanical Equipment', 'Electrical Equipment',
  'Generic Models', 'Topography', 'Toposolid', 'Site', 'Parking', 'Planting', 'Entourage',
  'Mass', 'Roads'];
// Words that the plan readers understand. '' means no word is necessary.
const KIND_WORDS = ['', 'partition', 'elevator', 'stair', 'corridor', 'lobby', 'passage', 'mep',
  'imaging', 'support', 'core', 'shaft', 'exterior wall', 'room'];
// Values of text fields that the engine reads. Anything else drops.
const SAFE_WORDS = [...Object.keys(FOOT_TRAFFIC_PRESETS),
  ...Object.values(FOOT_TRAFFIC_PRESETS).flatMap(p => p.roles || []),
  'nurse', 'focus', 'parallel', 'perspective', ...TOUR_SHOT_KINDS];
const PATH_KINDS = [...CAR_PATH_KINDS, 'station', 'partition'];

const isObject = v => !!v && typeof v === 'object' && !Array.isArray(v);

// Keys that a public plan can hold: the keys of the built-in configs.
function knownKeys() {
  const keys = new Set(['enabled', 'seed', 'step', 'speed', 'startTime', 'traffic', 'footTraffic',
    'figures', 'tour', 'walkthrough', 'stations', 'preset', 'counts', 'speeds', 'shots', 'kind',
    'seconds', 'path', 'at', 'lookAt', 'lookPath', 'projection', 'eyeLevel', 'clockHour', 'heat',
    'followRole', 'eyeHeightFt', 'lensDeg', 'fadeSec', 'turnRateDegSec', 'floorZ', 'heightFt',
    'looks', 'maxFull', 'fullDistFt', 'simpleDistFt']);
  const walk = v => {
    if (!isObject(v)) return;
    for (const [k, x] of Object.entries(v)) { keys.add(k); walk(x); }
  };
  [DEFAULT_SIM, WALKTHROUGH, TRAFFIC, ...Object.values(FOOT_TRAFFIC_PRESETS).map(p => p.plan)]
    .forEach(walk);
  return keys;
}
const KEYS = knownKeys();

function clean(value) {
  if (Number.isFinite(value) || typeof value === 'boolean' || value === null) return value;
  if (typeof value === 'string') return SAFE_WORDS.includes(value) ? value : undefined;
  if (Array.isArray(value)) return value.map(clean).filter(v => v !== undefined);
  if (!isObject(value)) return undefined;
  const out = {};
  for (const [key, x] of Object.entries(value)) {
    if (!KEYS.has(key)) continue;
    const kept = clean(x);
    if (kept !== undefined) out[key] = kept;
  }
  return out;
}

function publicElement(el, index, walkCfg, warnings) {
  const foot = footSurfaceKind(el);
  const plan = planSurfaceKind(el, walkCfg);
  const out = {
    id: index + 1,
    category: CATEGORIES.includes(el.category) ? el.category : 'Generic',
    name: '',
    mesh: { vertices: el.mesh.vertices.map(Number), indices: el.mesh.indices.map(Number) },
  };
  if (Array.isArray(el.color)) out.color = el.color.slice(0, 3).map(Number);
  for (const category of [out.category, 'Generic']) {
    for (const word of KIND_WORDS) {
      const probe = { ...out, category, name: word };
      if (footSurfaceKind(probe) === foot && planSurfaceKind(probe, walkthroughConfig(null)) === plan) return probe;
    }
  }
  warnings.kindChanged++;
  return out;
}

/** Returns { model, dropped }. The input does not change. */
export function publicModel(data, { title = 'Model' } = {}) {
  const warnings = { kindChanged: 0, paths: 0 };
  const walkCfg = walkthroughConfig(data);
  const app = data.source && ['revit', 'rhino'].includes(data.source.app) ? data.source.app : undefined;
  const model = {
    schema: 'am-model-viewer/1', units: 'ft',
    source: { title, view: 'public', ...(app ? { app } : {}) },
    elements: data.elements.map((el, i) => publicElement(el, i, walkCfg, warnings)),
  };
  const paths = [];
  for (const path of normalizePaths(data).paths) {
    const raw = /^partition/.test(path.kind) ? 'partition' : (carPathKind(path) || path.kind);
    if (!PATH_KINDS.includes(raw)) { warnings.paths++; continue; }
    const out = { kind: raw, points: path.points };
    if (path.closed) out.closed = true;
    for (const key of ['heading', 'stall']) if (Number.isFinite(path[key])) out[key] = path[key];
    paths.push(out);
  }
  if (paths.length) model.paths = paths;
  if (isObject(data.simulation)) model.simulation = clean(data.simulation);
  return { model, dropped: warnings };
}

// ---- The independent check: no private word in an output ----

const ALLOWED = new Set([...CATEGORIES, 'Generic', ...KIND_WORDS, ...SAFE_WORDS, ...PATH_KINDS,
  ...KEYS, 'am-model-viewer/1', 'am-bim-viewer/1', 'ft', 'public', 'revit', 'rhino', 'model']
  .map(s => s.toLowerCase()));

function strings(value, out = []) {
  if (typeof value === 'string') out.push(value);
  else if (Array.isArray(value)) value.forEach(v => strings(v, out));
  else if (isObject(value)) Object.values(value).forEach(v => strings(v, out));
  return out;
}

/** Text of the input file that is not an engine word. Layer paths split into parts. */
export function privateWords(data) {
  const words = strings(data).flatMap(s => [s, ...s.split('::')])
    .map(s => s.trim().toLowerCase())
    .filter(s => s.length >= 3 && !ALLOWED.has(s) && !/^[\d\s.,+-]+$/.test(s));
  return [...new Set(words)];
}

const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * The terms that show in texts. A private word matches as a whole word.
 * A deny term matches anywhere, also inside a longer word.
 */
export function findLeaks(texts, { words = [], deny = [] } = {}) {
  const text = texts.join('\n').toLowerCase();
  // An engine word such as "exterior wall" is not a place to look for a name.
  const own = texts.filter(t => !ALLOWED.has(t.toLowerCase())).join('\n').toLowerCase();
  return [...new Set([
    ...deny.map(s => s.trim().toLowerCase()).filter(s => s && text.includes(s)),
    ...words.filter(w => new RegExp('(?<![a-z0-9])' + escapeRe(w) + '(?![a-z0-9])').test(own)),
  ])];
}

export const modelStrings = strings;

/** The text that a PDF from buildPdf draws. The image bytes are pixels. */
export function pdfTexts(bytes) {
  const raw = Buffer.from(bytes).toString('latin1');
  return [...raw.matchAll(/Td \(((?:\\.|[^\\)])*)\) Tj/g)].map(m => m[1].replace(/\\(.)/g, '$1'));
}
