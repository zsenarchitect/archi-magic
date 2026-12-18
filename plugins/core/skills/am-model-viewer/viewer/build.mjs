// Builds one self-contained viewer page from the template, the core module
// and a BIM JSON document. Pure string work: used by the mod's /model-view
// command ($.fs) and by the skill's node script (fs).

export const SCHEMA = 'am-model-viewer/1';
// Readers accept both names. am-bim-viewer/1 is the old name of the same shape.
export const SCHEMAS = ['am-model-viewer/1', 'am-bim-viewer/1'];

export function validateData(data) {
  const problems = [];
  if (!data || typeof data !== 'object') return ['The file is not a JSON object.'];
  if (!Array.isArray(data.elements)) problems.push('"elements" must be an array.');
  else {
    data.elements.forEach((el, i) => {
      const where = 'elements[' + i + ']';
      if (el.id === undefined) problems.push(where + ': no "id".');
      if (el.layer !== undefined && typeof el.layer !== 'string') {
        problems.push(where + ': "layer" must be a string when present.');
      }
      if (!el.mesh || !Array.isArray(el.mesh.vertices) || !Array.isArray(el.mesh.indices)) {
        problems.push(where + ': "mesh" needs "vertices" and "indices" arrays.');
      } else {
        if (el.mesh.vertices.length % 3 !== 0) problems.push(where + ': vertex count is not a multiple of 3.');
        if (el.mesh.indices.length % 3 !== 0) problems.push(where + ': index count is not a multiple of 3.');
        const n = el.mesh.vertices.length / 3;
        if (el.mesh.indices.some(k => k < 0 || k >= n)) problems.push(where + ': an index is out of range.');
      }
    });
  }
  // Optional simulation fields (issue #324). The build checks only the outer
  // shape. Invalid path entries are dropped and counted at load time by
  // normalizePaths in the core, so one bad path cannot block the model.
  if (data.paths !== undefined && !Array.isArray(data.paths)) problems.push('"paths" must be an array when present.');
  if (data.simulation !== undefined && (!data.simulation || typeof data.simulation !== 'object' || Array.isArray(data.simulation))) {
    problems.push('"simulation" must be an object when present.');
  }
  // Optional walk-through config (issue #322) inside the simulation object.
  // Only the outer shape is checked here; walkthroughConfig in the core
  // falls back to defaults for bad values, field by field.
  if (data.simulation && typeof data.simulation === 'object' && !Array.isArray(data.simulation)
      && data.simulation.walkthrough !== undefined
      && (!data.simulation.walkthrough || typeof data.simulation.walkthrough !== 'object'
        || Array.isArray(data.simulation.walkthrough))) {
    problems.push('"simulation.walkthrough" must be an object when present.');
  }
  // Optional foot-traffic operating plan (issue #321) inside the
  // simulation object. Only the outer shape is checked here;
  // footTrafficConfig in the core merges it into DEFAULT_SIM.
  if (data.simulation && typeof data.simulation === 'object' && !Array.isArray(data.simulation)
      && data.simulation.footTraffic !== undefined
      && (!data.simulation.footTraffic || typeof data.simulation.footTraffic !== 'object'
        || Array.isArray(data.simulation.footTraffic))) {
    problems.push('"simulation.footTraffic" must be an object when present.');
  }
  // Optional entourage figure config (issue #323) inside the
  // simulation object. Only the outer shape is checked here;
  // figuresConfig in the core falls back to defaults field by field.
  if (data.simulation && typeof data.simulation === 'object' && !Array.isArray(data.simulation)
      && data.simulation.figures !== undefined
      && (!data.simulation.figures || typeof data.simulation.figures !== 'object'
        || Array.isArray(data.simulation.figures))) {
    problems.push('"simulation.figures" must be an object when present.');
  }
  // Optional guided-tour config (issue #324) inside the simulation
  // object. Only the outer shape is checked here; tourConfig in the
  // core drops bad shots and counts them.
  if (data.simulation && typeof data.simulation === 'object' && !Array.isArray(data.simulation)
      && data.simulation.tour !== undefined
      && (!data.simulation.tour || typeof data.simulation.tour !== 'object'
        || Array.isArray(data.simulation.tour))) {
    problems.push('"simulation.tour" must be an object when present.');
  }
  return problems.slice(0, 20);
}

// The core is an ES module; inside the page it becomes plain declarations.
export function inlineCore(coreSource) {
  return coreSource.replace(/^export\s+/gm, '');
}

function jsonForScript(value) {
  // U+2028/2029 are legal in JS strings since ES2019; only '<' needs escaping.
  return JSON.stringify(value).replace(/</g, '\\u003c');
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
}

/** @param {{ template: string, core: string, data: any, title?: string }} options */
export function buildViewerHtml({ template, core, data, title }) {
  const problems = validateData(data);
  if (problems.length) throw new Error('Invalid BIM JSON: ' + problems.join(' '));
  const parts = template.split('/*__CORE__*/');
  if (parts.length !== 2) throw new Error('Template must hold exactly one /*__CORE__*/ marker.');
  const heading = escapeHtml(title || (data.source && data.source.title) || 'BIM viewer');
  const dataParts = (parts[0] + inlineCore(core) + parts[1]).split('/*__DATA__*/null');
  if (dataParts.length !== 2) throw new Error('Template must hold exactly one /*__DATA__*/null marker.');
  return dataParts.map(part => part.replaceAll('__TITLE__', () => heading)).join(jsonForScript(data));
}
