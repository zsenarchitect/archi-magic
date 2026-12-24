// am-model-viewer core: camera math and Rhino-style input mapping.
//
// ORIENTATION CONTRACT
//   World = Revit / Rhino: right-handed, X = East, Y = North, Z = Up, decimal feet.
//   Model data stays in these coordinates. There is NO root rotation and NO
//   negative scale. three.js is Y-up only by default: we never rely on that.
//   The camera orientation is built explicitly from azimuth / elevation as a
//   right-handed basis (right, up, back), so Top view (looking down -Z) is not
//   a lookAt singularity. camera.up is set to world Z for anything else that
//   reads it.
//
//   azimuth   = angle in the XY plane of the direction target -> camera,
//               measured from +X toward +Y (radians).
//   elevation = angle of that direction above the XY plane (radians).
//
// This file has no imports. The viewer page inlines it; node tests import it.
// Functions that touch three.js take the THREE namespace as an argument.

export const WORLD_UP = [0, 0, 1];
const DEG = Math.PI / 180;

// Named views. Front = camera at -Y looking toward +Y. Right = camera at +X
// looking toward -X. Perspective = south-east iso (camera at +X, -Y, +Z).
export const NAMED_VIEWS = {
  top: { azimuth: -90 * DEG, elevation: 90 * DEG, projection: 'parallel' },
  front: { azimuth: -90 * DEG, elevation: 0, projection: 'parallel' },
  right: { azimuth: 0, elevation: 0, projection: 'parallel' },
  perspective: { azimuth: -45 * DEG, elevation: Math.atan(1 / Math.SQRT2), projection: 'perspective' },
  // View cube faces not above: Back = camera at +Y looking south; Left = camera at -X looking east;
  // Bottom = looking up +Z with north at the top of the screen (east is then on the left).
  back: { azimuth: 90 * DEG, elevation: 0, projection: 'parallel' },
  left: { azimuth: 180 * DEG, elevation: 0, projection: 'parallel' },
  bottom: { azimuth: 90 * DEG, elevation: -90 * DEG, projection: 'parallel' },
};

// Rhino mouse mapping (Windows defaults), from:
//   https://www.rhino3d.com/docs/guides/modeling/rhino-windows-navigation/
//   https://docs.mcneel.com/rhino/8/help/en-us/seealso/sak_navigate.htm
//   https://docs.mcneel.com/rhino/8/help/en-us/commands/zoom.htm
// Perspective view: right drag = rotate, Shift+right drag = pan.
// Parallel view (Top/Front/Right): right drag = pan, Ctrl+Shift+right drag = rotate.
// Both: Ctrl+right drag up/down = zoom. Wheel = zoom at cursor; Ctrl+wheel = zoom at view center.
// Left button = select. Middle drag = pan (not a Rhino default; added for laptops).
// button follows DOM MouseEvent.button: 0 left, 1 middle, 2 right.
export function mapPointer({ button, shift = false, ctrl = false, isParallel = false }) {
  if (button === 0) return 'select';
  if (button === 1) return 'pan';
  if (button !== 2) return 'none';
  if (ctrl && shift) return 'rotate';
  if (ctrl) return 'zoom';
  if (shift) return 'pan';
  return isParallel ? 'pan' : 'rotate';
}

export function mapWheel({ ctrl = false }) {
  return ctrl ? 'zoom-center' : 'zoom-cursor';
}

export function createViewState() {
  return {
    target: [0, 0, 0],
    azimuth: NAMED_VIEWS.perspective.azimuth,
    elevation: NAMED_VIEWS.perspective.elevation,
    distance: 100,
    viewHeight: 60, // parallel projection: world height of the viewport
    projection: 'perspective',
    fov: 40, // perspective vertical field of view, degrees
    aspect: 1.5, // viewport width / height; the viewer updates it
    sceneCenter: [0, 0, 0], // model bounds, for clipping planes
    sceneRadius: 50,
  };
}

// Right-handed camera basis. r = screen right, u = screen up, d = from target
// toward camera (the camera looks along -d). r x u = d.
export function cameraBasis(azimuth, elevation) {
  const ca = Math.cos(azimuth), sa = Math.sin(azimuth);
  const ce = Math.cos(elevation), se = Math.sin(elevation);
  const d = [ce * ca, ce * sa, se];
  const r = [-sa, ca, 0];
  const u = cross(d, r);
  return { r, u, d };
}

export function cross(a, b) {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function add(a, b, s = 1) {
  return [a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s];
}

export function cameraPosition(state) {
  const { d } = cameraBasis(state.azimuth, state.elevation);
  return add(state.target, d, state.distance);
}

// Half height of the visible region at the target plane, in world units.
export function halfHeight(state) {
  if (state.projection === 'parallel') return state.viewHeight / 2;
  return state.distance * Math.tan((state.fov * DEG) / 2);
}

export function setNamedView(state, name, bounds) {
  const v = NAMED_VIEWS[name];
  if (!v) throw new Error('Unknown view: ' + name);
  state.azimuth = v.azimuth;
  state.elevation = v.elevation;
  state.projection = v.projection;
  if (bounds) {
    setScene(state, bounds);
    fitBounds(state, bounds);
  }
  return state;
}

function boundsCenterRadius(bounds) {
  const c = [0, 1, 2].map(i => (bounds.min[i] + bounds.max[i]) / 2);
  const ext = [0, 1, 2].map(i => bounds.max[i] - bounds.min[i]);
  return { c, radius: Math.max(1e-6, Math.hypot(ext[0], ext[1], ext[2]) / 2) };
}

// Remember the whole model's extent. Clipping planes use it, so zooming in
// on a detail never moves the camera into the model.
export function setScene(state, bounds) {
  const { c, radius } = boundsCenterRadius(bounds);
  state.sceneCenter = c;
  state.sceneRadius = radius;
  return state;
}

// bounds = { min: [x,y,z], max: [x,y,z] }
// Keeps the view direction; centers the target on the bounds and fits their
// bounding sphere inside the viewport (both width and height).
export function fitBounds(state, bounds, margin = 1.15) {
  const { c, radius: r0 } = boundsCenterRadius(bounds);
  const radius = r0 * margin;
  const aspect = state.aspect > 0 ? state.aspect : 1;
  const halfV = (state.fov * DEG) / 2;
  const halfH = Math.atan(Math.tan(halfV) * aspect);
  state.target = c;
  state.viewHeight = (radius * 2) / Math.min(1, aspect);
  state.distance = radius / Math.sin(Math.min(halfV, halfH));
  return state;
}

// Zoom Selected (Rhino): same direction, target = element center, fitted.
export const frameBounds = fitBounds;

// Smooth camera moves: blend two states, t in 0..1 (eased by the caller).
export function interpolateView(a, b, t) {
  let dAz = b.azimuth - a.azimuth;
  dAz = Math.atan2(Math.sin(dAz), Math.cos(dAz)); // shortest way round
  const geo = (x, y) => x * Math.pow(y / x, t);
  return {
    ...b,
    target: [0, 1, 2].map(i => a.target[i] + (b.target[i] - a.target[i]) * t),
    azimuth: a.azimuth + dAz * t,
    elevation: a.elevation + (b.elevation - a.elevation) * t,
    distance: geo(a.distance, b.distance),
    viewHeight: geo(a.viewHeight, b.viewHeight),
  };
}

export function easeInOut(t) {
  return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
}

const ORBIT_RAD_PER_PX = 0.008;

// Drag (dx right, dy down, in pixels) rotates as a turntable around world Z.
// Convention: the near face of the model follows the cursor ("grab the model").
// Rhino's docs do not state the direction; this matches Rhino's behaviour as
// we know it and three.js OrbitControls. Horizon stays level: no roll ever.
export function orbit(state, dx, dy) {
  state.azimuth -= dx * ORBIT_RAD_PER_PX;
  state.elevation += dy * ORBIT_RAD_PER_PX;
  const lim = 90 * DEG;
  state.elevation = Math.max(-lim, Math.min(lim, state.elevation));
  return state;
}

// Pan so the content under the cursor follows the cursor.
export function pan(state, dx, dy, viewportHeightPx) {
  const { r, u } = cameraBasis(state.azimuth, state.elevation);
  const perPx = (2 * halfHeight(state)) / viewportHeightPx;
  state.target = add(add(state.target, r, -dx * perPx), u, dy * perPx);
  return state;
}

// Ctrl+right drag: up (dy < 0) zooms in.
export function dragZoomFactor(dy) {
  return Math.exp(dy * 0.01);
}

// Scale the view by factor (< 1 zooms in) about the point under (ndcX, ndcY)
// on the target plane. ndc = normalized device coords, -1..1, +y up.
export function zoomAt(state, factor, ndcX = 0, ndcY = 0, aspect = 1) {
  const { r, u } = cameraBasis(state.azimuth, state.elevation);
  const hh = halfHeight(state);
  const p = add(add(state.target, r, ndcX * hh * aspect), u, ndcY * hh);
  state.target = [0, 1, 2].map(i => p[i] + (state.target[i] - p[i]) * factor);
  state.distance *= factor;
  state.viewHeight *= factor;
  return state;
}

// Apply the state to a three.js camera pair. Returns the active camera.
export function applyView(THREE, state, cams, aspect) {
  const { r, u, d } = cameraBasis(state.azimuth, state.elevation);
  const cam = state.projection === 'parallel' ? cams.ortho : cams.persp;
  const hh = halfHeight(state);
  if (cam.isOrthographicCamera) {
    cam.left = -hh * aspect;
    cam.right = hh * aspect;
    cam.top = hh;
    cam.bottom = -hh;
    // Parallel camera sits outside the whole model, whatever the zoom, so the
    // near plane never cuts it. Depth comes from the scene, not the zoom.
    const off = Math.hypot(...[0, 1, 2].map(i => state.target[i] - state.sceneCenter[i]));
    const back = off + state.sceneRadius * 2 + hh;
    cam.position.fromArray(add(state.target, d, back));
    cam.near = Math.max(0.01, back * 1e-4);
    cam.far = back * 2 + state.sceneRadius * 2;
  } else {
    cam.fov = state.fov;
    cam.aspect = aspect;
    cam.position.fromArray(add(state.target, d, state.distance));
    cam.near = Math.max(0.01, state.distance / 1000);
    const off = Math.hypot(...[0, 1, 2].map(i => state.target[i] - state.sceneCenter[i]));
    cam.far = Math.max(state.distance * 100, state.distance + off + state.sceneRadius * 2);
  }
  cam.up.set(WORLD_UP[0], WORLD_UP[1], WORLD_UP[2]);
  const m = new THREE.Matrix4().makeBasis(
    new THREE.Vector3().fromArray(r),
    new THREE.Vector3().fromArray(u),
    new THREE.Vector3().fromArray(d),
  );
  cam.quaternion.setFromRotationMatrix(m);
  cam.updateProjectionMatrix();
  cam.updateMatrixWorld(true);
  return cam;
}

// Screen direction of each world axis for the gizmo: [x right, y up] per axis.
export function gizmoAxes(state) {
  const { r, u } = cameraBasis(state.azimuth, state.elevation);
  return {
    x: [r[0], u[0]],
    y: [r[1], u[1]],
    z: [r[2], u[2]],
  };
}

// Revit internal length is decimal feet.
export function formatLength(ft) {
  if (typeof ft !== 'number' || !isFinite(ft)) return String(ft);
  return ft.toFixed(2) + ' ft (' + (ft * 0.3048).toFixed(3) + ' m)';
}

export function formatParam(value) {
  if (value && typeof value === 'object' && 'v' in value) {
    const unit = value.u;
    if (unit === 'ft') return formatLength(value.v);
    if (unit === 'sq ft') return value.v.toFixed(2) + ' sq ft (' + (value.v * 0.09290304).toFixed(3) + ' m²)';
    if (unit === 'cu ft') return value.v.toFixed(2) + ' cu ft (' + (value.v * 0.0283168466).toFixed(3) + ' m³)';
    return String(value.v) + (unit ? ' ' + unit : '');
  }
  return value === null || value === undefined ? '' : String(value);
}

export function meshBounds(elements) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const el of elements) {
    const v = (el.mesh && el.mesh.vertices) || [];
    for (let i = 0; i + 2 < v.length; i += 3) {
      for (let k = 0; k < 3; k++) {
        if (v[i + k] < min[k]) min[k] = v[i + k];
        if (v[i + k] > max[k]) max[k] = v[i + k];
      }
    }
  }
  if (min[0] === Infinity) return { min: [-1, -1, -1], max: [1, 1, 1] };
  return { min, max };
}

export function elementBounds(el) {
  return meshBounds([el]);
}

// A flat mesh lies in one horizontal plane (z extent near 0 next to its xy extent). A flat mesh
// whose area-weighted normal points down lights like a hole in the ground (issue #288), so the
// triangle order is flipped to face up. The input is never changed, and a mesh that already
// faces up (or is not flat) comes back as the same array, so a second call changes nothing.
export function isFlatMesh(vertices) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i + 2 < vertices.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      if (vertices[i + k] < min[k]) min[k] = vertices[i + k];
      if (vertices[i + k] > max[k]) max[k] = vertices[i + k];
    }
  }
  if (min[0] === Infinity) return false;
  const xy = Math.max(max[0] - min[0], max[1] - min[1]);
  return xy > 0 && (max[2] - min[2]) <= xy * 1e-4;
}

export function orientFlatMeshUp(vertices, indices) {
  if (!isFlatMesh(vertices)) return indices;
  let nz = 0; // sum of the z part of each triangle normal (twice the signed area)
  for (let t = 0; t + 2 < indices.length; t += 3) {
    const a = indices[t] * 3, b = indices[t + 1] * 3, c = indices[t + 2] * 3;
    nz += (vertices[b] - vertices[a]) * (vertices[c + 1] - vertices[a + 1])
        - (vertices[b + 1] - vertices[a + 1]) * (vertices[c] - vertices[a]);
  }
  if (!(nz < 0)) return indices;
  const out = Array.from(indices);
  for (let t = 0; t + 2 < out.length; t += 3) { const tmp = out[t + 1]; out[t + 1] = out[t + 2]; out[t + 2] = tmp; }
  return out;
}

// Polygon offset rank for each category. A lower factor draws nearer the camera, so thin
// finishes (planting, floors, ceilings) sit in front of the thick things they lie on, and
// coplanar overlays sort in the same order every time. One factor for all (the old 1) gave
// them no order. Rank 1 is the default for any category that is not listed.
export const OFFSET_RANK = {
  'Topography': 0, 'Toposolid': 0, 'Structural Foundations': 0, 'Site': 0,
  'Floors': 2, 'Roofs': 2, 'Stairs': 2, 'Ramps': 2,
  'Ceilings': 3, 'Planting': 3, 'Parking': 3, 'Entourage': 3,
};
export function polygonOffsetFor(category) {
  const rank = Object.prototype.hasOwnProperty.call(OFFSET_RANK, category) ? OFFSET_RANK[category] : 1;
  return { factor: 1 - rank, units: 1 - rank };
}

// One flat-shaded three.js geometry per element (Revit coordinates as is).
export function buildElementGeometry(THREE, el) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(el.mesh.vertices, 3));
  g.setIndex(orientFlatMeshUp(el.mesh.vertices, el.mesh.indices));
  const flat = g.toNonIndexed();
  flat.computeVertexNormals();
  flat.computeBoundingSphere();
  return flat;
}

// Material colour mode (issue #288). An element may carry "color": [r, g, b], the diffuse
// colour of its main material (whole numbers 0..255, sRGB). No material name travels with it.
// Anything else (missing, wrong length, not a whole number, out of range) is "no colour".
export function materialColor(el) {
  const c = el && el.color;
  if (!Array.isArray(c) || c.length !== 3) return null;
  for (const v of c) if (typeof v !== 'number' || !Number.isInteger(v) || v < 0 || v > 255) return null;
  return c.slice();
}

// True when at least one element has a usable material colour (the Material mode is offered).
export function hasMaterialColors(elements) {
  for (const el of elements) if (materialColor(el)) return true;
  return false;
}

// The [r, g, b] an element shows in a colour mode. 'material' uses the element colour and
// falls back to the category colour when the element has none. Any other mode is 'category'.
export function elementColorRgb(el, mode, categoryRgb) {
  if (mode === 'material') return materialColor(el) || categoryRgb;
  return categoryRgb;
}

// Left click: the nearest visible element mesh under ndc ({x, y}, -1..1), or
// null for empty space. Child objects (edge lines, outlines) are never picked.
export function pickElement(raycaster, meshes, ndc, camera) {
  raycaster.setFromCamera(ndc, camera);
  const hits = raycaster.intersectObjects(meshes.filter(m => m.visible), false);
  return hits.length ? hits[0].object : null;
}

// Left click selection. A click on the selected element changes nothing, so
// the two clicks of a double-click never redraw the panel twice.
export function nextSelection(currentId, pickedEl) {
  const id = pickedEl ? pickedEl.id : null;
  return { id, isChanged: String(id) !== String(currentId) };
}

// Double-click: on an element, Zoom Selected (keep direction, target = its
// center, fit its box); on empty space, zoom extents. Returns the end state of
// the camera move; the page animates to it.
export function dblClickView(state, pickedEl, modelBounds) {
  const end = { ...state, target: state.target.slice() };
  return fitBounds(end, pickedEl ? elementBounds(pickedEl) : modelBounds);
}

// ---- World-space ground grid ----
// Minor/major spacing from the model size: about 50-500 minor cells across.
export function gridSteps(extent) {
  const minor = Math.pow(10, Math.floor(Math.log10(Math.max(extent, 1e-6) / 50)));
  return { minor, major: minor * 10 };
}

// Placement of the grid for the given (visible) model bounds: in the XY plane
// just below the lowest point, centered on the XY box, fading out at ~1.75x
// the larger XY extent.
export function gridLayout(bounds) {
  const ex = bounds.max[0] - bounds.min[0], ey = bounds.max[1] - bounds.min[1];
  const extent = Math.max(ex, ey, 1e-3);
  const { minor, major } = gridSteps(extent);
  const fade = extent * 1.75;
  return {
    center: [(bounds.min[0] + bounds.max[0]) / 2, (bounds.min[1] + bounds.max[1]) / 2],
    z: bounds.min[2] - extent * 1e-4, // a hair below the base: no z-fighting
    minor, major, fade,
  };
}

// One plane in the scene graph (not a screen overlay). A shader draws the
// lines from world XY with a radial alpha fade, so it has no hard edge.
export function createGroundGrid(THREE, bounds, color = '#f4f4f1') {
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
    uniforms: {
      uMinor: { value: 1 }, uMajor: { value: 10 }, uFade: { value: 100 },
      uCenter: { value: new THREE.Vector2() }, uColor: { value: new THREE.Color(color) }, uOpacity: { value: 1 },
      uDensityFade: { value: 1 }, // 1: lines fade out where cells get denser than a few px (no moire); 0: off (test control)
    },
    vertexShader: 'varying vec3 vWorld; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vWorld = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }',
    fragmentShader: [
      'uniform float uMinor; uniform float uMajor; uniform float uFade; uniform vec2 uCenter; uniform vec3 uColor; uniform float uOpacity; uniform float uDensityFade;',
      'varying vec3 vWorld;',
      // Anti-aliased line coverage from fwidth(); then fade by screen-space density: fwidth(q) is
      // cells per pixel, so as one cell shrinks from ~25 px to ~6 px (far away, or grazing angles)
      // the lines fade to 0 and dissolve into the clean background instead of aliasing into moire.
      'float gridLine(vec2 p, float s) { vec2 q = p / s; vec2 w = fwidth(q); vec2 g = abs(fract(q - 0.5) - 0.5) / w; float line = 1.0 - min(min(g.x, g.y), 1.0);',
      '  float dens = max(w.x, w.y); return line * mix(1.0, 1.0 - smoothstep(0.04, 0.16, dens), uDensityFade); }',
      'void main() {',
      '  vec2 p = vWorld.xy;',
      '  float d = length(p - uCenter);',
      '  float fade = 1.0 - smoothstep(uFade * 0.3, uFade, d);',
      '  float a = max(gridLine(p, uMinor) * 0.16, gridLine(p, uMajor) * 0.38) * fade * uOpacity;',
      '  if (a < 0.004) discard;',
      '  gl_FragColor = vec4(uColor, a);',
      '}',
    ].join('\n'),
  });
  const grid = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat); // PlaneGeometry lies in XY: right for Z up
  grid.name = 'ground-grid';
  grid.renderOrder = -1; // drawn before the model
  grid.userData.isGrid = true;
  placeGroundGrid(grid, bounds);
  return grid;
}

export function placeGroundGrid(grid, bounds) {
  const g = gridLayout(bounds);
  grid.position.set(g.center[0], g.center[1], g.z);
  grid.scale.set(g.fade, g.fade, 1);
  const u = grid.material.uniforms;
  u.uMinor.value = g.minor; u.uMajor.value = g.major; u.uFade.value = g.fade;
  u.uCenter.value.set(g.center[0], g.center[1]);
  grid.updateMatrixWorld(true);
  return g;
}

// ---- Scene colors per theme (design/DESIGN-SYSTEM.md, "selected (3D)") ----
// tokens: CSS token values read from the page: v0..v7 ('#rrggbb'), ink, ink2, line.
// Night: the selected element turns paper with an ink hairline outline.
// Paper: the inverse, an ink element with a paper hairline outline.
// Hover lifts the category value a little toward the selection value.
export function scenePalette(theme, tokens) {
  const isNight = theme === 'night';
  const steps = {};
  for (const k of [2, 3, 4, 5, 6]) steps[k] = tokens['v' + k];
  const selected = isNight ? tokens.v7 : tokens.v0;
  return {
    theme: isNight ? 'night' : 'paper',
    steps,
    selected,
    outline: isNight ? tokens.v0 : tokens.v7,
    hoverToward: selected,
    hoverLift: 0.22,
    edge: tokens.v0,
    edgeOpacity: isNight ? 0.7 : 0.5,
    grid: tokens.line,
    gizmo: tokens.ink2 || tokens.ink, // the axis gizmo is quiet: --ink-2
  };
}

// ---- Static SVG rendering, for surfaces without WebGL (the inline pane) ----
// Same camera math as the 3D page. Painter's algorithm, flat shading.
// Categories are told apart by VALUE, not hue (design/DESIGN-SYSTEM.md):
// each category gets one step of the gray scale --v2..--v6 (design/tokens.css).
// The 3D page reads the steps from CSS at runtime; VALUE_RGB is the same scale
// as literal RGB for surfaces without CSS (the inline pane SVG, node tests).
export const VALUE_RGB = {
  0: [10, 10, 10], 2: [58, 58, 56], 3: [107, 107, 104], 4: [154, 154, 150], 5: [201, 201, 196], 6: [231, 231, 227], 7: [244, 244, 241],
};
export const CATEGORY_STEP = {
  Floors: 2, Roofs: 3, Walls: 4, Columns: 5, 'Structural Columns': 5, Doors: 6, Windows: 6,
};
const EXTRA_STEPS = [3, 5, 2, 6, 4];

// Category -> value step (2..6), in first-seen order for unknown categories.
export function categoryValues(elements) {
  const out = {};
  let extra = 0;
  for (const el of elements) {
    const cat = el.category || 'Generic';
    if (!(cat in out)) out[cat] = CATEGORY_STEP[cat] || EXTRA_STEPS[extra++ % EXTRA_STEPS.length];
  }
  return out;
}

// Category -> [r, g, b] of its value step.
export function categoryColors(elements) {
  const steps = categoryValues(elements);
  const out = {};
  for (const cat of Object.keys(steps)) out[cat] = VALUE_RGB[steps[cat]].slice();
  return out;
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
}

export function renderSvg(elements, state, opts = {}) {
  const width = opts.width || 640, height = opts.height || 400;
  const hidden = new Set(opts.hidden || []);
  const selected = opts.selected === undefined || opts.selected === null ? null : String(opts.selected);
  const maxTriangles = opts.maxTriangles || 1800;
  const { r, u, d } = cameraBasis(state.azimuth, state.elevation);
  const hh = halfHeight(state);
  const scale = height / 2 / hh;
  const isPersp = state.projection !== 'parallel';
  const light = [-0.35, -0.55, 0.76];
  const cats = categoryColors(elements);
  const tris = [];
  let total = 0;
  for (const el of elements) {
    const cat = el.category || 'Generic';
    if (hidden.has(cat)) continue;
    const v = el.mesh.vertices, ix = el.mesh.indices;
    const isSel = selected !== null && String(el.id) === selected;
    for (let t = 0; t + 2 < ix.length; t += 3) {
      total++;
      const pts = [], world = [];
      let depth = 0, behind = false;
      for (let k = 0; k < 3; k++) {
        const p = [v[ix[t + k] * 3], v[ix[t + k] * 3 + 1], v[ix[t + k] * 3 + 2]];
        world.push(p);
        const q = [p[0] - state.target[0], p[1] - state.target[1], p[2] - state.target[2]];
        const x = q[0] * r[0] + q[1] * r[1] + q[2] * r[2];
        const y = q[0] * u[0] + q[1] * u[1] + q[2] * u[2];
        const z = q[0] * d[0] + q[1] * d[1] + q[2] * d[2];
        if (isPersp && state.distance - z <= 1e-3) behind = true;
        const f = isPersp ? state.distance / Math.max(1e-6, state.distance - z) : 1;
        pts.push([width / 2 + x * f * scale, height / 2 - y * f * scale]);
        depth += z;
      }
      if (behind) continue;
      const n = cross(
        [world[1][0] - world[0][0], world[1][1] - world[0][1], world[1][2] - world[0][2]],
        [world[2][0] - world[0][0], world[2][1] - world[0][1], world[2][2] - world[0][2]]);
      const len = Math.hypot(n[0], n[1], n[2]) || 1;
      const shade = 0.55 + 0.45 * Math.abs((n[0] * light[0] + n[1] * light[1] + n[2] * light[2]) / len);
      // The selected element turns flat paper (--v7), so it reads at a glance.
      const rgb = isSel ? VALUE_RGB[7] : cats[cat].map(c => Math.round(Math.min(255, c * shade)));
      tris.push({ depth: depth / 3, pts, rgb, el, isSel });
    }
  }
  tris.sort((a, b) => a.depth - b.depth); // far first
  const drawn = tris.length > maxTriangles ? tris.slice(tris.length - maxTriangles) : tris;
  // Consecutive triangles of one element share a <g> with a <title> (hover text).
  let body = '';
  let open = null;
  for (const t of drawn) {
    if (t.el !== open) {
      if (open) body += '</g>';
      open = t.el;
      const title = [open.name || open.category, 'ID ' + open.id, open.category, open.type, open.level].filter(Boolean).join(' | ');
      body += '<g><title>' + esc(title) + '</title>';
    }
    const fill = 'rgb(' + t.rgb.join(',') + ')';
    body += '<path d="M' + t.pts.map(p => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join('L') + 'Z" fill="' + fill + '" stroke="' + fill + '" stroke-width=".6"/>';
  }
  if (open) body += '</g>';
  // The one focal dot: an ink dot ringed in paper at the selected element's center.
  let dot = '';
  const selTris = drawn.filter(t => t.isSel);
  if (selTris.length) {
    let sx = 0, sy = 0, n = 0;
    for (const t of selTris) for (const p of t.pts) { sx += p[0]; sy += p[1]; n++; }
    dot = '<circle cx="' + (sx / n).toFixed(1) + '" cy="' + (sy / n).toFixed(1) + '" r="4.5" fill="rgb(' + VALUE_RGB[0].join(',') + ')" stroke="rgb(' + VALUE_RGB[7].join(',') + ')" stroke-width="1.5"/>';
  }
  // Axis gizmo, bottom-left, without hue: X solid, Y dashed, Z dotted, each labeled.
  const gx = 34, gy = height - 34;
  const ink = opts.ink || 'rgb(' + VALUE_RGB[7].join(',') + ')';
  let gizmo = '';
  for (const [k, lab, dash, w] of [[0, 'X', '', 2], [1, 'Y', '4 3', 1.6], [2, 'Z', '0.1 3.4', 2.2]]) {
    gizmo += '<line x1="' + gx + '" y1="' + gy + '" x2="' + (gx + r[k] * 22).toFixed(1) + '" y2="' + (gy - u[k] * 22).toFixed(1) + '" stroke="' + ink + '" stroke-width="' + w + '" stroke-linecap="round"' + (dash ? ' stroke-dasharray="' + dash + '"' : '') + '/>' +
      '<text x="' + (gx + r[k] * 30).toFixed(1) + '" y="' + (gy - u[k] * 30 + 4).toFixed(1) + '" fill="' + ink + '" font-size="11" font-family="IBM Plex Mono, ui-monospace, Consolas, monospace" font-weight="500" text-anchor="middle">' + lab + '</text>';
  }
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + width + '" height="' + height + '" viewBox="0 0 ' + width + ' ' + height + '">' +
    '<rect width="100%" height="100%" fill="' + (opts.background || '#0a0a0a') + '"/>' + body + dot + gizmo + '</svg>';
  return { svg, drawn: drawn.length, total, isCut: drawn.length < tris.length };
}

// ---- First-person walk (Z up) ----
// yaw: plan angle of the look direction from +X toward +Y (radians); pitch: up/down, clamped.
// Moving uses only the XY plane of the look direction, so looking up never flies you up.
export const WALK = { eye: 5.5, speed: 4.5, run: 3, accel: 10, fov: 70, lookRadPerPx: 0.0025, pitchMax: 85 * DEG, stopAt: 1, followRate: 10, stepUp: 2 };

// Start at the view target dropped to the floor under it, looking along the view direction
// flattened to XY. floorZ(x, y, zFrom) returns the floor height under a point, or null.
export function enterWalk(state, floorZ) {
  const { d } = cameraBasis(state.azimuth, state.elevation);
  const flat = Math.hypot(d[0], d[1]);
  const yaw = flat > 1e-6 ? Math.atan2(-d[1], -d[0]) : state.azimuth + Math.PI;
  const [x, y, z0] = state.target;
  const f = floorZ ? floorZ(x, y, z0 + WALK.stepUp) : null; // the floor just below the target, not the roof
  return {
    saved: { ...state, target: state.target.slice() },
    pos: [x, y, f === null || f === undefined ? z0 + WALK.eye : f + WALK.eye],
    yaw, pitch: 0, vel: [0, 0], eyeOffset: 0, isCollision: true,
  };
}

// Mouse look: +dx turns right (clockwise in plan), +dy looks down.
export function walkLook(w, dx, dy) {
  w.yaw -= dx * WALK.lookRadPerPx;
  w.pitch = Math.max(-WALK.pitchMax, Math.min(WALK.pitchMax, w.pitch - dy * WALK.lookRadPerPx));
  return w;
}

// One fixed time step. keys: { forward, back, left, right, up, down, run } (booleans).
// env.floorZ(x, y, zFrom) -> floor height or null; env.hitDist(origin, dir2, max) -> distance to
// the nearest wall along the XY direction, or null.
export function walkStep(w, keys, dt, env = {}) {
  const fwd = [Math.cos(w.yaw), Math.sin(w.yaw)], right = [Math.sin(w.yaw), -Math.cos(w.yaw)];
  const f = (keys.forward ? 1 : 0) - (keys.back ? 1 : 0), s = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
  let want = [fwd[0] * f + right[0] * s, fwd[1] * f + right[1] * s];
  const n = Math.hypot(want[0], want[1]);
  const speed = WALK.speed * (keys.run ? WALK.run : 1);
  want = n > 0 ? [want[0] / n * speed, want[1] / n * speed] : [0, 0];
  const k = Math.min(1, WALK.accel * dt); // smooth start and stop
  w.vel = [w.vel[0] + (want[0] - w.vel[0]) * k, w.vel[1] + (want[1] - w.vel[1]) * k];
  let step = [w.vel[0] * dt, w.vel[1] * dt];
  const len = Math.hypot(step[0], step[1]);
  if (len > 1e-9 && w.isCollision && env.hitDist) {
    const dir = [step[0] / len, step[1] / len];
    const hit = env.hitDist(w.pos, dir, len + WALK.stopAt);
    if (hit !== null && hit !== undefined) {
      const allowed = Math.max(0, hit - WALK.stopAt);
      step = [dir[0] * Math.min(len, allowed), dir[1] * Math.min(len, allowed)];
      if (allowed < len) w.vel = [0, 0];
    }
  }
  w.pos[0] += step[0]; w.pos[1] += step[1];
  const feet = w.pos[2] - WALK.eye - w.eyeOffset; // where the feet are now (before this step's Q/E)
  w.eyeOffset += ((keys.up ? 1 : 0) - (keys.down ? 1 : 0)) * WALK.speed * dt;
  const floor = env.floorZ ? env.floorZ(w.pos[0], w.pos[1], feet + WALK.stepUp) : null;
  const targetZ = (floor === null || floor === undefined ? feet : floor) + WALK.eye + w.eyeOffset;
  w.pos[2] += (targetZ - w.pos[2]) * Math.min(1, WALK.followRate * dt); // stairs and floors, smoothed
  return w;
}

// The page camera for a walk: perspective, eye at pos, looking along yaw/pitch.
export function walkView(w, state) {
  const look = [Math.cos(w.pitch) * Math.cos(w.yaw), Math.cos(w.pitch) * Math.sin(w.yaw), Math.sin(w.pitch)];
  return {
    ...state, projection: 'perspective', fov: WALK.fov, distance: 1,
    target: [w.pos[0] + look[0], w.pos[1] + look[1], w.pos[2] + look[2]],
    azimuth: Math.atan2(-look[1], -look[0]), elevation: -w.pitch,
  };
}

// Where a left click picks in walk mode. With the pointer locked the pointer is hidden and frozen,
// so the click picks what is under the screen center (the crosshair). Otherwise it picks under the
// cursor. rect is the canvas bounding box (left, top, width, height) in page pixels.
export function walkPickPoint(isLocked, clientX, clientY, rect) {
  return isLocked ? { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 } : { x: clientX, y: clientY };
}

// ---- Adaptive resolution (issue #319) ----
// The page times the GPU work of each frame with a WebGL timer query (EXT_disjoint_timer_query_webgl2)
// and feeds the milliseconds here. The browser frame rate is not used when a timer exists: a throttled
// or background tab measures the throttle, not the viewer. A check runs at most once a second, on the
// median of at least 8 samples. Two slow checks in a row lower the scale by 20% (one slow check is often
// a shader compile). The scale goes up 20% again while the next step still fits: 1.2 x the scale is
// 1.44 x the pixels. Without a timer, only frame gaps from a continuous loop count, and gaps over
// 250 ms (a hidden tab, an idle page) never count.
export const ADAPT = {
  budgetMs: 13, raiseMs: 11, gapSlowMs: 22, gapIgnoreMs: 250, checkMs: 1000,
  minGpu: 8, minGaps: 30, slowChecks: 2, down: 0.8, up: 1.2,
  minScale: 0.4, maxScale: 1, minRatio: 0.75, maxRatio: 2,
};

export function createAdaptive() {
  return { scale: 1, gpu: [], gaps: [], slow: 0, lastCheck: -Infinity, lastGpuMs: null, changes: 0 };
}

// One GPU time in ms. A disjoint result (the GPU clock was interrupted) is not valid; drop it.
export function adaptGpuSample(a, ms, isDisjoint = false) {
  if (isDisjoint || !Number.isFinite(ms) || ms < 0) return false;
  a.gpu.push(ms); a.lastGpuMs = ms;
  return true;
}

// One gap between two frames of a continuous loop, in ms.
export function adaptGapSample(a, gapMs) {
  if (!(gapMs > 0) || gapMs >= ADAPT.gapIgnoreMs) return false;
  a.gaps.push(gapMs);
  return true;
}

function median(v) { const s = v.slice().sort((x, y) => x - y); return s[s.length >> 1]; }

// Returns the scale to use now. GPU samples win over frame gaps when there are enough of them.
export function adaptCheck(a, now) {
  if (now - a.lastCheck < ADAPT.checkMs) return a.scale;
  if (a.gpu.length < ADAPT.minGpu && a.gaps.length < ADAPT.minGaps) return a.scale;
  a.lastCheck = now;
  const g = a.gpu.length >= ADAPT.minGpu ? median(a.gpu) : null;
  const f = a.gaps.length ? median(a.gaps) : 0;
  a.gpu = []; a.gaps = [];
  const isSlow = g !== null ? g > ADAPT.budgetMs : f > ADAPT.gapSlowMs;
  a.slow = isSlow ? a.slow + 1 : 0;
  let next = a.scale;
  if (a.slow >= ADAPT.slowChecks) { next = Math.max(ADAPT.minScale, a.scale * ADAPT.down); a.slow = 0; }
  else if (g !== null && a.scale < ADAPT.maxScale && g * ADAPT.up * ADAPT.up < ADAPT.raiseMs) next = Math.min(ADAPT.maxScale, a.scale * ADAPT.up);
  if (Math.abs(next - a.scale) > 1e-3) { a.scale = next; a.changes++; }
  return a.scale;
}

// The renderer pixel ratio for a device pixel ratio and a scale. Never below 0.75, never above 2.
export function adaptPixelRatio(devicePixelRatio, scale) {
  const base = Math.min(ADAPT.maxRatio, devicePixelRatio || 1);
  return Math.min(ADAPT.maxRatio, Math.max(ADAPT.minRatio, base * scale));
}

// ---- View cube (Revit conventions, Z up, Y = north) ----
// Each face's normal points from the model toward the camera that looks at that face:
// FRONT = camera south looking north; BACK = camera north looking south; RIGHT = camera east
// looking west; LEFT = camera west looking east; TOP looks down; BOTTOM looks up.
// a and b span the face (cell column and row directions, b is "up" on the face as drawn).
export const CUBE_FACES = {
  front: { n: [0, -1, 0], a: [1, 0, 0], b: [0, 0, 1] },
  back: { n: [0, 1, 0], a: [-1, 0, 0], b: [0, 0, 1] },
  right: { n: [1, 0, 0], a: [0, 1, 0], b: [0, 0, 1] },
  left: { n: [-1, 0, 0], a: [0, -1, 0], b: [0, 0, 1] },
  top: { n: [0, 0, 1], a: [1, 0, 0], b: [0, 1, 0] },
  bottom: { n: [0, 0, -1], a: [1, 0, 0], b: [0, -1, 0] },
};
const faceOfNormal = v => Object.keys(CUBE_FACES).find(k => CUBE_FACES[k].n.every((x, i) => x === v[i]));

// A cube region (1 face, 2 faces = an edge, 3 faces = a corner) -> the camera to go to.
// Faces give the parallel view of that face; edges and corners keep the current projection.
// Looking straight down or up, north stays at the top of the screen (BOTTOM: east is on the left).
export function cubeView(names) {
  const s = [0, 0, 0];
  for (const k of names) CUBE_FACES[k].n.forEach((v, i) => { s[i] += v; });
  const len = Math.hypot(s[0], s[1], s[2]);
  const d = s.map(v => v / len);
  let azimuth, elevation;
  if (Math.abs(d[2]) > 1 - 1e-9) { elevation = Math.sign(d[2]) * 90 * DEG; azimuth = d[2] > 0 ? -90 * DEG : 90 * DEG; }
  else { azimuth = Math.atan2(d[1], d[0]); elevation = Math.asin(d[2]); }
  return { azimuth, elevation, projection: names.length === 1 ? 'parallel' : null };
}

const CELL = [[-1, -0.56], [-0.56, 0.56], [0.56, 1]];
// The visible faces of the unit cube as seen by the camera, in screen units (x right, y up),
// each split into a 3x3 grid: the center cell is the face, edge cells the edges, corner cells the corners.
export function cubeLayout(state) {
  const { r, u, d } = cameraBasis(state.azimuth, state.elevation);
  const scr = p => [p[0] * r[0] + p[1] * r[1] + p[2] * r[2], p[0] * u[0] + p[1] * u[1] + p[2] * u[2]];
  const faces = [];
  for (const [name, f] of Object.entries(CUBE_FACES)) {
    const facing = f.n[0] * d[0] + f.n[1] * d[1] + f.n[2] * d[2];
    if (facing <= 1e-6) continue;
    const at = (x, y) => scr([0, 1, 2].map(i => f.n[i] + f.a[i] * x + f.b[i] * y));
    const cells = [];
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) {
      const [x0, x1] = CELL[i], [y0, y1] = CELL[j];
      const names = [name];
      if (i !== 1) names.push(faceOfNormal(f.a.map(v => v * (i - 1))));
      if (j !== 1) names.push(faceOfNormal(f.b.map(v => v * (j - 1))));
      cells.push({ names, pts: [at(x0, y0), at(x1, y0), at(x1, y1), at(x0, y1)] });
    }
    faces.push({ name, facing, outline: [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1)], center: at(0, 0), cells });
  }
  // The compass ring lies in the XY plane under the cube; N = +Y.
  const ring = [];
  for (let k = 0; k <= 48; k++) { const t = (k / 48) * 2 * Math.PI; ring.push(scr([Math.cos(t) * 1.5, Math.sin(t) * 1.5, -1])); }
  const compass = { N: scr([0, 1.95, -1]), E: scr([1.95, 0, -1]), S: scr([0, -1.95, -1]), W: scr([-1.95, 0, -1]) };
  return { faces, ring, compass };
}

// ---- Cursors: soft, rounded SVG shapes, value palette only ----
// Paper fill with an ink outline on BOTH themes: paper is the most legible
// mark on the night field, and the ink outline separates it on paper.
// Paper theme: a soft dark drop shadow. Night theme: a dark shadow cannot
// show on near-black, so a soft paper halo (a glow) takes its place.
// Shapes keep >= 3px padding inside the 32px canvas so the blur is not clipped.
export const CURSOR_INK = '#0a0a0a';
export const CURSOR_PAPER = '#f4f4f1';
const PLUMP_ARROW = 'M7.5 4.8 L7.5 21.6 Q7.5 24.2 9.6 22.6 L12.4 20.4 L14.9 25.6 Q15.7 27.2 17.3 26.5 L18.9 25.8 Q20.5 25.1 19.7 23.5 L17.3 18.4 L21.3 18.2 Q23.9 18.1 22.1 16.3 L9.9 4.8 Q7.5 2.9 7.5 4.8 Z';
// An open hand for petting the cat: four fingers, a thumb and a palm, one outline. hand2 and handb are the same hand
// turned a little each way: the page swaps them while you stroke the cat, so the hand seems to move.
const HAND = 'M9 19 Q5.6 15.5 7.6 12.6 Q9.6 11.2 11.4 14.2 L11.4 8.2 Q11.4 5.6 13.4 5.6 Q15.4 5.6 15.4 8.2 L15.4 11.6 L15.4 6.2 Q15.4 3.6 17.4 3.6 Q19.4 3.6 19.4 6.2 L19.4 11.6 L19.4 7.4 Q19.4 4.9 21.3 4.9 Q23.2 4.9 23.2 7.4 L23.2 12.2 L23.2 10.4 Q23.2 8.4 24.9 8.4 Q26.6 8.4 26.6 10.4 L26.6 19.4 Q26.6 27.4 18.6 27.6 L15.6 27.6 Q10.4 27.4 9 19 Z';
export const CURSOR_SHAPES = {
  idle: { hot: [8, 5], fill: PLUMP_ARROW },
  hover: { hot: [8, 5], fill: PLUMP_ARROW, dot: [24.6, 24.2] },
  rotate: { hot: [16, 16], strokes: [['M22.6 12.2 A7.6 7.6 0 1 0 22.2 20.6', 6.2, 3], ['M18.6 12.4 L22.8 12.6 L23.2 8.4', 6.2, 3]] },
  pan: { hot: [16, 16], strokes: [['M12.4 9 L16 5.4 L19.6 9', 5.6, 2.6], ['M12.4 23 L16 26.6 L19.6 23', 5.6, 2.6], ['M9 12.4 L5.4 16 L9 19.6', 5.6, 2.6], ['M23 12.4 L26.6 16 L23 19.6', 5.6, 2.6]], center: 3.2 },
  zoom: { hot: [13, 13], strokes: [['M19.4 19.4 L25.4 25.4', 7.6, 4.2], ['M13 6 A7 7 0 1 0 13 20 A7 7 0 1 0 13 6 Z', 6, 3]], plus: [13, 13, 3] },
  hand: { hot: [17, 12], fill: HAND },
  hand2: { hot: [17, 12], fill: HAND, turn: 14 },
  handb: { hot: [17, 12], fill: HAND, turn: -14 },
};

export function cursorSvg(name, theme = 'paper', opts = {}) {
  const s = CURSOR_SHAPES[name];
  if (!s) throw new Error('Unknown cursor ' + name);
  const isNight = theme === 'night';
  const shadow = isNight
    ? '<feDropShadow dx="0" dy="0" stdDeviation="1.1" flood-color="' + CURSOR_PAPER + '" flood-opacity="0.35"/>'
    : '<feDropShadow dx="0.6" dy="1.2" stdDeviation="1.1" flood-color="' + CURSOR_INK + '" flood-opacity="0.45"/>';
  const hasFilter = opts.filter !== false;
  let body = '';
  if (s.fill) body += '<path d="' + s.fill + '"' + (s.turn ? ' transform="rotate(' + s.turn + ' 16 20)"' : '') + ' fill="' + CURSOR_PAPER + '" stroke="' + CURSOR_INK + '" stroke-width="2.2" stroke-linejoin="round"/>';
  for (const [d, outer] of s.strokes || []) body += '<path d="' + d + '" fill="none" stroke="' + CURSOR_INK + '" stroke-width="' + outer + '" stroke-linecap="round" stroke-linejoin="round"/>';
  for (const [d, , inner] of s.strokes || []) body += '<path d="' + d + '" fill="none" stroke="' + CURSOR_PAPER + '" stroke-width="' + inner + '" stroke-linecap="round" stroke-linejoin="round"/>';
  if (s.center) body += '<circle cx="16" cy="16" r="' + s.center + '" fill="' + CURSOR_INK + '" stroke="' + CURSOR_PAPER + '" stroke-width="1.6"/>';
  if (s.plus) {
    const [x, y, h] = s.plus;
    body += '<path d="M' + (x - h) + ' ' + y + ' L' + (x + h) + ' ' + y + ' M' + x + ' ' + (y - h) + ' L' + x + ' ' + (y + h) + '" stroke="' + CURSOR_INK + '" stroke-width="1.8" stroke-linecap="round"/>';
  }
  if (s.dot) body += '<circle cx="' + s.dot[0] + '" cy="' + s.dot[1] + '" r="3.6" fill="' + CURSOR_INK + '" stroke="' + CURSOR_PAPER + '" stroke-width="1.6"/>';
  return '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">' +
    (hasFilter ? '<defs><filter id="s" x="-30%" y="-30%" width="160%" height="160%">' + shadow + '</filter></defs><g filter="url(#s)">' : '<g>') +
    body + '</g></svg>';
}

export function cursorCss(name, theme = 'paper') {
  const s = CURSOR_SHAPES[name];
  const fallback = { idle: 'default', hover: 'pointer', rotate: 'grabbing', pan: 'move', zoom: 'zoom-in', hand: 'grab', hand2: 'grabbing', handb: 'grabbing' }[name];
  return 'url("data:image/svg+xml,' + encodeURIComponent(cursorSvg(name, theme)) + '") ' + s.hot[0] + ' ' + s.hot[1] + ', ' + fallback;
}

// ---- Gumball: manual move / rotate edits (viewer copy only) ----
// Handles: 'x', 'y', 'z' move along world X (east), Y (north), Z (up);
// 'rz' rotates about world Z through the element's center. Rotation is
// counterclockwise-positive in plan (seen from above), as in Revit.
export const GUMBALL = { moveSnap: 0.5, rotateSnap: 5 };
const AXIS_INDEX = { x: 0, y: 1, z: 2 };

export function snapTo(value, step) {
  return Math.round(value / step) * step + 0; // + 0 turns -0 into 0
}

// World units per screen pixel at the target plane.
export function worldPerPixel(state, viewportHeightPx) {
  return (halfHeight(state) * 2) / Math.max(1, viewportHeightPx);
}

// A gumball drag from screen point a to b (page pixels, y down).
// view: { height } of the viewport in px, and for 'rz' the screen point of the
// rotation center as view.pivot. Returns { move: [dx, dy, dz] } in ft, or
// { rotateZ } in degrees. isFree (Alt held) turns snapping off.
export function gumballDrag(handle, state, a, b, view, isFree = false) {
  const basis = cameraBasis(state.azimuth, state.elevation);
  if (handle in AXIS_INDEX) {
    const k = AXIS_INDEX[handle];
    const s = [basis.r[k], basis.u[k]]; // screen direction of the world axis, y up
    const len2 = s[0] * s[0] + s[1] * s[1];
    const move = [0, 0, 0];
    if (len2 > 0.04) { // an axis that points at the viewer cannot be dragged along
      const d = [b.x - a.x, -(b.y - a.y)];
      const amount = ((d[0] * s[0] + d[1] * s[1]) / len2) * worldPerPixel(state, view.height);
      move[k] = isFree ? amount : snapTo(amount, GUMBALL.moveSnap);
    }
    return { move };
  }
  if (handle === 'rz') {
    let deg;
    const se = Math.sin(state.elevation);
    if (Math.abs(se) < 0.2) {
      deg = (b.x - a.x) * 0.5; // ring seen edge-on: a horizontal drag turns it
    } else {
      const p = view.pivot;
      const a0 = Math.atan2(-(a.y - p.y), a.x - p.x), a1 = Math.atan2(-(b.y - p.y), b.x - p.x);
      let t = a1 - a0;
      while (t > Math.PI) t -= 2 * Math.PI;
      while (t < -Math.PI) t += 2 * Math.PI;
      deg = ((t * 180) / Math.PI) * Math.sign(se); // seen from below, screen CCW is plan CW
    }
    return { rotateZ: isFree ? deg : snapTo(deg, GUMBALL.rotateSnap) };
  }
  throw new Error('Unknown gumball handle ' + handle);
}

// Pending edits: one record per element, in the order first edited.
// Final position = rotate the original about pivot (its original center) by
// rotateZ, then translate by move. A later rotation turns about the current
// center (pivot + move), and this form composes that exactly.
export function createEdits() {
  return { order: [], byId: {} };
}

export function editRecord(edits, el) {
  const key = String(el.id);
  if (!edits.byId[key]) {
    const b = elementBounds(el);
    edits.byId[key] = { id: el.id, el, move: [0, 0, 0], rotateZ: 0, pivot: [0, 1, 2].map(i => (b.min[i] + b.max[i]) / 2) };
    edits.order.push(key);
  }
  return edits.byId[key];
}

export function applyDrag(record, result) {
  if (result.move) record.move = record.move.map((v, i) => v + result.move[i]);
  if (result.rotateZ) record.rotateZ += result.rotateZ;
  return record;
}

// One drag on one element. update() previews the drag result on top of the
// record as it was at the start; cancel() (Esc) puts it back; commit() keeps
// it (and drops a record the drag left without any change).
export function beginGumballDrag(edits, el) {
  const isNew = !edits.byId[String(el.id)];
  const record = editRecord(edits, el);
  const base = { move: record.move.slice(), rotateZ: record.rotateZ };
  const reset = () => { record.move = base.move.slice(); record.rotateZ = base.rotateZ; };
  return {
    record,
    update(result) { reset(); return applyDrag(record, result); },
    cancel() { if (isNew) undoEdit(edits, el.id); else reset(); },
    commit() { if (isNew && isIdentity(record)) undoEdit(edits, el.id); return record; },
  };
}

export function isIdentity(record) {
  return record.move.every(v => Math.abs(v) < 1e-9) && Math.abs(record.rotateZ % 360) < 1e-9;
}

export function undoEdit(edits, id) {
  const key = String(id);
  delete edits.byId[key];
  edits.order = edits.order.filter(k => k !== key);
}

export function clearEdits(edits) {
  edits.order = [];
  edits.byId = {};
}

export function pendingEdits(edits) {
  return edits.order.map(k => edits.byId[k]).filter(r => !isIdentity(r));
}

// Column-major 4x4 (three.js Matrix4.fromArray order) for a record.
export function editMatrix(record) {
  const t = (record.rotateZ * Math.PI) / 180, c = Math.cos(t), s = Math.sin(t);
  const [px, py] = record.pivot, [mx, my, mz] = record.move;
  const tx = px + mx - (c * px - s * py), ty = py + my - (s * px + c * py);
  return [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, tx, ty, mz, 1];
}

export function applyEditToPoint(record, p) {
  const m = editMatrix(record);
  return [m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12], m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13], m[2] * p[0] + m[6] * p[1] + m[10] * p[2] + m[14]];
}

const roundTo = (v, n) => { const f = Math.pow(10, n); return Math.round(v * f) / f + 0; };

// The hand-off contract for Revit. It is applied only through am-safe-change.
export function exportTransforms(edits) {
  return {
    kind: 'element-transforms',
    source: 'am-bim-viewer',
    units: 'ft',
    items: pendingEdits(edits).map(r => ({
      id: r.id,
      name: r.el.name || ((r.el.category || 'Generic') + ' ' + r.id),
      category: r.el.category || 'Generic',
      move: r.move.map(v => roundTo(v, 4)),
      rotateZ: roundTo(r.rotateZ, 3),
      pivot: r.pivot.map(v => roundTo(v, 4)),
    })),
  };
}

// ---- Typed gumball input: architect units ----
export const LENGTH_HINT = 'Type a length, for example 2.5, 2\'6", 2\'-6 1/2", 30", 750mm or 0.75m. To calculate, put spaces around + - * /, for example 10\' - 3" or 12\'6" / 2.';
export const ANGLE_HINT = 'Type an angle in degrees, for example 15, -90 or 22.5. To calculate, put spaces around + - * /, for example 90 - 15.';
const METRIC_PER_FT = { mm: 304.8, cm: 30.48, m: 0.3048 };

// "2.5" (decimal feet), "2'6\"", "2' 6\"", "2'-6 1/2\"", "2'6", "30\"", "6 1/2\"", "750mm", "0.75m",
// with an optional leading sign. Returns { ft } or { error } (plain words).
function parseLengthTerm(text) {
  const s = String(text === undefined || text === null ? '' : text).trim().replace(/[′’]/g, "'").replace(/[″”]/g, '"');
  let m = /^([+-]?)\s*(\d+(?:\.\d*)?|\.\d+)\s*(mm|cm|m)$/i.exec(s);
  if (m) { const v = Number(m[2]) / METRIC_PER_FT[m[3].toLowerCase()]; return { ft: m[1] === '-' ? -v : v }; }
  m = /^([+-]?)\s*(\d+(?:\.\d*)?|\.\d+)$/.exec(s);
  if (m) { const v = Number(m[2]); return { ft: m[1] === '-' ? -v : v }; }
  if (!/['"]/.test(s)) return { error: LENGTH_HINT };
  m = /^([+-]?)\s*(?:(\d+(?:\.\d+)?)\s*')?\s*-?\s*(\d+(?:\.\d+)?)?(?:\s*-?\s*(\d+)\s*\/\s*(\d+))?\s*("?)$/.exec(s);
  if (!m || (m[2] === undefined && m[3] === undefined && m[4] === undefined)) return { error: LENGTH_HINT };
  if (m[2] === undefined && m[6] !== '"') return { error: LENGTH_HINT }; // inches need the " mark
  if (m[5] !== undefined && Number(m[5]) === 0) return { error: 'The fraction cannot divide by zero. ' + LENGTH_HINT };
  const inches = Number(m[3] || 0) + (m[4] !== undefined ? Number(m[4]) / Number(m[5]) : 0);
  const v = Number(m[2] || 0) + inches / 12;
  return { ft: m[1] === '-' ? -v : v };
}

function parseAngleTerm(text) {
  const m =/^([+-]?\s*(?:\d+(?:\.\d*)?|\.\d+))\s*(?:°|deg|degrees?)?$/i.exec(String(text === undefined || text === null ? '' : text).trim());
  return m ? { deg: Number(m[1].replace(/\s+/g, '')) } : { error: ANGLE_HINT };
}

// Arithmetic on typed values. Operators need spaces around them (10' - 3", 12'6" / 2), because
// without spaces 10'-3/2" is ordinary feet-inches notation (10 ft 1 1/2 in). * and / take a plain
// number on one side; + and - add lengths (a bare number is feet, as in single entry).
const OP_SPLIT = /\s+([+\-*/])\s+/;
function evalTyped(text, parseTerm, unitKey, hint) {
  const s = String(text === undefined || text === null ? '' : text).trim();
  const parts = s.split(OP_SPLIT);
  if (parts.length === 1) return parseTerm(s);
  const terms = [], ops = [];
  for (let i = 0; i < parts.length; i++) {
    if (i % 2) { ops.push(parts[i]); continue; }
    const isScalar = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(parts[i].trim());
    const r = parseTerm(parts[i]);
    if (r.error) return { error: 'Cannot read "' + parts[i] + '". ' + hint };
    terms.push({ v: r[unitKey], scalar: isScalar });
  }
  // * and / first, left to right; a product or quotient keeps the unit of its length side.
  const tv = [terms[0]], addOps = [];
  for (let i = 0; i < ops.length; i++) {
    const op = ops[i], b = terms[i + 1];
    if (op === '*' || op === '/') {
      const a = tv[tv.length - 1];
      if (op === '/' && !b.scalar) return { error: 'Divide by a plain number only. ' + hint };
      if (op === '*' && !a.scalar && !b.scalar) return { error: 'Multiply by a plain number only. ' + hint };
      if (op === '/' && b.v === 0) return { error: 'Cannot divide by zero. ' + hint };
      tv[tv.length - 1] = { v: op === '*' ? a.v * b.v : a.v / b.v, scalar: a.scalar && b.scalar };
    } else { addOps.push(op); tv.push(b); }
  }
  let v = tv[0].v;
  for (let i = 0; i < addOps.length; i++) v = addOps[i] === '+' ? v + tv[i + 1].v : v - tv[i + 1].v;
  if (!isFinite(v)) return { error: hint };
  const out = {}; out[unitKey] = v; return out;
}
export function parseLength(text) { return evalTyped(text, parseLengthTerm, 'ft', LENGTH_HINT); }
export function parseAngle(text) { return evalTyped(text, parseAngleTerm, 'deg', ANGLE_HINT); }

// Typing during a gumball drag: the key that starts typed entry, and the text it starts with.
export function dragTypingStart(key) { return /^[0-9.+\-'"]$/.test(String(key)) ? String(key) : null; }

// 2.541666 -> 2'-6 1/2" (inches rounded to 1/16").
export function formatFeetInches(ft) {
  const sign = ft < 0 ? '-' : '';
  let sixteenths = Math.round(Math.abs(ft) * 12 * 16);
  const feet = Math.floor(sixteenths / (12 * 16));
  sixteenths -= feet * 12 * 16;
  const whole = Math.floor(sixteenths / 16);
  let num = sixteenths - whole * 16, den = 16;
  while (num && num % 2 === 0) { num /= 2; den /= 2; }
  return sign + feet + "'-" + whole + (num ? ' ' + num + '/' + den : '') + '"';
}

// Live readout for typed entry: "move x +2'-6\" (2.500 ft)", "rotate 15 deg".
export function typedReadout(handle, value) {
  if (handle === 'rz') return 'rotate ' + value + ' deg';
  return 'move ' + handle + ' ' + (value < 0 ? '' : '+') + formatFeetInches(value) + ' (' + value.toFixed(3) + ' ft)';
}

// Typed values apply exactly (no snap) and add to the pending change, like a drag.
export function applyTyped(edits, el, handle, value) {
  const d = beginGumballDrag(edits, el);
  if (handle === 'rz') d.update({ rotateZ: value });
  else { const move = [0, 0, 0]; move[AXIS_INDEX[handle]] = value; d.update({ move }); }
  return d.commit();
}

// Side-panel fields set the pending change to absolute values (move in ft, rotateZ in deg).
export function setEditValues(edits, el, values) {
  const rec = editRecord(edits, el);
  if (values.move) rec.move = values.move.slice();
  if (values.rotateZ !== undefined) rec.rotateZ = values.rotateZ;
  if (isIdentity(rec)) undoEdit(edits, el.id);
  return rec;
}

function signed(v, digits) { return (v < 0 ? '-' : '+') + Math.abs(v).toFixed(digits); }

// Live readout next to the cursor during a drag: "move x +2.50 ft", "rotate 15 deg".
export function gumballReadout(handle, result) {
  if (handle === 'rz') return 'rotate ' + (Number.isInteger(result.rotateZ) ? String(result.rotateZ) : result.rotateZ.toFixed(1)) + ' deg';
  return 'move ' + handle + ' ' + signed(result.move[AXIS_INDEX[handle]], 2) + ' ft';
}

// ---- Pet mode: a small cartoon cat that walks, runs and jumps to a clicked surface (Z up) ----
// The pet is a visual toy and a rough sense of scale. It is not part of the model: it is never
// picked, listed or exported. All the behavior is here and takes callbacks for the scene, so node
// tests run it without three.js. Lengths are feet; the figure is about 1 ft tall at scale 1.
//   walk   a four-beat lateral-sequence gait (the cat walk), turning in arcs, never spinning
//   run    for a far target: a bounding gallop at a higher speed
//   jump   up a ledge, down a drop, over a small gap or a low obstacle (when the landing is in reach)
//   idle   stand, then sit, then lick a paw, groom, yawn; after a long rest it curls up and sleeps
export const PET = {
  height: 1, speed: 2, run: 5, runDist: 6, accel: 8, turnRate: 2.5, turnGain: 8, arrive: 0.04,
  stride: 0.27, runStride: 0.6, stepUp: 0.8, stepDown: 1.5, jumpUp: 2.5, jumpDown: 8, wallProbe: 0.5,
  sitAfter: 1.5, sleepAfter: 14, hopChance: 0.35, // idle timers; the chance of a playful hop at each hop check
  stuckDist: 2, meows: 3, meowEvery: 5,           // stuck: ending more than stuckDist (x scale) from the goal; calls in all; seconds between calls
  cell: 0.6, planNodes: 40, planMax: 1500, waypoint: 1, side: 0.5, replans: 3, // routing: cell size (x scale), cells searched per step, search limit, arrival radius at a route point (x cell), room kept from walls (x scale), new searches when blocked
  minUpZ: Math.sin(60 * DEG), // a surface counts as standable when its normal is 60+ degrees above horizontal
  maxScale: 6, scaleDiv: 50,
};
export const PET_ACTS = { lick: 3.6, groom: 4.2, yawn: 2.6, meow: 1.5, purr: 4 }; // idle actions and how long each lasts (s)
export const PET_IDLE = ['lick', 'groom', 'yawn']; // the actions it picks at random when it has nothing to do (meow is not one: it is a call for help)

// What the cat thinks, shown in a thought cloud. The kind follows what it is doing. Short, and a little silly.
export const PET_THOUGHTS = {
  idle: ['nap, then a second nap', 'is that a sunbeam?', 'this needs a cat door', 'a mouse in the ceiling?', 'fish. just fish.', 'load-bearing? asking for a friend',
    'the 2nd floor is mine', 'who moved my slab?', 'zoning allows naps', 'a tiny ladder would be nice'],
  run: ['zoomies!', 'gotta go fast', '3 a.m. energy'],
  jump: ['parkour!', 'nine lives, one jump', 'stairs are for humans'],
  arrive: ['nice spot', 'mine now', 'good view from here', 'fire rating: nine lives'],
  sleep: ['zzz...', 'dreaming of tuna', 'chasing laser dots'],
  lick: ['clean paws, clean plans', 'ready for the review'],
  groom: ['gotta look good for the review', 'fur is a finish schedule'],
  yawn: ['long day of site visits', 'this meeting could be a nap'],
  purr: ['more please', 'best client ever', 'keep going'],
  stuck: ['who put a wall here?', 'I need a cat door', 'meow? (rude)'],
};
// Show a thought of this kind (p.thought = { text, t, dur }; p.thoughtId counts them, so the page can tell a new one).
export function petThink(p, kind, rand = Math.random) {
  const list = PET_THOUGHTS[kind];
  if (!list) return p;
  p.thoughtId = (p.thoughtId || 0) + 1;
  p.thought = { text: list[Math.min(list.length - 1, Math.floor(rand() * list.length))], kind, t: 0, dur: 3.6 };
  return p;
}

// A click hit (a three.js intersection) -> world point, outward normal and whether the pet can stand.
// rayDir is the pick ray direction; a face seen from behind is flipped toward the camera.
export function petSurface(hit, rayDir) {
  if (!hit || !hit.face) return null;
  const n = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
  if (rayDir && n.x * rayDir.x + n.y * rayDir.y + n.z * rayDir.z > 0) n.negate();
  return { point: [hit.point.x, hit.point.y, hit.point.z], normal: [n.x, n.y, n.z], isStandable: n.z >= PET.minUpZ };
}

// Grow the pet with the model so it stays visible in a large building (1 for a small model, up to maxScale).
export function petScale(bounds) {
  const ext = Math.max(bounds.max[0] - bounds.min[0], bounds.max[1] - bounds.min[1], bounds.max[2] - bounds.min[2], 0);
  return Math.min(PET.maxScale, Math.max(1, ext / PET.scaleDiv));
}

// ---- Poses ----
// A pose is a flat object of numbers (radians, feet before scale). Leg angles: hip > 0 swings the foot
// back, knee > 0 bends the lower leg back. pitch turns the body about the hind paws (< 0 = nose up).
const POSE_KEYS = ['flHip', 'flKnee', 'frHip', 'frKnee', 'hlHip', 'hlKnee', 'hrHip', 'hrKnee', 'bob', 'roll', 'pitch', 'drop',
  'tail', 'tailPitch', 'ear', 'earBack', 'headPitch', 'headYaw', 'headTilt', 'eyes', 'mouth', 'tongue', 'breath'];
const restPose = () => { const o = {}; for (const k of POSE_KEYS) o[k] = 0; o.eyes = 1; return o; };
const withPose = over => Object.assign(restPose(), over);
const lerpPose = (a, b, k) => { const o = {}; for (const key of POSE_KEYS) o[key] = a[key] + (b[key] - a[key]) * k; return o; };

// Gait: a four-beat "lateral sequence" walk, the walk of a cat: hind left, fore left, hind right, fore
// right, a quarter cycle apart, so one foot swings while three stand. In the stance part of the cycle
// (75%) the foot goes back along the ground; in the swing part (25%) the knee bends to lift the foot.
// Each offset is the place of a leg in the cycle at phase 0. A foot lands when phase + offset reaches a whole
// cycle, so over one cycle the feet land in the order hind left, fore left, hind right, fore right.
export const GAIT = { hl: 0, fl: Math.PI * 1.5, hr: Math.PI, fr: Math.PI / 2, stance: 0.75, hip: 0.8 };
export function legCycle(ph) {
  const u = (((ph / (2 * Math.PI)) % 1) + 1) % 1, A = GAIT.hip;
  if (u < GAIT.stance) { const k = u / GAIT.stance; return { hip: -A + 2 * A * k, knee: 0.12 * Math.sin(Math.PI * k) }; }
  const k = (u - GAIT.stance) / (1 - GAIT.stance), e = k * k * (3 - 2 * k); // smoothstep
  return { hip: A - 2 * A * e, knee: 0.95 * Math.sin(Math.PI * k) };
}
// Walk: the body rises and dips twice per cycle and shifts weight side to side; the head nods and
// turns a little, the ears flick, and the tail follows the body a little later (overlapping action).
function walkPose(ph) {
  const l = {}; for (const k of ['hl', 'fl', 'hr', 'fr']) l[k] = legCycle(ph + GAIT[k]);
  return withPose({
    flHip: l.fl.hip, flKnee: l.fl.knee, frHip: l.fr.hip, frKnee: l.fr.knee, hlHip: l.hl.hip, hlKnee: l.hl.knee, hrHip: l.hr.hip, hrKnee: l.hr.knee,
    bob: 0.012 * (1 + Math.sin(2 * ph)), roll: 0.035 * Math.sin(ph), tail: 0.28 * Math.sin(ph - 1), ear: 0.06 * Math.sin(2 * ph),
    headPitch: 0.05 * Math.sin(2 * ph + 1.2), headYaw: 0.07 * Math.sin(ph + 0.6),
  });
}
// Run: a bound. The front legs reach together, the hind legs follow, the spine flexes, the tail streams back.
function runPose(ph) {
  const h = ph - 2.4, hip = a => 0.9 * Math.sin(a), knee = a => 0.8 * Math.max(0, Math.cos(a));
  return withPose({
    flHip: hip(ph), frHip: hip(ph), flKnee: knee(ph), frKnee: knee(ph), hlHip: hip(h), hrHip: hip(h), hlKnee: knee(h), hrKnee: knee(h),
    bob: 0.04 * (1 + Math.sin(ph + 0.3)), pitch: 0.12 * Math.sin(ph + 0.5), tail: 0.1 * Math.sin(ph), tailPitch: -1, earBack: 0.7, headPitch: -0.05,
  });
}
// Jump, t from 0 to 1: crouch, push off, reach forward in the air (nose up, then down), land.
function jumpPose(t) {
  const crouch = Math.max(0, 1 - t / 0.2), air = Math.min(1, Math.max(0, (t - 0.1) / 0.3)) * (1 - Math.max(0, (t - 0.8) / 0.2)), land = Math.max(0, (t - 0.8) / 0.2);
  return withPose({
    drop: -0.1 * crouch - 0.05 * land, pitch: -0.4 + 0.8 * t,
    flHip: -0.9 * air, frHip: -0.9 * air, flKnee: 0.5 * air, frKnee: 0.5 * air, hlHip: 1.1 * air, hrHip: 1.1 * air, hlKnee: 0.4 * air, hrKnee: 0.4 * air,
    tailPitch: -0.6, earBack: 0.5, headPitch: 0.3,
  });
}
// Idle poses. Sitting turns the body nose-up about the hind paws; the head and front legs cancel the tilt.
const SIT = { pitch: -0.75, flHip: 0.75, frHip: 0.75, hlHip: -1, hrHip: -1, hlKnee: 1.7, hrKnee: 1.7, headPitch: 0.45, tailPitch: -0.5 };
const IDLE_POSES = {
  stand: withPose({}),
  sit: withPose(SIT),
  lick: withPose({ ...SIT, flHip: -1.2, flKnee: 1.7, headPitch: 0.75, headYaw: 0.3, eyes: 0.5 }),   // a front paw up to the mouth
  groom: withPose({ ...SIT, headPitch: 0.8, headYaw: 0.95, roll: 0.12, eyes: 0.4 }),                  // head turned to lick a flank
  yawn: withPose({ ...SIT, headPitch: -0.05, eyes: 0.1, earBack: 0.6 }),
  meow: withPose({ ...SIT, headPitch: 0.15, tailPitch: -0.1 }),                                        // sits up, ears forward, calls for help
  purr: withPose({ ...SIT, headPitch: 0.15, headTilt: 0.18, eyes: 0.05, earBack: 0.25, roll: 0.06, tailPitch: -0.2 }), // eyes shut, head pushed up into the hand
  sleep: withPose({ drop: -0.17, flHip: -1.2, frHip: -1.2, hlHip: -1.2, hrHip: -1.2, flKnee: 2.2, frKnee: 2.2, hlKnee: 2.2, hrKnee: 2.2,
    headPitch: 0.9, headYaw: 0.6, eyes: 0, earBack: 0.3, tail: 0.9, tailPitch: -1.3 }),                                // curled up, legs tucked, nose on the paws
};
// Small repeating motions added on top of the idle pose (they must not be smoothed, or they blur away).
function idleOsc(p) {
  const t = p.actT || 0, w = f => Math.sin(2 * Math.PI * f * t);
  if (p.act === 'lick') return { headPitch: 0.08 * w(2.4), flKnee: 0.18 * w(2.4), tongue: Math.max(0, w(2.4)) };
  if (p.act === 'groom') return { headPitch: 0.1 * w(3), headYaw: 0.05 * w(1.5), tongue: Math.max(0, w(3)) };
  if (p.act === 'yawn') { const m = Math.min(1, 1.6 * Math.sin(Math.PI * Math.min(1, t / PET_ACTS.yawn))); return { mouth: m, headPitch: -0.3 * m }; }
  if (p.act === 'sleep') return { breath: w(1 / 2.6) };
  if (p.act === 'purr') return { breath: 0.7 * w(11), tail: 0.25 * w(0.6), headTilt: 0.04 * w(1.2) }; // a purr: the body trembles a little
  if (p.act === 'meow') { const m = Math.sin(Math.PI * Math.min(1, (t % 0.75) / 0.7)); return { mouth: Math.max(0, m), headPitch: -0.25 * Math.max(0, m), tail: 0.3 * w(1.2) }; } // two calls, the head tips up with each
  return { tail: 0.18 * Math.sin(1.6 * t), ear: 0.04 * Math.sin(0.9 * t + 1) }; // stand or sit: a slow tail sway
}

// The pose now: the idle pose (smoothed in p.ib) with its small motions, blended toward the walk, run
// or jump pose by p.w (0..1). Bare test objects without p.ib / p.w work too.
export function petPose(p) {
  const base = p.ib || IDLE_POSES[p.act || 'stand'], osc = idleOsc(p), idle = Object.assign({}, base);
  for (const k of Object.keys(osc)) idle[k] += osc[k];
  const w = p.w === undefined ? (p.moving ? 1 : 0) : p.w;
  if (w <= 0) return idle;
  const cyc = p.jump ? jumpPose(p.jump.t) : p.run ? runPose(p.phase || 0) : walkPose(p.phase || 0);
  return w >= 1 ? cyc : lerpPose(idle, cyc, w);
}

// How often the page should redraw for this pet: full speed while it moves, a little slower for a lick,
// groom or yawn, and rarely while it sits or sleeps (it only needs to advance its timers).
export function petFps(p) { return p.moving || p.jump || p.planning ? 60 : PET_ACTS[p.act] !== undefined ? 30 : 8; }

// ---- State ----
export function createPet(point, scale = 1) {
  return { pos: point.slice(), heading: 0, target: null, goal: null, path: [], planning: null, route: null, routeId: 0,
    phase: 0, moving: false, scale, speed: 0, run: false, playful: false, hopIn: 4, replans: 0, jump: null, act: 'stand', actT: 0, idleT: 0, w: 0, ib: IDLE_POSES.stand };
}

// ---- Routing ----
// Can the pet walk from (x, y, z) to (nx, ny)? Returns the ground height there, or null. The same checks the
// walk uses: ground there, a step it can walk, and no wall ahead (with the wall probe as clearance).
function walkEdge(env, s, x, y, z, nx, ny) {
  const dx = nx - x, dy = ny - y, d = Math.hypot(dx, dy);
  if (d < 1e-9) return z;
  const gz = env.ground(nx, ny, z + PET.stepUp * s);
  if (gz === null || gz === undefined || gz - z > PET.stepUp * s || z - gz > PET.stepDown * s) return null;
  if (env.blocked && env.blocked(x, y, z, dx / d, dy / d, d + PET.wallProbe * s)) return null;
  return gz;
}
// Room to stand: no wall within PET.side * scale ft in the four directions. A route keeps this distance from walls,
// so a turning pet does not clip a corner.
function roomAround(env, s, x, y, z) {
  if (!env.blocked) return true;
  const r = PET.side * s;
  return !(env.blocked(x, y, z, 1, 0, r) || env.blocked(x, y, z, -1, 0, r) || env.blocked(x, y, z, 0, 1, r) || env.blocked(x, y, z, 0, -1, r));
}
// Is the straight line from a to b walkable all the way, with room around? (Checked in steps of one routing cell;
// the last point, where the pet stops, needs no room.)
function lineClear(env, s, a, b) {
  const c = PET.cell * s, d = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.ceil(d / c));
  let x = a[0], y = a[1], z = a[2];
  for (let i = 1; i <= n; i++) {
    const nx = a[0] + (b[0] - a[0]) * i / n, ny = a[1] + (b[1] - a[1]) * i / n, gz = walkEdge(env, s, x, y, z, nx, ny);
    if (gz === null || (i < n && !roomAround(env, s, nx, ny, gz))) return false;
    x = nx; y = ny; z = gz;
  }
  return true;
}

// A route search (A*) on a grid of cells (PET.cell * scale ft, 8 neighbors) around the start. A step to a neighbor
// must be walkable (see walkEdge); if it is not, a jump to a landing 1 to 3 cells ahead is allowed at 3 times the
// cost, so the pet goes around when it can and jumps when it must. step(n) expands up to n cells and returns
// { status: 'searching' } or { status: 'found' | 'partial' | 'failed', path }. 'partial' is a route to the reachable
// cell nearest the goal. The path is a list of [x, y, z] points, string-pulled (points that a straight walk can skip
// are dropped), and for 'found' it ends at the goal.
export function createPlanner(start, goal, scale, env) {
  const s = scale || 1, c = PET.cell * s, gx = goal[0], gy = goal[1];
  const h = (x, y) => Math.hypot(gx - x, gy - y);
  const nodes = new Map(), open = [], key = (ix, iy) => ix + ',' + iy, roomCache = new Map();
  const roomAt = (ix, iy, x, y, z) => { const k = key(ix, iy); let r = roomCache.get(k); if (r === undefined) { r = roomAround(env, s, x, y, z); roomCache.set(k, r); } return r; };
  const first = { ix: 0, iy: 0, x: start[0], y: start[1], z: start[2], g: 0, f: h(start[0], start[1]), parent: null, closed: false };
  nodes.set(key(0, 0), first); open.push(first);
  const R = Math.ceil(1.6 * h(start[0], start[1]) / c) + 10, DIRS = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]];
  let expanded = 0, best = first, done = null;
  const smooth = pts => {
    const out = []; let a = start.slice(), i = 0;
    while (i < pts.length) {
      let j = pts.length - 1;
      while (j > i && !lineClear(env, s, a, pts[j])) j--;
      out.push(pts[j]); a = pts[j]; i = j + 1;
    }
    return out;
  };
  const pathTo = (n, tail) => {
    const pts = []; for (let q = n; q && q.parent; q = q.parent) pts.push([q.x, q.y, q.z]);
    pts.reverse(); if (tail) pts.push(tail);
    return smooth(pts);
  };
  const expand = () => {
    let bi = 0; for (let k = 1; k < open.length; k++) if (open[k].f < open[bi].f) bi = k;
    const n = open.splice(bi, 1)[0];
    if (n.closed) return;
    n.closed = true; expanded++;
    if (h(n.x, n.y) < h(best.x, best.y)) best = n;
    if (h(n.x, n.y) <= 0.8 * c || (h(n.x, n.y) <= 1.6 * c && lineClear(env, s, [n.x, n.y, n.z], goal))) { done = { status: 'found', path: pathTo(n, goal.slice()) }; return; }
    for (const [dx, dy] of DIRS) {
      const ix = n.ix + dx, iy = n.iy + dy;
      if (Math.abs(ix) > R || Math.abs(iy) > R) continue;
      const len = Math.hypot(dx, dy) * c, ux = dx / Math.hypot(dx, dy), uy = dy / Math.hypot(dx, dy);
      let tx = n.x + dx * c, ty = n.y + dy * c, ex = ix, ey = iy, cost = len, gz = walkEdge(env, s, n.x, n.y, n.z, tx, ty);
      if (gz !== null && !roomAt(ix, iy, tx, ty, gz)) continue; // walkable, but too close to a wall
      for (let k = 1; gz === null && k <= 3; k++) { // not walkable: look for a landing a jump can reach
        if (env.blocked && env.blocked(n.x, n.y, n.z, ux, uy, len * k, PET.jumpUp * s)) break; // a wall too high to jump
        const px = n.x + dx * c * k, py = n.y + dy * c * k, z2 = env.ground(px, py, n.z + PET.jumpUp * s);
        if (z2 === null || z2 === undefined || z2 - n.z > PET.jumpUp * s || n.z - z2 > PET.jumpDown * s) continue;
        gz = z2; tx = px; ty = py; ex = n.ix + dx * k; ey = n.iy + dy * k; cost = len * k * 3;
      }
      if (gz === null) continue;
      const kk = key(ex, ey), old = nodes.get(kk), g2 = n.g + cost;
      if (old && old.g <= g2) continue;
      const m = { ix: ex, iy: ey, x: tx, y: ty, z: gz, g: g2, f: g2 + h(tx, ty), parent: n, closed: false };
      nodes.set(kk, m); open.push(m);
    }
  };
  const bestResult = () => (best !== first && h(best.x, best.y) < h(start[0], start[1]) - c ? { status: 'partial', path: pathTo(best, null) } : { status: 'failed', path: null });
  return {
    step(maxN) {
      for (let i = 0; i < maxN && !done; i++) {
        if (!open.length || expanded >= PET.planMax) { done = bestResult(); break; }
        expand();
      }
      return done || { status: 'searching' };
    },
  };
}

// Send the pet to a point. A far target means a run. Any idle action ends. With env, a straight line that is not
// walkable starts a route search (the pet turns toward the goal while it searches); without env it goes straight.
export function petGo(p, point, env) {
  const s = p.scale || 1;
  p.goal = point.slice(); p.dest = point.slice(); p.target = point.slice(); p.path = []; p.planning = null; p.route = null; p.routeId = (p.routeId || 0) + 1; p.replans = 0; p.meowsLeft = 0;
  // Walk or run is a mood, not a rule: the farther the target, the more likely a run (env.rand() gives 0..1).
  const d = Math.hypot(point[0] - p.pos[0], point[1] - p.pos[1]) / s, rand = (env && env.rand) || Math.random;
  p.run = rand() < (d < PET.runDist / 2 ? 0.1 : d < PET.runDist ? 0.35 : 0.85);
  p.act = 'stand'; p.actT = 0; p.idleT = 0;
  if (p.run && rand() < 0.6) petThink(p, 'run', rand);
  if (env && env.ground && env.blocked && !lineClear(env, s, p.pos, point)) { p.planning = createPlanner(p.pos, point, s, env); p.target = null; }
  return p;
}

const wrapAngle = a => Math.atan2(Math.sin(a), Math.cos(a));

// The user clicked the cat: it stops what it is doing and enjoys being petted (eyes shut, a purr). Each click
// restarts the purr and counts in p.petCount, so the page can show hearts and play a purr.
export function petPetted(p) {
  p.target = null; p.goal = null; p.dest = null; p.path = []; p.planning = null; p.route = null; p.routeId = (p.routeId || 0) + 1;
  p.speed = 0; p.meowsLeft = 0; p.meowIn = undefined;
  p.act = 'purr'; p.actT = 0; p.idleT = 0;
  p.petCount = (p.petCount || 0) + 1;
  petThink(p, 'purr');
  return p;
}

// The pet cannot get to where it was sent: it sits up and meows for attention (p.meowCount counts the calls, so the
// page can show a bubble and play a sound), and calls again after a pause, PET.meows times in all.
function startMeow(p, more) { p.act = 'meow'; p.actT = 0; p.idleT = 0; p.meowCount = (p.meowCount || 0) + 1; p.meowsLeft = more; }

// Look for a landing ahead (along the heading) in reach of a jump: not more than jumpUp higher or jumpDown
// lower, with no wall in the way at the jump height. Returns true when a jump has started.
function tryJump(p, ux, uy, env, s) {
  if (!env.ground) return false;
  for (const d of [0.7, 1.3, 2, 3]) {
    if (env.blocked && env.blocked(p.pos[0], p.pos[1], p.pos[2], ux, uy, d * s, PET.jumpUp * s)) continue;
    const x = p.pos[0] + ux * d * s, y = p.pos[1] + uy * d * s, gz = env.ground(x, y, p.pos[2] + PET.jumpUp * s);
    if (gz === null || gz === undefined) continue;
    const dz = gz - p.pos[2];
    if (dz > PET.jumpUp * s || -dz > PET.jumpDown * s) continue;
    p.jump = { from: p.pos.slice(), to: [x, y, gz], t: 0, dur: 0.4 + 0.08 * d, h: (0.35 + 0.25 * Math.max(0, dz / s)) * s };
    if ((env.rand || Math.random)() < 0.5) petThink(p, 'jump', env.rand);
    return true;
  }
  return false;
}

// A small playful hop forward (a short, low jump) when the ground ahead is walkable and clear.
function hop(p, ux, uy, env, s) {
  const d = 0.9 * s, x = p.pos[0] + ux * d, y = p.pos[1] + uy * d;
  const gz = env.ground ? env.ground(x, y, p.pos[2] + PET.stepUp * s) : p.pos[2];
  if (gz === null || gz === undefined || Math.abs(gz - p.pos[2]) > PET.stepUp * s) return false;
  if (env.blocked && env.blocked(p.pos[0], p.pos[1], p.pos[2], ux, uy, d + PET.wallProbe * s)) return false;
  p.jump = { from: p.pos.slice(), to: [x, y, gz], t: 0, dur: 0.38, h: 0.3 * s };
  return true;
}

// One time step. env.ground(x, y, zFrom) returns the ground height there or null; env.blocked(x, y, z,
// dirX, dirY, length, height) is true when a wall is in the way (height defaults to half the pet);
// env.rand() gives 0..1 for the idle choices (default Math.random).
//  - While a route search runs (p.planning) the pet turns toward the goal; each step expands PET.planNodes cells.
//  - With a target (the goal, or the next point of the route), the pet walks along its heading and turns toward the
//    target as it goes, so a turn is an arc, not a spin: the heading eases toward the target direction (at most
//    turnRate rad/s), and the further it is from facing the target, the slower it walks. Passing a route point is
//    smooth (a wide arrival radius, no stop); it slows down only at the goal.
//  - At a wall, an edge or a step it cannot walk, it jumps if a landing is in reach; else it stops.
//  - With no target it idles: stand, sit, then an action, and in the end it sleeps.
// p.moving stays true while it turns, walks, runs or jumps.
export function petStep(p, dt, env = {}) {
  const s = p.scale || 1, rand = env.rand || Math.random;
  p.moving = false;
  if (p.planning && !p.jump) {
    const g = p.goal, dg = wrapAngle(Math.atan2(g[1] - p.pos[1], g[0] - p.pos[0]) - p.heading), maxT = PET.turnRate * dt;
    const turn = Math.max(-maxT, Math.min(maxT, dg * Math.min(1, PET.turnGain * dt)));
    p.heading = wrapAngle(p.heading + turn); p.phase += Math.abs(turn) * 1.2; p.moving = Math.abs(turn) > 1e-4;
    const r = p.planning.step(PET.planNodes);
    if (r.status !== 'searching') {
      p.planning = null; p.routeId++;
      if (r.path && r.path.length) { p.path = r.path.map(q => q.slice()); p.target = p.path.shift(); p.route = [p.pos.slice(), ...r.path]; }
      else p.target = p.goal.slice(); // no route found: try the straight line (it will jump or stop)
    }
  }
  if (p.jump) {
    const j = p.jump; j.t = Math.min(1, j.t + dt / j.dur);
    const u = j.t;
    p.pos = [j.from[0] + (j.to[0] - j.from[0]) * u, j.from[1] + (j.to[1] - j.from[1]) * u, j.from[2] + (j.to[2] - j.from[2]) * u + 4 * j.h * u * (1 - u)];
    p.moving = true;
    if (u >= 1) { p.pos = j.to.slice(); p.jump = null; }
  } else if (p.target) {
    const dx = p.target[0] - p.pos[0], dy = p.target[1] - p.pos[1], dist = Math.hypot(dx, dy);
    const last = !p.path || p.path.length === 0, reach = last ? PET.arrive * s : PET.waypoint * PET.cell * s;
    const finish = () => { // arrived, or gave up: a pet that ends far from where it was sent is stuck, and calls for help
      const stuck = p.dest && Math.hypot(p.pos[0] - p.dest[0], p.pos[1] - p.dest[1]) > PET.stuckDist * s;
      p.target = null; p.goal = null; p.dest = null; p.path = []; p.speed = 0; p.route = null; p.routeId++;
      if (stuck) startMeow(p, PET.meows - 1);
      else if (rand() < 0.4) petThink(p, 'arrive', rand);
    };
    if (dist < reach) {
      if (last) { p.pos = [p.target[0], p.target[1], p.pos[2]]; finish(); }
      else p.target = p.path.shift();
    } else {
      const diff = wrapAngle(Math.atan2(dy, dx) - p.heading), maxTurn = PET.turnRate * dt;
      const turn = Math.max(-maxTurn, Math.min(maxTurn, diff * Math.min(1, PET.turnGain * dt))); // eases out: no overshoot
      p.heading = wrapAngle(p.heading + turn);
      p.phase += Math.abs(turn) * 1.2; // the feet step while it turns
      p.moving = true;
      const want = p.run ? PET.run : PET.speed;
      p.speed += Math.max(-PET.accel * dt, Math.min(PET.accel * dt, want - p.speed));
      const facing = 0.25 + 0.75 * Math.max(0, Math.cos(diff)); // 1 when facing the target, 0.25 when facing away
      const near = last ? Math.min(1, 0.4 + dist / (2.5 * s)) : 1; // slow down on arrival at the goal only
      const step = Math.min(p.speed * s * facing * near * dt, dist);
      const ux = Math.cos(p.heading), uy = Math.sin(p.heading);
      const stop = () => { finish(); p.moving = false; };
      const nx = p.pos[0] + ux * step, ny = p.pos[1] + uy * step;
      const wall = env.blocked && env.blocked(p.pos[0], p.pos[1], p.pos[2], ux, uy, step + PET.wallProbe * s);
      const z = wall ? null : (env.ground ? env.ground(nx, ny, p.pos[2] + PET.stepUp * s) : p.pos[2]);
      if (wall || z === null || z === undefined || z - p.pos[2] > PET.stepUp * s || p.pos[2] - z > PET.stepDown * s) {
        if (Math.abs(diff) > 0.5) { /* still turning toward the target: wait here, do not stop */ }
        else if (tryJump(p, ux, uy, env, s)) { /* jumping */ }
        else if (p.goal && env.ground && env.blocked && (p.replans || 0) < PET.replans) { // blocked: search for a new route from here
          p.replans = (p.replans || 0) + 1; p.planning = createPlanner(p.pos, p.goal, s, env); p.path = []; p.target = null; p.moving = false;
        } else stop();
      } else {
        p.pos = [nx, ny, z];
        p.phase += step / ((p.run ? PET.runStride : PET.stride) * s) * Math.PI;
        if (p.playful) { // now and then, a playful hop forward on flat ground
          p.hopIn = (p.hopIn === undefined ? 4 : p.hopIn) - dt;
          if (p.hopIn <= 0) {
            p.hopIn = 3 + rand() * 6;
            if (rand() < PET.hopChance && dist > 3 * s && Math.abs(diff) < 0.2) hop(p, ux, uy, env, s);
          }
        }
      }
    }
  }
  if (!p.moving && !p.jump && !p.planning) { // idle
    p.speed = 0; p.idleT += dt; p.actT += dt;
    p.thinkIn = (p.thinkIn === undefined ? 5 : p.thinkIn) - dt; // every 7 to 15 s, a thought that fits what it is doing
    if (p.thinkIn <= 0) {
      p.thinkIn = 7 + rand() * 8;
      if (!p.thought && p.act !== 'meow') petThink(p, p.meowsLeft > 0 ? 'stuck' : ({ sit: 'idle', stand: 'idle' }[p.act] || p.act), rand);
    }
    const waiting = p.meowsLeft > 0; // stuck: it waits and calls again instead of picking an idle action
    if (p.act === 'stand' && p.idleT > PET.sitAfter) { p.act = 'sit'; p.actT = 0; }
    else if (p.act === 'sit' && waiting) { p.meowIn = (p.meowIn === undefined ? PET.meowEvery : p.meowIn) - dt; if (p.meowIn <= 0) { p.meowIn = undefined; startMeow(p, p.meowsLeft - 1); } }
    else if (p.act === 'sit' && p.actT > 1) {
      if (p.idleT > PET.sleepAfter) p.act = 'sleep';
      else p.act = PET_IDLE[Math.min(PET_IDLE.length - 1, Math.floor(rand() * PET_IDLE.length))];
      p.actT = 0;
    } else if (PET_ACTS[p.act] !== undefined && p.actT > PET_ACTS[p.act]) { p.act = 'sit'; p.actT = 0; }
  }
  if (p.thought) { p.thought.t += dt; if (p.thought.t > p.thought.dur) p.thought = null; }
  // Smooth the idle pose and the blend weight (the walk, run and jump poses repeat fast, so they are never smoothed).
  const busy = p.moving || !!p.jump;
  p.w = (p.w || 0) + ((busy ? 1 : 0) - (p.w || 0)) * (1 - Math.exp(-(busy ? 12 : 8) * dt));
  if (p.jump) p.w = 1;
  const goal = IDLE_POSES[busy ? 'stand' : p.act];
  p.ib = lerpPose(p.ib || goal, goal, 1 - Math.exp(-6 * dt));
  return p;
}

// ---- The figure ----
// An original cartoon cat (an orange tabby with a cream muzzle, chest and paws, round cheeks, big green
// eyes, pointed ears, whiskers, back stripes and a long curled tail). It is not based on any existing
// character. Local axes: +X forward, +Y left, +Z up, feet at z = 0; about 1 ft tall at scale 1. Built
// only from spheres, cones, boxes and one tube (no image or model file), so the page stays one file.
// Returns { group, parts }; petApply() moves it. legL and legR are the front legs, hindL and hindR the
// hind legs; each is a hip pivot with a knee group inside (userData.knee). The head is its own group
// (parts.head) so it can nod and turn; parts.eyes close; parts.mouth and parts.tongue show for a yawn or lick.
export function createPetModel(THREE) {
  const mat = (c, glow = 0.3) => new THREE.MeshLambertMaterial({ color: c, emissive: c, emissiveIntensity: glow }); // a little glow keeps the colors bright in the dark theme
  const ORANGE = mat(0xf3a152), STRIPE = mat(0xd9772c), CREAM = mat(0xfff1de), PINK = mat(0xf6a5ae), EYE = mat(0x7fd467), DARK = mat(0x2a2320, 0), WHITE = mat(0xffffff, 0.6);
  const group = new THREE.Group();
  group.rotation.order = 'ZYX'; // heading (Z) first, then pitch (Y), then a small roll about the forward axis (X)
  const add = (parent, geo, m, x, y, z, sx = 1, sy = 1, sz = 1) => {
    const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); o.scale.set(sx, sy, sz); parent.add(o); return o;
  };
  const ball = new THREE.SphereGeometry(1, 24, 16);
  const cone = (r, h) => { const g = new THREE.ConeGeometry(r, h, 3); g.rotateX(Math.PI / 2); return g; }; // 3-sided: a pointed triangle ear, tip up (+Z)
  const post = (r, h) => { const g = new THREE.CylinderGeometry(r, r, h, 12); g.rotateX(Math.PI / 2); return g; };
  const smile = () => { const g = new THREE.TorusGeometry(0.022, 0.004, 6, 10, Math.PI); g.rotateZ(Math.PI); g.rotateY(Math.PI / 2); return g; };
  add(group, ball, ORANGE, 0, 0, 0.36, 0.33, 0.2, 0.19);                      // chubby body
  add(group, ball, CREAM, 0.02, 0, 0.27, 0.27, 0.16, 0.1);                    // cream belly
  add(group, ball, CREAM, 0.26, 0, 0.31, 0.13, 0.12, 0.13);                   // cream chest
  for (const x of [-0.1, 0.02, 0.14]) add(group, ball, STRIPE, x, 0, 0.545, 0.022, 0.1, 0.014); // stripes on the back
  // Head: its own group, pivoting at the neck. addH takes body coordinates.
  const NECK = [0.3, 0, 0.5];
  const head = new THREE.Group(); head.position.set(NECK[0], NECK[1], NECK[2]); group.add(head);
  const addH = (geo, m, x, y, z, sx = 1, sy = 1, sz = 1) => add(head, geo, m, x - NECK[0], y - NECK[1], z - NECK[2], sx, sy, sz);
  addH(ball, ORANGE, 0.42, 0, 0.58, 0.24, 0.25, 0.21);                        // big round head
  const eyes = [];
  for (const s of [1, -1]) {
    addH(ball, ORANGE, 0.42, s * 0.2, 0.5, 0.09, 0.07, 0.08);                 // round cheek fluff
    addH(ball, PINK, 0.605, s * 0.175, 0.515, 0.012, 0.045, 0.03);            // blush
    const eye = new THREE.Group(); eye.position.set(0.61 - NECK[0], s * 0.105, 0.6 - NECK[2]); head.add(eye); eyes.push(eye); // squashed in z to close
    add(eye, ball, EYE, 0, 0, 0, 0.036, 0.058, 0.066);                        // big green eye
    add(eye, ball, DARK, 0.026, 0, 0, 0.012, 0.03, 0.046);                    // pupil
    add(eye, ball, WHITE, 0.038, s * 0.01, 0.028, 0.008, 0.014, 0.016);       // big highlight
    add(eye, ball, WHITE, 0.035, -s * 0.01, -0.026, 0.006, 0.008, 0.008);     // small highlight
    addH(smile(), DARK, 0.69, s * 0.022, 0.5);                                // one half of a "w" mouth
    for (const a of [0.25, 0, -0.25]) {                                       // three whiskers
      const w = addH(new THREE.BoxGeometry(0.003, 0.2, 0.003), DARK, 0.66, s * 0.13, 0.515 + a * 0.1);
      w.rotation.z = s * 0.4; w.rotation.x = a * 0.5;
    }
  }
  addH(ball, CREAM, 0.632, 0, 0.525, 0.07, 0.09, 0.055);                      // cream muzzle
  addH(ball, PINK, 0.693, 0, 0.545, 0.014, 0.024, 0.016);                     // pink nose
  addH(ball, DARK, 0.688, 0, 0.51, 0.005, 0.004, 0.012);                      // line from nose to mouth
  for (const x of [-0.025, 0, 0.025]) addH(ball, STRIPE, 0.5 + x * 2, x * 4, 0.785, 0.02, 0.012, 0.01); // forehead marks
  const mouth = addH(ball, DARK, 0.69, 0, 0.495, 0.014, 0.012, 0.004); mouth.visible = false;   // open mouth (yawn)
  const tongue = addH(ball, PINK, 0.694, 0, 0.482, 0.01, 0.02, 0.02); tongue.visible = false;   // tongue (yawn, lick, groom)
  const mkEar = side => {
    const pivot = new THREE.Group(); pivot.position.set(0.4 - NECK[0], side * 0.16, 0.74 - NECK[2]); pivot.rotation.x = -side * 0.3; pivot.userData.tilt = 0.3;
    add(pivot, cone(0.11, 0.21), ORANGE, 0, 0, 0.105, 1, 0.5, 1);             // pointed ear
    add(pivot, cone(0.065, 0.14), PINK, 0.014, 0, 0.085, 1, 0.3, 1);          // pink inside
    head.add(pivot); return pivot;
  };
  const earL = mkEar(1), earR = mkEar(-1);
  // Legs: hip pivot -> upper leg -> knee group -> lower leg and paw (feet at z = 0 when standing).
  const mkLeg = (x, side) => {
    const hip = new THREE.Group(); hip.position.set(x, side * 0.1, 0.28);
    add(hip, post(0.05, 0.12), ORANGE, 0, 0, -0.06);                          // upper leg
    const knee = new THREE.Group(); knee.position.set(0, 0, -0.12); hip.add(knee); hip.userData.knee = knee;
    add(knee, post(0.042, 0.12), ORANGE, 0, 0, -0.06);                        // lower leg
    add(knee, ball, CREAM, 0.02, 0, -0.125, 0.075, 0.055, 0.04);              // round cream paw
    group.add(hip); return hip;
  };
  const legL = mkLeg(0.22, 1), legR = mkLeg(0.22, -1), hindL = mkLeg(-0.22, 1), hindR = mkLeg(-0.22, -1);
  // Tail: a long, thick curve that rises from the rump and curls forward at the tip.
  const pts = [[0, 0, 0], [-0.12, 0, 0.05], [-0.22, 0, 0.18], [-0.25, 0, 0.34], [-0.2, 0, 0.48], [-0.12, 0, 0.55]];
  const tail = new THREE.Group(); tail.position.set(-0.31, 0, 0.4);
  add(tail, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map(([x, y, z]) => new THREE.Vector3(x, y, z))), 20, 0.042, 10, false), ORANGE, 0, 0, 0);
  add(tail, ball, STRIPE, -0.12, 0, 0.555, 0.05, 0.05, 0.05);                 // darker tail tip
  add(tail, ball, STRIPE, -0.245, 0, 0.3, 0.046, 0.046, 0.014);               // tail rings
  add(tail, ball, STRIPE, -0.225, 0, 0.42, 0.046, 0.046, 0.014);
  group.add(tail);
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(0.34, 24), new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.22, depthWrite: false }));
  shadow.position.z = 0.02; shadow.scale.set(1.5, 0.75, 1); group.add(shadow);
  return { group, parts: { legL, legR, hindL, hindR, earL, earR, tail, shadow, head, eyes, mouth, tongue } };
}

// Put the figure at the pet's position, heading and pose. Pitch turns the body about the hind paws, so
// they stay on the ground. The shadow stays flat on the ground.
export function petApply(model, p) {
  const s = p.scale || 1, o = petPose(p), g = model.group, th = o.pitch, px = -0.22;
  const offX = px * (1 - Math.cos(th)), offZ = px * Math.sin(th), ch = Math.cos(p.heading), sh = Math.sin(p.heading);
  g.position.set(p.pos[0] + offX * ch * s, p.pos[1] + offX * sh * s, p.pos[2] + (offZ + o.drop + o.bob) * s);
  g.rotation.set(o.roll, th, p.heading);
  g.scale.set(s, s, s * (1 + 0.02 * o.breath));
  const { legL, legR, hindL, hindR, earL, earR, tail, shadow, head, eyes, mouth, tongue } = model.parts;
  const joint = (leg, hip, knee) => { leg.rotation.y = hip; leg.userData.knee.rotation.y = knee; };
  joint(legL, o.flHip, o.flKnee); joint(legR, o.frHip, o.frKnee); joint(hindL, o.hlHip, o.hlKnee); joint(hindR, o.hrHip, o.hrKnee);
  head.rotation.set(o.headTilt, o.headPitch, o.headYaw);
  earL.rotation.set(-(earL.userData.tilt || 0.4) - o.ear, -o.earBack * 0.9, 0); earR.rotation.set((earR.userData.tilt || 0.4) + o.ear, -o.earBack * 0.9, 0);
  tail.rotation.set(0, o.tailPitch, o.tail);
  for (const e of eyes) e.scale.z = Math.max(0.06, o.eyes);
  mouth.visible = o.mouth > 0.03; mouth.scale.set(0.014, 0.012 + 0.045 * o.mouth, 0.004 + 0.055 * o.mouth);
  tongue.visible = o.tongue > 0.05 || o.mouth > 0.5; tongue.scale.set(0.01, 0.02, 0.012 + 0.03 * Math.max(o.tongue, o.mouth * 0.6));
  shadow.position.z = 0.02 - o.drop - o.bob; shadow.rotation.set(-o.roll, -th, 0);
  return model;
}

// ---- Source application metadata (Revit vs Rhino) ----
// Legacy files with no source.app read as Revit so existing exports keep their Revit hand-off.
export function sourceApp(data) {
  const app = data && data.source && typeof data.source.app === 'string' ? data.source.app.trim().toLowerCase() : '';
  return app || 'revit';
}

export function isRevitSource(data) {
  return sourceApp(data) === 'revit';
}

// ---- Simulation foundation (issue #324, steps 1 and 2) ----
// Schema: an element can carry an optional "layer" string (a Rhino layer full
// path, or a Revit room, area or department path). The top level can carry an
// optional "paths" list and an optional "simulation" config object. Old files
// with none of these fields load as before, and the page renders on demand.
// A path is one polyline (2 or more points) or one point (1 point), in feet:
//   { "id": "p1", "kind": "car-path", "name": "Entry", "layer": "Site::Roads",
//     "closed": false, "points": [[0, 0, 0], [40, 0, 0]] }
// "kind" and "points" are required. A point is [x, y] or [x, y, z]; a missing
// z reads as 0. Other keys pass through unchanged for later steps (#318, #321).
// Invalid paths are dropped and counted, never thrown: bad simulation data
// must not stop the model from loading. The count is loud in the result, in
// the page console, and in __bim.sim.get(). See references/simulation.md.
export const SIM = {
  step: 1 / 30,        // default fixed step, in simulation seconds
  minStep: 1 / 240, maxStep: 1,
  maxStepsPerFrame: 8, // spiral guard: more owed steps are dropped and counted
  maxWallDt: 0.25,     // one wall frame counts at most this many seconds
  maxPaths: 10000, maxPathPoints: 100000, waitSampleCap: 10000,
  defaultSeed: 1, maxSpeed: 100,
};

const simIsObject = v => !!v && typeof v === 'object' && !Array.isArray(v);
const simText = v => (typeof v === 'string' && v.trim() ? v.trim() : null);

// The optional layer of one element, or null. Old files have no layer.
export function elementLayer(el) {
  return el && simIsObject(el) ? simText(el.layer) : null;
}

// Elements grouped by layer. Elements with no layer group under "".
export function groupElementsByLayer(elements) {
  const out = {};
  for (const el of elements || []) {
    const key = elementLayer(el) || '';
    (out[key] = out[key] || []).push(el);
  }
  return out;
}

// One raw path in, { path } out when it is valid, else { error } with a reason.
export function normalizePath(raw) {
  if (!simIsObject(raw)) return { error: 'a path must be an object.' };
  const kind = simText(raw.kind);
  if (!kind) return { error: 'a path needs a non-empty string "kind".' };
  if (!Array.isArray(raw.points) || raw.points.length === 0) {
    return { error: 'path "' + kind + '" needs a non-empty "points" array.' };
  }
  if (raw.points.length > SIM.maxPathPoints) {
    return { error: 'path "' + kind + '" has more than ' + SIM.maxPathPoints + ' points.' };
  }
  const points = [];
  for (const p of raw.points) {
    if (!Array.isArray(p) || (p.length !== 2 && p.length !== 3) || !p.every(Number.isFinite)) {
      return { error: 'path "' + kind + '" has a point that is not [x, y] or [x, y, z] in feet.' };
    }
    points.push([p[0], p[1], p.length === 3 ? p[2] : 0]);
  }
  if (raw.closed !== undefined && typeof raw.closed !== 'boolean') {
    return { error: 'path "' + kind + '" has a "closed" value that is not true or false.' };
  }
  if (raw.closed && points.length < 3) {
    return { error: 'path "' + kind + '" is closed but has fewer than 3 points.' };
  }
  if (raw.id !== undefined && typeof raw.id !== 'string' && typeof raw.id !== 'number') {
    return { error: 'path "' + kind + '" has an "id" that is not a string or a number.' };
  }
  for (const field of ['name', 'layer']) {
    if (raw[field] !== undefined && typeof raw[field] !== 'string') {
      return { error: 'path "' + kind + '" has a "' + field + '" that is not a string.' };
    }
  }
  const path = {};
  for (const k of Object.keys(raw)) {
    if (k === '__proto__' || k === 'constructor' || k === 'prototype') continue;
    path[k] = raw[k]; // unknown keys pass through for later steps
  }
  path.kind = kind;
  path.points = points;
  if (simText(raw.name)) path.name = simText(raw.name); else delete path.name;
  if (simText(raw.layer)) path.layer = simText(raw.layer); else delete path.layer;
  if (raw.closed === undefined) delete path.closed;
  return { path };
}

// All paths of a model file (or a raw paths array). Invalid entries are
// dropped and counted in "dropped", with one reason each in "errors".
export function normalizePaths(input) {
  const raw = Array.isArray(input) ? input : (simIsObject(input) ? input.paths : undefined);
  if (raw === undefined || raw === null) return { paths: [], dropped: 0, errors: [] };
  if (!Array.isArray(raw)) {
    return { paths: [], dropped: 1, errors: [{ index: -1, reason: '"paths" must be an array.' }] };
  }
  const paths = [], errors = [];
  let dropped = 0;
  raw.forEach((entry, index) => {
    if (index >= SIM.maxPaths) { dropped++; return; }
    const r = normalizePath(entry);
    if (r.path) paths.push(r.path);
    else { dropped++; errors.push({ index, reason: r.error }); }
  });
  if (raw.length > SIM.maxPaths) {
    errors.push({ index: SIM.maxPaths, reason: 'more than ' + SIM.maxPaths + ' paths; the rest are dropped.' });
  }
  return { paths, dropped, errors };
}

// Normalized paths grouped by kind, for example pathsByKind(paths)['car-path'].
export function pathsByKind(paths) {
  const out = {};
  for (const p of paths || []) (out[p.kind] = out[p.kind] || []).push(p);
  return out;
}

// The simulation config of a model file, with page overrides on top. Every
// field is optional in the file: { "enabled": true, "seed": 7, "step": 0.05,
// "speed": 2, "startTime": 0 }. Bad values fall back to the defaults here;
// the step and the speed are clamped to the SIM bounds.
export function simulationConfig(data, overrides) {
  const fromFile = simIsObject(data) && simIsObject(data.simulation) ? data.simulation : {};
  const cfg = Object.assign({}, fromFile, simIsObject(overrides) ? overrides : {});
  const step = Number.isFinite(cfg.step) && cfg.step > 0
    ? Math.min(SIM.maxStep, Math.max(SIM.minStep, cfg.step)) : SIM.step;
  const speed = Number.isFinite(cfg.speed) && cfg.speed >= 0
    ? Math.min(SIM.maxSpeed, cfg.speed) : 1;
  return {
    enabled: typeof cfg.enabled === 'boolean' ? cfg.enabled : undefined,
    seed: (typeof cfg.seed === 'number' && Number.isFinite(cfg.seed)) || simText(cfg.seed)
      ? cfg.seed : SIM.defaultSeed,
    step, speed,
    startTime: Number.isFinite(cfg.startTime) ? cfg.startTime : 0,
  };
}

// A simulation is present when the config enables it, or when the file holds
// at least one valid path. "enabled": false always wins. Only then does the
// page run a continuous loop; the on-demand page stays the default.
export function hasSimulation(data, overrides) {
  const cfg = simulationConfig(data, overrides);
  if (cfg.enabled !== undefined) return cfg.enabled;
  const foot = simIsObject(data) && simIsObject(data.simulation)
    ? data.simulation.footTraffic : null;
  if (simIsObject(foot) && foot.enabled !== false) return true;
  return normalizePaths(data).paths.length > 0;
}

// A seeded random source (mulberry32). The same seed gives the same sequence
// on every machine, so a run can be repeated and checked headless. The seed
// is a number or a string. Call the result for a number in [0, 1).
export function createSeededRng(seed) {
  const hash = s => {
    if (typeof s === 'number' && Number.isFinite(s)) return Math.floor(s) >>> 0;
    let h = 2166136261;
    for (const ch of String(s)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); }
    return h >>> 0;
  };
  let state = hash(seed === undefined ? SIM.defaultSeed : seed);
  const rng = () => {
    state = (state + 0x6D2B79F5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  rng.range = (a, b) => a + rng() * (b - a);
  rng.int = (a, b) => a + Math.floor(rng() * (b - a + 1)); // both ends included
  rng.pick = list => (list && list.length ? list[Math.floor(rng() * list.length)] : undefined);
  rng.reset = nextSeed => { state = hash(nextSeed === undefined ? seed : nextSeed); };
  rng.state = () => state;
  return rng;
}

// A fixed-step clock. Simulation time moves only in whole steps, so it does
// not depend on the wall clock or the frame rate. "alpha" is the leftover
// share of one step, for interpolation between steps.
export function createSimClock(opts) {
  const cfg = simulationConfig(null, opts);
  return {
    time: cfg.startTime, startTime: cfg.startTime, step: cfg.step, steps: 0,
    accumulator: 0, droppedSteps: 0, droppedTime: 0,
    get alpha() { return this.accumulator / this.step; },
  };
}

function simStepOnce(clock, stepFn) {
  if (stepFn) stepFn(clock.time, clock.step, clock.steps);
  clock.time += clock.step;
  clock.steps++;
}

// Advance by wall seconds (already scaled by the speed). Whole steps run
// now; the rest stays in the accumulator. When more than maxStepsPerFrame
// steps are owed, the extra whole steps are dropped and counted, so a slow
// frame cannot make the next frame slower. Returns the steps that ran.
export function advanceSimClock(clock, wallDt, stepFn) {
  if (!Number.isFinite(wallDt) || wallDt <= 0) return 0;
  clock.accumulator += Math.min(wallDt, SIM.maxWallDt * SIM.maxSpeed);
  let ran = 0;
  while (clock.accumulator >= clock.step && ran < SIM.maxStepsPerFrame) {
    simStepOnce(clock, stepFn);
    clock.accumulator -= clock.step;
    ran++;
  }
  if (clock.accumulator >= clock.step) {
    const drop = Math.floor(clock.accumulator / clock.step);
    clock.droppedSteps += drop;
    clock.droppedTime += drop * clock.step;
    clock.accumulator -= drop * clock.step;
  }
  return ran;
}

// The shared results shape for the efficiency card (#321) and the traffic
// checks (#318). "counts" holds events by kind, "totals" holds sums by name
// (for example distanceFt), "byGroup" repeats both per role or per kind, and
// "checks" holds pass or fail lines with the value and the limit. Waits are
// in seconds; the snapshot reports count, mean, p90 and max.
export function createSimStats(opts) {
  const cfg = simulationConfig(null, opts);
  return {
    schema: 'am-sim-stats/1', seed: cfg.seed, step: cfg.step,
    counts: {}, totals: {}, byGroup: {}, checks: [],
    _waits: [], _waitCount: 0, _waitSum: 0, _waitMax: null,
  };
}

function simBucket(stats, group) {
  if (!stats.byGroup[group]) stats.byGroup[group] = { counts: {}, totals: {} };
  return stats.byGroup[group];
}

// Record one event: { kind, group, wait, totals: { name: value } }.
// A bad wait or total is a programming error and throws; it is never silent.
export function recordSimEvent(stats, event) {
  const ev = simIsObject(event) ? event : {};
  const kind = simText(ev.kind) || 'event';
  stats.counts[kind] = (stats.counts[kind] || 0) + 1;
  const bucket = simText(ev.group) ? simBucket(stats, simText(ev.group)) : null;
  if (bucket) bucket.counts[kind] = (bucket.counts[kind] || 0) + 1;
  if (ev.wait !== undefined) {
    if (!Number.isFinite(ev.wait) || ev.wait < 0) throw new TypeError('wait must be a number of seconds, 0 or more.');
    stats._waitCount++;
    stats._waitSum += ev.wait;
    stats._waitMax = stats._waitMax === null ? ev.wait : Math.max(stats._waitMax, ev.wait);
    if (stats._waits.length < SIM.waitSampleCap) stats._waits.push(ev.wait);
  }
  if (ev.totals !== undefined) {
    if (!simIsObject(ev.totals)) throw new TypeError('totals must be an object of name to number.');
    for (const [name, value] of Object.entries(ev.totals)) {
      if (!Number.isFinite(value)) throw new TypeError('total "' + name + '" must be a finite number.');
      stats.totals[name] = (stats.totals[name] || 0) + value;
      if (bucket) bucket.totals[name] = (bucket.totals[name] || 0) + value;
    }
  }
  return stats;
}

// Add or replace one check line: { id, label, pass, value, limit, unit }.
export function addSimCheck(stats, check) {
  if (!simIsObject(check) || !simText(check.id) || typeof check.pass !== 'boolean') {
    throw new TypeError('a check needs a string "id" and a boolean "pass".');
  }
  const entry = { id: simText(check.id), pass: check.pass };
  if (simText(check.label)) entry.label = simText(check.label);
  if (Number.isFinite(check.value)) entry.value = check.value;
  if (Number.isFinite(check.limit)) entry.limit = check.limit;
  if (simText(check.unit)) entry.unit = simText(check.unit);
  const at = stats.checks.findIndex(c => c.id === entry.id);
  if (at >= 0) stats.checks[at] = entry; else stats.checks.push(entry);
  return entry;
}

// Plain-data results. Pass the clock for time and steps. The internal wait
// samples stay out; p90 comes from the kept samples (see waitSampleCap).
export function simStatsSnapshot(stats, clock) {
  const sorted = stats._waits.slice().sort((a, b) => a - b);
  const p90 = sorted.length ? sorted[Math.ceil(0.9 * sorted.length) - 1] : null;
  return {
    schema: stats.schema, seed: stats.seed, step: stats.step,
    time: clock ? clock.time : null, steps: clock ? clock.steps : null,
    counts: Object.assign({}, stats.counts),
    totals: Object.assign({}, stats.totals),
    waits: {
      count: stats._waitCount,
      mean: stats._waitCount ? stats._waitSum / stats._waitCount : null,
      p90, max: stats._waitMax,
    },
    byGroup: JSON.parse(JSON.stringify(stats.byGroup)),
    checks: stats.checks.map(c => Object.assign({}, c)),
  };
}

// One simulation: config, valid paths, clock, seeded random source and
// stats, with a step callback for the agents of later steps. The callback
// gets { time, dt, stepIndex, rng, stats, paths } once per fixed step, with
// time at the start of the step. Nothing here reads the wall clock.
export function createSimulation(opts) {
  const o = simIsObject(opts) ? opts : {};
  const cfg = simulationConfig(o.data, o.config);
  const normalized = normalizePaths(o.data);
  const enabled = hasSimulation(o.data, o.config);
  const sim = {
    enabled, config: cfg, paths: normalized.paths,
    droppedPaths: normalized.dropped, pathErrors: normalized.errors,
    clock: createSimClock(cfg), rng: createSeededRng(cfg.seed),
    stats: createSimStats(cfg),
  };
  const runStep = (time, dt, stepIndex) => {
    if (o.onStep) o.onStep({ time, dt, stepIndex, rng: sim.rng, stats: sim.stats, paths: sim.paths });
  };
  const stepOnce = () => simStepOnce(sim.clock, runStep);
  sim.reset = () => {
    sim.clock = createSimClock(cfg);
    sim.rng.reset(cfg.seed);
    sim.stats = createSimStats(cfg);
    if (o.onReset) o.onReset(sim);
    return sim.get();
  };
  // Advance by wall seconds at the config speed. Returns the steps that ran.
  sim.advance = wallDt => {
    if (!enabled || !Number.isFinite(wallDt) || wallDt <= 0) return 0;
    return advanceSimClock(sim.clock, Math.min(wallDt, SIM.maxWallDt) * cfg.speed, runStep);
  };
  // Deterministic seek for tests and captures: step in whole fixed steps to
  // time t. A t behind the clock resets and replays from the start, so the
  // same t always gives the same state for the same seed. A t between steps
  // stops at the last whole step at or before t.
  sim.frame = t => {
    if (!enabled) return sim.get();
    if (!Number.isFinite(t) || t < cfg.startTime) {
      throw new RangeError('frame(t) needs a finite t at or after the start time ' + cfg.startTime + '.');
    }
    if (t < sim.clock.time - 1e-9) sim.reset();
    sim.clock.accumulator = 0;
    while (sim.clock.time + sim.clock.step <= t + 1e-9) stepOnce();
    return sim.get();
  };
  sim.get = () => ({
    enabled, time: sim.clock.time, steps: sim.clock.steps, step: cfg.step,
    seed: cfg.seed, speed: cfg.speed, alpha: sim.clock.alpha,
    pathCount: sim.paths.length, droppedPaths: sim.droppedPaths,
    droppedSteps: sim.clock.droppedSteps, droppedTime: sim.clock.droppedTime,
    stats: simStatsSnapshot(sim.stats, sim.clock),
  });
  return sim;
}

// ---- Walk-through from plan surfaces (issue #322) ----
// A plan model holds flat surfaces only: rooms, corridors, cores, elevator
// shafts, stairs, an exterior outline and partition lines. This section
// builds the eye-level model from those surfaces as plain data: thick walls,
// one door per room, elevator door pairs, stair flights, a ceiling, door
// signs, a minimap draw list and a follow camera that does not jump. The
// page draws the data. Agents that move people are a later step (#321 and
// #323); the page takes people through __bim.walkthrough.setPeople.
// Walls, ceiling and signs show only while the page follows a person.
// See references/walkthrough.md for the input rules and the limits.
export const WALKTHROUGH = {
  wallThickness: 5 / 12, // about 5 in: two faces, a top and end caps
  clearHeight: 12,       // ceiling height above the floor surface, in feet
  floorToFloor: 15,      // stair rise for two flights, in feet
  doorWidth: 3, doorHead: 7.5,
  elevatorDoorWidth: 3.5, elevatorDoorHeight: 7,
  elevatorOpen: 1.2, elevatorHold: [4, 7], elevatorClose: 1.2, elevatorAway: [15, 40],
  eye: 5.5, chaseDistance: 8, minChaseDistance: 2, parkDistance: 4, lookAhead: 3,
  poseRate: 4, targetRate: 6, headingRate: 3, turnRateCap: 1.6, // radians per second
  pickPx: 18, hideNearFt: 3, cellSize: 1, signHeight: 0.8, supersampleCap: 1.6,
};

const wtIsObject = v => !!v && typeof v === 'object' && !Array.isArray(v);
const wtNum = (v, fallback, min, max) => (Number.isFinite(v) && v > 0 ? Math.min(max, Math.max(min, v)) : fallback);
const wtKey = p => Math.round(p[0] * 1000) + ',' + Math.round(p[1] * 1000);
const wtDist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const wtMid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
function wtUnit(v) { const n = Math.hypot(v[0], v[1]); return n > 1e-9 ? [v[0] / n, v[1] / n] : [1, 0]; }
function wtSegDir(a, b) { return wtUnit([b[0] - a[0], b[1] - a[1]]); }

// The walk-through config of a model file, with page overrides on top. The
// file form is "simulation": { "walkthrough": { "clearHeight": 12, ... } }.
// Bad values fall back to the WALKTHROUGH defaults. "layers" maps a kind to
// layer leaf names or full layer paths, for a layer whose name does not say
// what it holds. Check what a layer holds before you map it: a layer called
// "room walls" can hold the partitions, not the rooms.
export function walkthroughConfig(data, overrides) {
  const fromFile = wtIsObject(data) && wtIsObject(data.simulation) && wtIsObject(data.simulation.walkthrough)
    ? data.simulation.walkthrough : {};
  const cfg = Object.assign({}, fromFile, wtIsObject(overrides) ? overrides : {});
  const layers = {};
  if (wtIsObject(cfg.layers)) {
    for (const kind of ['room', 'corridor', 'core', 'elevator', 'stair', 'exterior', 'partition']) {
      const list = cfg.layers[kind];
      if (Array.isArray(list)) layers[kind] = list.filter(s => typeof s === 'string' && s.trim()).map(s => s.trim().toLowerCase());
    }
  }
  return {
    wallThickness: wtNum(cfg.wallThickness, WALKTHROUGH.wallThickness, 0.05, 3),
    clearHeight: wtNum(cfg.clearHeight, WALKTHROUGH.clearHeight, 6, 60),
    floorToFloor: wtNum(cfg.floorToFloor, WALKTHROUGH.floorToFloor, 6, 60),
    doorWidth: wtNum(cfg.doorWidth, WALKTHROUGH.doorWidth, 1.5, 8),
    doorHead: wtNum(cfg.doorHead, WALKTHROUGH.doorHead, 5, 20),
    elevatorDoorWidth: wtNum(cfg.elevatorDoorWidth, WALKTHROUGH.elevatorDoorWidth, 2, 10),
    chaseDistance: wtNum(cfg.chaseDistance, WALKTHROUGH.chaseDistance, 2, 40),
    cellSize: wtNum(cfg.cellSize, WALKTHROUGH.cellSize, 0.25, 5),
    layers,
  };
}

// What one element is in the plan, or null when it is not a plan surface.
// The config layer map wins. Then the layer leaf, the category and the name
// decide, in this order, so "room walls" reads as partitions, not rooms.
export function planSurfaceKind(el, config) {
  if (!wtIsObject(el)) return null;
  const cfg = config && config.layers ? config : walkthroughConfig(null, config);
  const layer = (elementLayer(el) || '').toLowerCase();
  const leaf = layer ? layer.split('::').pop().trim() : '';
  for (const [kind, names] of Object.entries(cfg.layers)) {
    if (names.includes(layer) || names.includes(leaf)) return kind;
  }
  const cat = String(el.category || '').toLowerCase();
  const text = [leaf, cat, String(el.name || '').toLowerCase(), String(el.family || '').toLowerCase()].join(' ');
  if (/\bpartition/.test(text) || leaf === 'room walls' || /\broom walls\b/.test(text)) return 'partition';
  if (/\belevator\b|\blift\b/.test(text)) return 'elevator';
  if (/\bstair/.test(text)) return 'stair';
  if (/\bcorridor\b|\bhallway\b/.test(text) || leaf === 'circulation') return 'corridor';
  if (/\bcore\b|\bshaft\b/.test(text)) return 'core';
  if (/\bexterior\b/.test(text) && /\bwall|outline|envelope|footprint/.test(text)) return 'exterior';
  if (cat === 'rooms' || cat === 'spaces' || layer.startsWith('rooms::') || /\broom\b/.test(text)) return 'room';
  return null;
}

function wtLabel(el) {
  const p = wtIsObject(el.params) ? el.params : {};
  for (const k of ['Number', 'Room Number', 'Mark']) {
    const v = p[k] && typeof p[k] === 'object' ? p[k].v : p[k];
    if (typeof v === 'string' && v.trim()) return v.trim();
    if (Number.isFinite(v)) return String(v);
  }
  const name = typeof el.name === 'string' ? el.name.trim() : '';
  if (name) return name;
  const layer = elementLayer(el) || '';
  return layer ? layer.split('::').pop().trim() : String(el.id);
}

// Merge segments that lie on one line and overlap or touch. A triangulated
// outline gives many short boundary segments; a door needs the long edge.
function wtMergeCollinear(segs) {
  const groups = new Map();
  for (const s of segs) {
    let d = wtSegDir(s.a, s.b);
    if (d[0] < -1e-9 || (Math.abs(d[0]) <= 1e-9 && d[1] < 0)) d = [-d[0], -d[1]];
    const off = d[0] * s.a[1] - d[1] * s.a[0]; // signed distance from the origin line
    const key = d.map(v => Math.round(v * 1000)).join(',') + '|' + Math.round(off * 100);
    if (!groups.has(key)) groups.set(key, { d, off, spans: [] });
    const g = groups.get(key);
    const t0 = s.a[0] * d[0] + s.a[1] * d[1], t1 = s.b[0] * d[0] + s.b[1] * d[1];
    g.spans.push([Math.min(t0, t1), Math.max(t0, t1)]);
  }
  const out = [];
  for (const g of groups.values()) {
    g.spans.sort((x, y) => x[0] - y[0]);
    const merged = [];
    for (const span of g.spans) {
      const last = merged[merged.length - 1];
      if (last && span[0] <= last[1] + 0.02) last[1] = Math.max(last[1], span[1]);
      else merged.push(span.slice());
    }
    // A point on the line: the foot of the perpendicular from the origin.
    const base = [-g.d[1] * g.off, g.d[0] * g.off];
    for (const [t0, t1] of merged) {
      if (t1 - t0 < 0.05) continue;
      out.push({ a: [base[0] + g.d[0] * t0, base[1] + g.d[1] * t0], b: [base[0] + g.d[0] * t1, base[1] + g.d[1] * t1] });
    }
  }
  return out;
}

// The outline edges of one flat element: mesh edges that one triangle uses,
// with collinear pieces merged into long edges. Interior triangulation
// edges drop out. Curved outlines stay as their polyline segments.
export function surfaceOutlineEdges(el) {
  const v = el && el.mesh && Array.isArray(el.mesh.vertices) ? el.mesh.vertices : [];
  const idx = el && el.mesh && Array.isArray(el.mesh.indices) ? el.mesh.indices : [];
  const pt = i => [v[i * 3], v[i * 3 + 1]];
  const counts = new Map();
  for (let t = 0; t + 2 < idx.length; t += 3) {
    for (const [i, j] of [[idx[t], idx[t + 1]], [idx[t + 1], idx[t + 2]], [idx[t + 2], idx[t]]]) {
      const a = pt(i), b = pt(j);
      if (!a.every(Number.isFinite) || !b.every(Number.isFinite) || wtDist(a, b) < 1e-6) continue;
      const key = [wtKey(a), wtKey(b)].sort().join('|');
      const hit = counts.get(key);
      if (hit) hit.n++;
      else counts.set(key, { a, b, n: 1 });
    }
  }
  return wtMergeCollinear([...counts.values()].filter(e => e.n === 1).map(e => ({ a: e.a, b: e.b })));
}

function wtPolygons(edges) {
  const byPoint = new Map();
  edges.forEach((e, i) => {
    for (const p of [e.a, e.b]) {
      const k = wtKey(p);
      if (!byPoint.has(k)) byPoint.set(k, []);
      byPoint.get(k).push(i);
    }
  });
  const used = new Set(), loops = [];
  for (let start = 0; start < edges.length; start++) {
    if (used.has(start)) continue;
    const loop = [edges[start].a, edges[start].b];
    used.add(start);
    let guard = 0;
    while (guard++ < edges.length + 2) {
      const head = loop[loop.length - 1];
      if (loop.length > 2 && wtKey(head) === wtKey(loop[0])) { loop.pop(); break; }
      const next = (byPoint.get(wtKey(head)) || []).find(i => !used.has(i));
      if (next === undefined) break;
      used.add(next);
      const e = edges[next];
      loop.push(wtKey(e.a) === wtKey(head) ? e.b : e.a);
    }
    if (loop.length >= 3) loops.push(loop);
  }
  return loops;
}

function wtPointSegDist(p, a, b) {
  const d = [b[0] - a[0], b[1] - a[1]], len2 = d[0] * d[0] + d[1] * d[1];
  const t = len2 > 0 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / len2)) : 0;
  return Math.hypot(p[0] - (a[0] + d[0] * t), p[1] - (a[1] + d[1] * t));
}

function wtInPolygon(p, poly) {
  for (let i = 0; i < poly.length; i++) {
    if (wtPointSegDist(p, poly[i], poly[(i + 1) % poly.length]) < 1e-6) return true;
  }
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

const wtInSurface = (s, p) => s.polygons.some(poly => wtInPolygon(p, poly));

// The longest run of one surface edge that faces a corridor. Samples along
// each outline edge step out of the surface; a sample faces a corridor when
// the stepped point lies in a corridor surface.
function wtCorridorRun(surface, corridors) {
  let best = null;
  for (const e of surface.edges) {
    const len = wtDist(e.a, e.b), dir = wtSegDir(e.a, e.b);
    let normal = [-dir[1], dir[0]];
    const mid = wtMid(e.a, e.b);
    if ((mid[0] - surface.center[0]) * normal[0] + (mid[1] - surface.center[1]) * normal[1] < 0) normal = [-normal[0], -normal[1]];
    const step = 0.25, n = Math.max(1, Math.round(len / step));
    let runStart = null;
    for (let i = 0; i <= n; i++) {
      const t = (i / n) * len;
      const p = [e.a[0] + dir[0] * (t - step / 2), e.a[1] + dir[1] * (t - step / 2)];
      const facing = i < n && corridors.some(c => wtInSurface(c, [p[0] + normal[0] * 0.75, p[1] + normal[1] * 0.75]));
      if (facing && runStart === null) runStart = Math.max(0, t - step);
      if (!facing && runStart !== null) {
        const run = { edge: e, dir, normal, t0: runStart, t1: Math.min(len, t), length: Math.min(len, t) - runStart };
        if (!best || run.length > best.length) best = run;
        runStart = null;
      }
    }
  }
  return best;
}

// Pair partition ends that face a corridor. Each end pairs with its nearest
// neighbour and with the nearest neighbour in the opposite direction.
// Nearest-only pairing pairs evenly spaced ends two by two, and every other
// room gets no door. That was the live-review bug; do not simplify this.
export function pairPartitionEnds(ends, opts) {
  const o = wtIsObject(opts) ? opts : {};
  const minGap = Number.isFinite(o.minGap) ? o.minGap : 4;
  const maxGap = Number.isFinite(o.maxGap) ? o.maxGap : 30;
  const pairs = new Map();
  (ends || []).forEach((end, i) => {
    const near = (ends || [])
      .map((other, j) => ({ j, d: wtDist(end.point, other.point) }))
      .filter(x => x.j !== i && x.d >= minGap && x.d <= maxGap && !(o.blocked && o.blocked(end, ends[x.j])))
      .sort((x, y) => x.d - y.d);
    if (!near.length) return;
    const add = j => {
      const key = [Math.min(i, j), Math.max(i, j)].join('-');
      if (!pairs.has(key)) {
        pairs.set(key, { a: ends[Math.min(i, j)], b: ends[Math.max(i, j)],
          center: wtMid(ends[i].point, ends[j].point), distance: wtDist(ends[i].point, ends[j].point) });
      }
    };
    add(near[0].j);
    const first = wtSegDir(end.point, ends[near[0].j].point);
    const opposite = near.find(x => {
      const d = wtSegDir(end.point, ends[x.j].point);
      return d[0] * first[0] + d[1] * first[1] < -0.5;
    });
    if (opposite) add(opposite.j);
  });
  const paired = new Set();
  for (const p of pairs.values()) { paired.add(p.a); paired.add(p.b); }
  return { pairs: [...pairs.values()], unpaired: (ends || []).filter(e => !paired.has(e)) };
}

// Split wall candidates at collinear endpoints and at crossings, then merge
// identical pieces. A shared edge of two rooms becomes one wall, with both
// rooms named as its sources. A corridor outline makes no candidate at all.
function wtBuildWalls(candidates, cfg) {
  const splitAt = candidates.map(() => new Set([0, 1]));
  const projT = (p, s) => {
    const d = [s.b[0] - s.a[0], s.b[1] - s.a[1]], len2 = d[0] * d[0] + d[1] * d[1];
    if (len2 < 1e-9) return null;
    const t = ((p[0] - s.a[0]) * d[0] + (p[1] - s.a[1]) * d[1]) / len2;
    const q = [s.a[0] + d[0] * t, s.a[1] + d[1] * t];
    return wtDist(p, q) < 0.02 && t > 1e-4 && t < 1 - 1e-4 ? t : null;
  };
  candidates.forEach((s, i) => {
    candidates.forEach((other, j) => {
      if (i === j || Math.abs(s.z - other.z) > 0.01) return;
      for (const p of [other.a, other.b]) { const t = projT(p, s); if (t !== null) splitAt[i].add(t); }
      // A crossing (a partition through a wall) splits both segments.
      const d1 = [s.b[0] - s.a[0], s.b[1] - s.a[1]], d2 = [other.b[0] - other.a[0], other.b[1] - other.a[1]];
      const den = d1[0] * d2[1] - d1[1] * d2[0];
      if (Math.abs(den) > 1e-9) {
        const t = ((other.a[0] - s.a[0]) * d2[1] - (other.a[1] - s.a[1]) * d2[0]) / den;
        const u = ((other.a[0] - s.a[0]) * d1[1] - (other.a[1] - s.a[1]) * d1[0]) / den;
        if (t > 1e-4 && t < 1 - 1e-4 && u > 1e-4 && u < 1 - 1e-4) splitAt[i].add(t);
      }
    });
  });
  const byKey = new Map();
  candidates.forEach((s, i) => {
    const ts = [...splitAt[i]].sort((x, y) => x - y);
    for (let k = 0; k + 1 < ts.length; k++) {
      const at = t => [s.a[0] + (s.b[0] - s.a[0]) * t, s.a[1] + (s.b[1] - s.a[1]) * t];
      const a = at(ts[k]), b = at(ts[k + 1]);
      if (wtDist(a, b) < 0.05) continue;
      const key = [wtKey(a), wtKey(b)].sort().join('|') + '|' + Math.round(s.z * 100);
      const hit = byKey.get(key);
      if (hit) {
        if (!hit.sources.includes(s.sourceId)) hit.sources.push(s.sourceId);
        if (!hit.kinds.includes(s.kind)) hit.kinds.push(s.kind);
      } else {
        byKey.set(key, { id: 'wall-' + byKey.size, a, b, z0: s.z, z1: s.z + cfg.clearHeight,
          thickness: cfg.wallThickness, sources: [s.sourceId], kinds: [s.kind] });
      }
    }
  });
  return [...byKey.values()];
}

// The solid pieces of every wall after the door openings cut it: side pieces
// at full height and a head piece above each opening. A piece is a thick
// segment; wallBoxCorners gives its two faces, top and end caps.
export function wallPieces(model) {
  const pieces = [];
  for (const wall of (model && model.walls) || []) {
    const len = wtDist(wall.a, wall.b), dir = wtSegDir(wall.a, wall.b);
    const cuts = [];
    for (const o of model.openings || []) {
      if (Math.abs(o.z - wall.z0) > 0.01) continue;
      const od = wtSegDir(o.a, o.b);
      if (Math.abs(od[0] * dir[0] + od[1] * dir[1]) < 0.999) continue;
      if (wtPointSegDist(o.center, wall.a, wall.b) > 0.05) continue;
      const t = p => (p[0] - wall.a[0]) * dir[0] + (p[1] - wall.a[1]) * dir[1];
      const t0 = Math.max(0, Math.min(t(o.a), t(o.b))), t1 = Math.min(len, Math.max(t(o.a), t(o.b)));
      if (t1 - t0 > 0.01) cuts.push({ t0, t1, head: wall.z0 + o.head });
    }
    cuts.sort((x, y) => x.t0 - y.t0);
    const at = t => [wall.a[0] + dir[0] * t, wall.a[1] + dir[1] * t];
    let cursor = 0;
    const push = (t0, t1, z0, z1, kind) => {
      if (t1 - t0 > 0.01 && z1 - z0 > 0.01) {
        pieces.push({ wallId: wall.id, a: at(t0), b: at(t1), z0, z1, thickness: wall.thickness, kind });
      }
    };
    for (const cut of cuts) {
      push(cursor, Math.max(cursor, cut.t0), wall.z0, wall.z1, 'wall');
      push(cut.t0, cut.t1, cut.head, wall.z1, 'head');
      cursor = Math.max(cursor, cut.t1);
    }
    push(cursor, len, wall.z0, wall.z1, 'wall');
  }
  return pieces;
}

// Eight corners and six faces of one thick wall piece. The end caps read as
// door jambs at an opening. Face order: face A, face B, top, bottom, cap A,
// cap B. Each face lists four corner indices.
export function wallBoxCorners(piece) {
  const dir = wtSegDir(piece.a, piece.b), n = [-dir[1], dir[0]], h = piece.thickness / 2;
  const off = (p, s, z) => [p[0] + n[0] * h * s, p[1] + n[1] * h * s, z];
  const corners = [
    off(piece.a, 1, piece.z0), off(piece.b, 1, piece.z0), off(piece.b, 1, piece.z1), off(piece.a, 1, piece.z1),
    off(piece.a, -1, piece.z0), off(piece.b, -1, piece.z0), off(piece.b, -1, piece.z1), off(piece.a, -1, piece.z1),
  ];
  return { corners, faces: [[0, 1, 2, 3], [5, 4, 7, 6], [3, 2, 6, 7], [4, 5, 1, 0], [4, 0, 3, 7], [1, 5, 6, 2]] };
}

// The corridor-side normal at a door: the mean of the directions that stay
// in a corridor, sampled around the door. A sign mounted with this normal
// faces the people who walk past. The fallback is the edge outward normal.
export function meanWalkableNormal(model, center, fallback) {
  const corridors = ((model && model.surfaces) || []).filter(s => s.kind === 'corridor');
  let mx = 0, my = 0, n = 0;
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2, d = [Math.cos(a), Math.sin(a)];
    const p = [center[0] + d[0] * 2, center[1] + d[1] * 2];
    if (corridors.some(c => wtInSurface(c, p))) { mx += d[0]; my += d[1]; n++; }
  }
  if (n && Math.hypot(mx, my) > 1e-6) return wtUnit([mx, my]);
  return fallback ? wtUnit(fallback) : [0, 1];
}

function wtStairFlights(surface, cfg) {
  const b = surface.bounds, w = b.max[0] - b.min[0], d = b.max[1] - b.min[1];
  const alongX = w >= d, long = alongX ? w : d, short = alongX ? d : w;
  const landing = Math.min(4, long * 0.25), run = Math.max(1, long - landing - 1);
  const rise = cfg.floorToFloor / 2, steps = Math.max(2, Math.ceil(rise / (7 / 12)));
  const tread = run / steps, riser = rise / steps;
  const flightWidth = Math.max(1, (short - 1.5) / 2);
  const flights = [];
  for (let f = 0; f < 2; f++) {
    const side = f === 0 ? -1 : 1, list = [];
    for (let i = 0; i < steps; i++) {
      const along = 0.5 + tread * (i + 0.5);
      const fromStart = f === 0 ? along : long - along;
      const across = short / 2 + side * (flightWidth / 2 + 0.25);
      const cx = alongX ? b.min[0] + fromStart : b.min[0] + across;
      const cy = alongX ? b.min[1] + across : b.min[1] + fromStart;
      const zTop = surface.z + rise * f + riser * (i + 1);
      list.push({ center: [cx, cy, zTop], size: alongX ? [tread, flightWidth] : [flightWidth, tread],
        z0: zTop - riser, z1: zTop });
    }
    flights.push({ direction: f === 0 ? 1 : -1, width: flightWidth, steps: list });
  }
  return flights;
}

// Build the walk-through model from a model file. Pure data in, pure data
// out. A file with no plan surfaces gives available: false and empty lists,
// and the page stays as it was. Rooms with no door are named, not hidden.
// The generated walls, ceiling and signs show at eye level only: follow
// mode, a guided tour eye-level shot and the eye-level still.
export function planShellVisible(view) {
  const v = view || {};
  return !!(v.following || v.tourEyeLevel || v.stillEyeLevel) && !v.hideWalls;
}

export function buildWalkthrough(data, overrides) {
  const cfg = walkthroughConfig(data, overrides);
  const elements = wtIsObject(data) && Array.isArray(data.elements) ? data.elements : [];
  const surfaces = [];
  for (const el of elements) {
    const kind = planSurfaceKind(el, cfg);
    if (!kind || kind === 'partition') continue;
    if (!el.mesh || !isFlatMesh(el.mesh.vertices || [])) continue;
    const edges = surfaceOutlineEdges(el);
    if (!edges.length) continue;
    const b = elementBounds(el);
    surfaces.push({ id: el.id, kind, name: typeof el.name === 'string' ? el.name : '', label: wtLabel(el),
      layer: elementLayer(el), z: b.min[2], edges, polygons: wtPolygons(edges),
      bounds: { min: [b.min[0], b.min[1]], max: [b.max[0], b.max[1]] },
      center: [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2], doorId: null });
  }
  const empty = { available: false, config: cfg, surfaces, walls: [], openings: [], doors: [], signs: [],
    elevators: [], stairs: [], ceiling: { z: null, triangles: [] }, walkable: null, bounds: null,
    noDoorRooms: [], unpairedPartitionEnds: [], floorZ: null };
  if (!surfaces.length) return empty;
  const corridors = surfaces.filter(s => s.kind === 'corridor');
  const floorZ = surfaces.slice().sort((x, y) =>
    surfaces.filter(s => Math.abs(s.z - x.z) < 0.01).length - surfaces.filter(s => Math.abs(s.z - y.z) < 0.01).length).pop().z;

  // Partition lines: paths of kind "partition", and thin partition elements
  // read as their centerline. Their ends can pair into room-front doors.
  const partitionSegs = [], partitionEnds = [];
  const addPartitionLine = (points, sourceId, z) => {
    for (let i = 0; i + 1 < points.length; i++) {
      partitionSegs.push({ a: points[i], b: points[i + 1], z, kind: 'partition', sourceId });
    }
    if (points.length >= 2) {
      partitionEnds.push({ point: points[0], dir: wtSegDir(points[1], points[0]), sourceId, z });
      const last = points[points.length - 1];
      partitionEnds.push({ point: last, dir: wtSegDir(points[points.length - 2], last), sourceId, z });
    }
  };
  for (const path of normalizePaths(data).paths) {
    if (/^partition/.test(path.kind) && path.points.length >= 2) {
      addPartitionLine(path.points.map(p => [p[0], p[1]]), path.id || 'partition-path', path.points[0][2] || floorZ);
    }
  }
  for (const el of elements) {
    if (planSurfaceKind(el, cfg) !== 'partition' || !el.mesh || !isFlatMesh(el.mesh.vertices || [])) continue;
    const b = elementBounds(el), w = b.max[0] - b.min[0], d = b.max[1] - b.min[1];
    if (Math.min(w, d) > 1.5) continue; // a wide partition surface is a zone, not a line; map its layer
    const c = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2];
    addPartitionLine(w >= d ? [[b.min[0], c[1]], [b.max[0], c[1]]] : [[c[0], b.min[1]], [c[0], b.max[1]]], el.id, b.min[2]);
  }

  const model = { available: true, config: cfg, surfaces, walls: [], openings: [], doors: [], signs: [],
    elevators: [], stairs: [], ceiling: { z: floorZ + cfg.clearHeight, triangles: [] },
    walkable: null, bounds: null, noDoorRooms: [], unpairedPartitionEnds: [], floorZ };
  const candidates = [];
  for (const s of surfaces) {
    if (s.kind === 'corridor') continue; // corridor surfaces make no walls
    for (const e of s.edges) candidates.push({ a: e.a, b: e.b, z: s.z, kind: s.kind, sourceId: s.id });
  }
  candidates.push(...partitionSegs);

  const addDoor = (kind, surface, run, width, head, label) => {
    const len = wtDist(run.edge.a, run.edge.b);
    const lo = Math.max(width / 2, run.t0 + width / 2), hi = Math.min(len - width / 2, run.t1 - width / 2);
    const centerT = lo <= hi ? Math.max(lo, Math.min(hi, (run.t0 + run.t1) / 2))
      : Math.max(width / 2, Math.min(len - width / 2, (run.t0 + run.t1) / 2));
    const center = [run.edge.a[0] + run.dir[0] * centerT, run.edge.a[1] + run.dir[1] * centerT];
    const normal = meanWalkableNormal(model, center, run.normal);
    const a = [center[0] - run.dir[0] * width / 2, center[1] - run.dir[1] * width / 2];
    const b = [center[0] + run.dir[0] * width / 2, center[1] + run.dir[1] * width / 2];
    const door = { id: 'door-' + model.doors.length, kind, surfaceId: surface ? surface.id : null,
      center, a, b, dir: run.dir, normal, width, head, z: surface ? surface.z : floorZ, label: label || '' };
    model.doors.push(door);
    model.openings.push({ center, a, b, head, z: door.z, kind, doorId: door.id });
    if (surface) surface.doorId = door.id;
    if (label) {
      const signCenter = [center[0] + normal[0] * (cfg.wallThickness / 2 + 0.03),
        center[1] + normal[1] * (cfg.wallThickness / 2 + 0.03), door.z + head + 0.7];
      model.signs.push({ id: 'sign-' + model.signs.length, doorId: door.id, text: label, center: signCenter,
        normal, dir: run.dir, width: Math.max(1.6, Math.min(4, label.length * 0.32)), height: WALKTHROUGH.signHeight });
    }
    return door;
  };

  for (const s of surfaces) {
    if (s.kind === 'room' || s.kind === 'stair') {
      const run = wtCorridorRun(s, corridors);
      if (run && run.length >= cfg.doorWidth) addDoor(s.kind, s, run, cfg.doorWidth, cfg.doorHead, s.label);
      else model.noDoorRooms.push({ id: s.id, label: s.label, kind: s.kind,
        reason: run ? 'corridor-facing edge is shorter than the door width' : 'no corridor-facing edge' });
    }
    if (s.kind === 'stair') model.stairs.push({ id: s.id, surfaceId: s.id, doorId: s.doorId, flights: wtStairFlights(s, cfg) });
    if (s.kind === 'elevator') {
      // Steel door pair on the lobby face only. Shaft faces toward a
      // corridor behind the bank stay plain walls, with no opening.
      const run = wtCorridorRun(s, corridors);
      let door = null;
      if (run && run.length >= cfg.elevatorDoorWidth) {
        door = addDoor('elevator', s, run, cfg.elevatorDoorWidth, WALKTHROUGH.elevatorDoorHeight, '');
      }
      model.elevators.push({ id: s.id, surfaceId: s.id, doorId: door ? door.id : null,
        center: door ? door.center : s.center, dir: door ? door.dir : [1, 0], normal: door ? door.normal : [0, 1],
        width: cfg.elevatorDoorWidth, height: WALKTHROUGH.elevatorDoorHeight, z: s.z,
        panels: door ? [-1, 1].map(side => ({ side, width: cfg.elevatorDoorWidth / 2,
          center: [door.center[0] + door.dir[0] * side * cfg.elevatorDoorWidth / 4
            + door.normal[0] * (cfg.wallThickness / 2 + 0.02),
          door.center[1] + door.dir[1] * side * cfg.elevatorDoorWidth / 4
            + door.normal[1] * (cfg.wallThickness / 2 + 0.02)] })) : [] });
    }
  }

  // Room fronts from partition ends, for plans where the rooms are one zone
  // surface and the partitions carry the room divisions.
  const facingEnds = partitionEnds.filter(end => {
    const probes = [0.5, 1, 1.5].map(t => [end.point[0] + end.dir[0] * t, end.point[1] + end.dir[1] * t]);
    return probes.some(p => corridors.some(c => wtInSurface(c, p)));
  });
  const solids = surfaces.filter(s => ['core', 'elevator', 'stair'].includes(s.kind));
  const { pairs, unpaired } = pairPartitionEnds(facingEnds, {
    blocked: (x, y) => {
      const mid = wtMid(x.point, y.point);
      if (solids.some(s => wtInSurface(s, mid))) return true;
      // A front wall lies on the corridor edge. A pair across the corridor
      // would wall the corridor shut; its midpoint sits deep inside it.
      return corridors.some(c => wtInSurface(c, mid)
        && Math.min(...c.edges.map(e => wtPointSegDist(mid, e.a, e.b))) > 1);
    },
  });
  model.unpairedPartitionEnds = unpaired.map(e => ({ point: e.point, sourceId: e.sourceId }));
  for (const pair of pairs) {
    if (model.doors.some(d => wtDist(d.center, pair.center) < 2)) continue;
    candidates.push({ a: pair.a.point, b: pair.b.point, z: floorZ, kind: 'partition-front', sourceId: 'partition-front' });
    const behind = [pair.center[0], pair.center[1]];
    const room = surfaces.find(s => s.kind === 'room' && !s.doorId
      && wtInSurface(s, [behind[0] - pair.a.dir[0] * 2, behind[1] - pair.a.dir[1] * 2]));
    const dir = wtSegDir(pair.a.point, pair.b.point);
    const run = { edge: { a: pair.a.point, b: pair.b.point }, dir, normal: pair.a.dir, t0: 0, t1: pair.distance };
    const door = addDoor('partition', room || null, run, cfg.doorWidth, cfg.doorHead, room ? room.label : '');
    if (room) model.noDoorRooms = model.noDoorRooms.filter(r => r.id !== room.id);
    door.partitionPair = [pair.a.point, pair.b.point];
  }

  model.walls = wtBuildWalls(candidates, cfg);

  // Ceiling: the floor surfaces lifted to the clear height. The exterior
  // footprint is not a floor, so it makes no ceiling. No wall or ceiling
  // shadow: the page keeps shadow maps off and both materials unshadowed.
  const surfaceById = new Map(surfaces.map(s => [String(s.id), s]));
  for (const el of elements) {
    const s = surfaceById.get(String(el.id));
    if (!s || s.kind === 'exterior') continue;
    const v = el.mesh.vertices, idx = el.mesh.indices;
    for (let t = 0; t + 2 < idx.length; t += 3) {
      const tri = [idx[t], idx[t + 1], idx[t + 2]].map(i => [v[i * 3], v[i * 3 + 1], s.z + cfg.clearHeight]);
      model.ceiling.triangles.push(tri);
    }
  }

  const xs = surfaces.flatMap(s => [s.bounds.min[0], s.bounds.max[0]]);
  const ys = surfaces.flatMap(s => [s.bounds.min[1], s.bounds.max[1]]);
  model.bounds = { min: [Math.min(...xs), Math.min(...ys)], max: [Math.max(...xs), Math.max(...ys)] };
  // Walkable cells for the chase camera: corridor cells and door thresholds.
  let cell = cfg.cellSize;
  const span = [model.bounds.max[0] - model.bounds.min[0], model.bounds.max[1] - model.bounds.min[1]];
  while (span[0] / cell > 400 || span[1] / cell > 400) cell *= 2;
  const cols = Math.max(1, Math.ceil(span[0] / cell)), rows = Math.max(1, Math.ceil(span[1] / cell));
  const cells = new Array(cols * rows).fill(0);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const p = [model.bounds.min[0] + (c + 0.5) * cell, model.bounds.min[1] + (r + 0.5) * cell];
      if (corridors.some(s => wtInSurface(s, p)) || wtDoorThreshold(model, p)) cells[r * cols + c] = 1;
    }
  }
  model.walkable = { origin: model.bounds.min.slice(), cellSize: cell, cols, rows, cells };
  return model;
}

function wtDoorThreshold(model, p) {
  return (model.doors || []).some(d => {
    const rel = [p[0] - d.center[0], p[1] - d.center[1]];
    const along = rel[0] * d.dir[0] + rel[1] * d.dir[1];
    const across = rel[0] * d.normal[0] + rel[1] * d.normal[1];
    return Math.abs(along) <= d.width / 2 && Math.abs(across) <= 1;
  });
}

// Is a plan point on a walkable cell (a corridor, or a door threshold)?
export function walkableAt(model, x, y) {
  if (!model || !model.walkable) return false;
  const p = [x, y];
  if (model.surfaces.some(s => s.kind === 'corridor' && wtInSurface(s, p))) return true;
  if (wtDoorThreshold(model, p)) return true;
  const w = model.walkable;
  const c = Math.floor((x - w.origin[0]) / w.cellSize), r = Math.floor((y - w.origin[1]) / w.cellSize);
  return c >= 0 && r >= 0 && c < w.cols && r < w.rows && w.cells[r * w.cols + c] === 1;
}

// The room, stair or elevator surface that holds a plan point, or null in a
// corridor. The follow camera parks at the door of this space.
export function spaceAt(model, x, y) {
  if (!model) return null;
  return model.surfaces.find(s => ['room', 'stair', 'elevator'].includes(s.kind) && wtInSurface(s, [x, y])) || null;
}

// A flat sign on the corridor face of the wall, never a sprite. The page
// also draws an HTML tag at the sign center, projected each frame, so the
// text stays sharp and keeps its size in plan and in perspective. A sprite
// with sizeAttenuation off shrinks under an orthographic camera, and a
// camera-facing sprite cuts into the wall at an angle.
export function signVisible(sign, cameraPos, viewDir, isParallel) {
  if (!sign || !cameraPos) return false;
  if (isParallel && viewDir && Math.abs(viewDir[2]) > 0.7) return true; // plan: labels read from above
  const toCam = [cameraPos[0] - sign.center[0], cameraPos[1] - sign.center[1]];
  const n = Math.hypot(toCam[0], toCam[1]);
  if (n < 1e-6) return false;
  return (toCam[0] * sign.normal[0] + toCam[1] * sign.normal[1]) / n > 0.05;
}

// Frame-rate independent easing share for one frame of dt seconds. A fixed
// share per frame drags at a low frame rate.
export function easeFactor(dt, rate) {
  if (!(dt > 0)) return 0;
  return 1 - Math.exp(-rate * Math.min(dt, 0.25));
}

// The signed short-way angle from a to b, in radians.
export function angleDelta(a, b) { return wrapAngle(b - a); }

export function createFollow(person, model, opts) {
  const state = { personId: person ? person.id : null, pos: null, target: null,
    heading: person && Number.isFinite(person.heading) ? person.heading : 0,
    parked: false, doorId: null, wantedPos: null, initialized: false, frozen: false };
  if (person && model) followStep(state, person, 0, model, opts);
  return state;
}

// The walkable cell center nearest an ideal chase point, with a clear
// walkable line to the person. Used when stepping straight back leaves the
// corridor, for example at the end of a corridor or in a bend.
function wtNearestWalkable(model, ideal, personPos, radius) {
  const w = model.walkable;
  if (!w) return null;
  let best = null;
  const c0 = Math.max(0, Math.floor((ideal[0] - radius - w.origin[0]) / w.cellSize));
  const c1 = Math.min(w.cols - 1, Math.ceil((ideal[0] + radius - w.origin[0]) / w.cellSize));
  const r0 = Math.max(0, Math.floor((ideal[1] - radius - w.origin[1]) / w.cellSize));
  const r1 = Math.min(w.rows - 1, Math.ceil((ideal[1] + radius - w.origin[1]) / w.cellSize));
  for (let r = r0; r <= r1; r++) {
    for (let c = c0; c <= c1; c++) {
      if (!w.cells[r * w.cols + c]) continue;
      const p = [w.origin[0] + (c + 0.5) * w.cellSize, w.origin[1] + (r + 0.5) * w.cellSize];
      const d = wtDist(p, ideal);
      if (d > radius || (best && d >= best.d)) continue;
      let clear = true;
      const steps = Math.max(1, Math.ceil(wtDist(p, personPos)));
      for (let s = 1; clear && s < steps; s++) {
        clear = walkableAt(model,
          p[0] + (personPos[0] - p[0]) * s / steps, p[1] + (personPos[1] - p[1]) * s / steps);
      }
      if (clear) best = { p, d };
    }
  }
  return best ? best.p : null;
}

// One follow step. Ease the camera pose and target toward the wanted pose,
// ease the heading by angle the short way round, and cap the turn rate. A
// vector lerp of the heading passes through zero on a U-turn and flips the
// camera. The chase camera steps back only over walkable cells. While the
// person is inside a room, the camera stays parked at the door.
export function followStep(state, person, dt, model, opts) {
  if (!state || !person || !model || !model.available) return state;
  const o = wtIsObject(opts) ? opts : {};
  const chase = wtNum(o.chaseDistance, model.config.chaseDistance, 2, 40);
  const px = person.pos[0], py = person.pos[1];
  const floorZ = Number.isFinite(person.pos[2]) ? person.pos[2] : model.floorZ;
  const eyeZ = floorZ + WALKTHROUGH.eye;

  if (dt > 0 && Number.isFinite(person.heading)) {
    const delta = angleDelta(state.heading, person.heading);
    const eased = delta * easeFactor(dt, WALKTHROUGH.headingRate);
    const cap = WALKTHROUGH.turnRateCap * Math.min(dt, 0.25);
    state.heading = wrapAngle(state.heading + Math.max(-cap, Math.min(cap, eased)));
  } else if (!state.initialized && Number.isFinite(person.heading)) {
    state.heading = person.heading;
  }
  const headVec = [Math.cos(state.heading), Math.sin(state.heading)];
  const space = spaceAt(model, px, py);
  const door = space && space.doorId ? model.doors.find(d => d.id === space.doorId) : null;
  let wantedPos, wantedTarget, parked = false;
  if (door) {
    parked = true;
    const tries = [WALKTHROUGH.parkDistance, 3, 2, 5, 6, 8];
    const dist = tries.find(d => walkableAt(model,
      door.center[0] + door.normal[0] * d, door.center[1] + door.normal[1] * d)) || WALKTHROUGH.parkDistance;
    wantedPos = [door.center[0] + door.normal[0] * dist, door.center[1] + door.normal[1] * dist, eyeZ];
    wantedTarget = [px, py, floorZ + 4.5];
  } else {
    wantedPos = null;
    for (let d = chase; d >= WALKTHROUGH.minChaseDistance - 1e-9; d -= 0.5) {
      const cand = [px - headVec[0] * d, py - headVec[1] * d];
      let clear = walkableAt(model, cand[0], cand[1]);
      for (let s = 1; clear && s < d; s += 1) {
        clear = walkableAt(model, px - headVec[0] * s, py - headVec[1] * s);
      }
      if (clear) { wantedPos = [cand[0], cand[1], eyeZ]; break; }
    }
    if (!wantedPos) {
      const near = wtNearestWalkable(model, [px - headVec[0] * chase, py - headVec[1] * chase], [px, py], chase + 2);
      wantedPos = near ? [near[0], near[1], eyeZ] : (state.pos ? state.pos.slice() : [px, py, eyeZ]);
    }
    wantedTarget = [px + headVec[0] * WALKTHROUGH.lookAhead, py + headVec[1] * WALKTHROUGH.lookAhead, floorZ + 5];
  }
  state.parked = parked;
  state.doorId = door ? door.id : null;
  state.wantedPos = wantedPos.slice();
  if (!state.initialized || !(dt > 0)) {
    if (!state.initialized) { state.pos = wantedPos.slice(); state.target = wantedTarget.slice(); state.initialized = true; }
    return state;
  }
  const kp = easeFactor(dt, WALKTHROUGH.poseRate), kt = easeFactor(dt, WALKTHROUGH.targetRate);
  state.pos = state.pos.map((v, i) => v + (wantedPos[i] - v) * kp);
  state.target = state.target.map((v, i) => v + (wantedTarget[i] - v) * kt);
  return state;
}

// People within about 3 ft of an eye-level camera are not drawn. The tour
// camera walked through people in the lobby; a figure that fills the screen
// reads as a wall. Plan distance decides, because the eye is 5.5 ft up.
export function visiblePeople(people, cameraPos, hideFt) {
  const hide = Number.isFinite(hideFt) ? hideFt : WALKTHROUGH.hideNearFt;
  return (people || []).filter(p => !cameraPos
    || Math.hypot(p.pos[0] - cameraPos[0], p.pos[1] - cameraPos[1]) >= hide);
}

// Pick a small person by distance to the ray, not by mesh raycast. The
// nearest person within about 18 px at their distance wins. The pixel size
// at a distance comes from the vertical field of view and the viewport
// height in pixels. Returns { person, pixelDistance, distance } or null.
export function pickPerson(people, origin, dir, opts) {
  const o = wtIsObject(opts) ? opts : {};
  const pickPx = Number.isFinite(o.pickPx) ? o.pickPx : WALKTHROUGH.pickPx;
  const heightPx = Number.isFinite(o.viewportHeightPx) && o.viewportHeightPx > 0 ? o.viewportHeightPx : 800;
  const fov = Number.isFinite(o.fovDeg) ? o.fovDeg : WALK.fov;
  const d = wtUnit3(dir);
  let best = null;
  for (const person of people || []) {
    const chest = [person.pos[0], person.pos[1], (Number.isFinite(person.pos[2]) ? person.pos[2] : 0) + 3];
    const rel = [chest[0] - origin[0], chest[1] - origin[1], chest[2] - origin[2]];
    const along = rel[0] * d[0] + rel[1] * d[1] + rel[2] * d[2];
    if (along <= 0) continue;
    const perp = Math.hypot(rel[0] - d[0] * along, rel[1] - d[1] * along, rel[2] - d[2] * along);
    const worldPerPixel = Number.isFinite(o.worldPerPixel) && o.worldPerPixel > 0
      ? o.worldPerPixel // parallel (plan) camera: the caller gives the scale
      : (2 * along * Math.tan((fov * DEG) / 2)) / heightPx;
    const pixelDistance = perp / worldPerPixel;
    if (pixelDistance <= pickPx && (!best || pixelDistance < best.pixelDistance)) {
      best = { person, pixelDistance, distance: along };
    }
  }
  return best;
}

function wtUnit3(v) {
  const n = Math.hypot(v[0], v[1], v[2]);
  return n > 1e-9 ? [v[0] / n, v[1] / n, v[2] / n] : [1, 0, 0];
}

// Role colours for minimap dots and figures. The viewer interface
// stays gray; role colour is the one hue exception, called out in the PR,
// because a role dot in gray does not read at minimap size. Known roles
// take the entourage palette (issue #323, ROLE_PALETTES at the end of
// this file), so the dot, the legend and the figure agree. An unknown
// role takes a hashed colour clear of the violet interface accent.
const WT_ROLE_COLORS = ['#c0392b', '#2471a3', '#229954', '#b7950b', '#ca6f1e', '#148f77', '#922b21', '#1a5276'];
export function roleColor(role) {
  const s = String(role || 'person');
  if (ROLE_PALETTES[s]) return ROLE_PALETTES[s].primary;
  let h = 0;
  for (const ch of s) h = (Math.imul(h, 31) + ch.codePointAt(0)) >>> 0;
  return WT_ROLE_COLORS[h % WT_ROLE_COLORS.length];
}

// Minimap projection: north up, east right, fit the plan bounds into the
// box with padding. The same layout projects walls, people and the cone,
// so the cone matches the view direction by construction.
export function minimapLayout(bounds, width, height, padding) {
  const pad = Number.isFinite(padding) ? padding : 8;
  const w = Math.max(10, width), h = Math.max(10, height);
  const spanX = Math.max(1, bounds.max[0] - bounds.min[0]);
  const spanY = Math.max(1, bounds.max[1] - bounds.min[1]);
  const scale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);
  return { bounds, width: w, height: h, padding: pad, scale,
    originX: (w - spanX * scale) / 2, originY: (h - spanY * scale) / 2 };
}

export function minimapProject(layout, x, y) {
  return [layout.originX + (x - layout.bounds.min[0]) * layout.scale,
    layout.originY + (layout.bounds.max[1] - y) * layout.scale];
}

// The camera field-of-view cone in plan points: apex at the camera, arc
// across the view direction. Heading is the plan angle from +X toward +Y.
export function fovConePoints(pos, heading, fovDeg, radiusFt) {
  const fov = (Number.isFinite(fovDeg) ? fovDeg : WALK.fov) * DEG;
  const r = Number.isFinite(radiusFt) ? radiusFt : 18;
  const pts = [[pos[0], pos[1]]];
  for (let i = 0; i <= 8; i++) {
    const a = heading - fov / 2 + (fov * i) / 8;
    pts.push([pos[0] + Math.cos(a) * r, pos[1] + Math.sin(a) * r]);
  }
  return pts;
}

// One minimap frame as plain data: corridor polygons, wall segments, people
// as role-coloured dots, nurse calls as rings, and the camera cone. The
// page draws this list on a 2D canvas in the right column while following.
export function minimapDrawList(model, people, calls, camera, layout, t) {
  if (!model || !model.available || !layout) return null;
  const proj = p => minimapProject(layout, p[0], p[1]);
  const time = Number.isFinite(t) ? t : 0;
  return {
    corridors: model.surfaces.filter(s => s.kind === 'corridor')
      .map(s => s.polygons.map(poly => poly.map(proj))),
    walls: model.walls.map(w => [proj(w.a), proj(w.b)]),
    doors: model.doors.map(d => [proj(d.a), proj(d.b)]),
    people: (people || []).map(p => ({ id: p.id, role: p.role || 'person',
      color: roleColor(p.role),
      // A white doctor dot needs a dark ring on the light plan fill.
      stroke: roleColor(p.role) === ROLE_PALETTES.doctor.primary ? '#3a3a38' : null,
      at: proj(p.pos) })),
    calls: (calls || []).map(c => ({ id: c.id, kind: c.kind || 'call',
      color: c.color || (c.kind === 'alarm' ? '#d97706' : '#c0392b'),
      at: proj(c.pos), radius: 6 + 3 * (0.5 + 0.5 * Math.sin(time * 4)) })),
    cone: camera ? fovConePoints(camera.pos, camera.heading, camera.fovDeg).map(proj) : [],
    camera: camera ? { at: proj(camera.pos), heading: camera.heading } : null,
  };
}

// One elevator car cycle: doors open 1.2 s, hold 4 to 7 s, close 1.2 s,
// then the car is away 15 to 40 s. Hold and away come from the seeded
// source per cycle, so the same time gives the same state. The simulation
// drives the doors; a random wait does not stand in for the elevators.
export function elevatorDoorState(t, carIndex, seed) {
  const index = Number.isFinite(carIndex) ? Math.abs(Math.floor(carIndex)) : 0;
  let time = Math.max(0, Number.isFinite(t) ? t : 0) + index * 7.3;
  for (let cycle = 0; cycle < 100000; cycle++) {
    const rng = createSeededRng(String(seed === undefined ? 1 : seed) + ':' + index + ':' + cycle);
    const hold = rng.range(WALKTHROUGH.elevatorHold[0], WALKTHROUGH.elevatorHold[1]);
    const away = rng.range(WALKTHROUGH.elevatorAway[0], WALKTHROUGH.elevatorAway[1]);
    const total = WALKTHROUGH.elevatorOpen + hold + WALKTHROUGH.elevatorClose + away;
    if (time >= total) { time -= total; continue; }
    if (time < WALKTHROUGH.elevatorOpen) {
      return { phase: 'opening', open: time / WALKTHROUGH.elevatorOpen, hold, away };
    }
    time -= WALKTHROUGH.elevatorOpen;
    if (time < hold) return { phase: 'hold', open: 1, hold, away };
    time -= hold;
    if (time < WALKTHROUGH.elevatorClose) {
      return { phase: 'closing', open: 1 - time / WALKTHROUGH.elevatorClose, hold, away };
    }
    return { phase: 'away', open: 0, hold, away };
  }
  return { phase: 'away', open: 0, hold: 0, away: 0 };
}

// Eye-level image quality, as far as this viewer can take it. The renderer
// already runs with antialias on, which is MSAA on the default framebuffer;
// the sample count is the browser and GPU choice, not a page setting. There
// is no post-processing composer in the page, so there is no SMAA pass and
// no site ambient occlusion to turn off. The offline page embeds only the
// three.js core module, and the SMAA and AO passes live in addons. What the
// page does instead: supersample while following when the GPU has headroom,
// and keep every shadow map off so walls and ceiling cast no shadow.
export function walkthroughQuality() {
  return { msaa: true, smaa: false, ambientOcclusion: false, shadows: false,
    supersampleCap: WALKTHROUGH.supersampleCap };
}

// The pixel ratio while following or walking at eye level. With GPU
// headroom, raise the ratio above the device ratio, up to 1.6 times on a
// 1x display (supersampling). When frames get slow, drop back to the
// adaptive ratio, which the timer-query check already lowers.
export function followPixelRatio(devicePixelRatio, scale, gpuMs) {
  const base = adaptPixelRatio(devicePixelRatio, scale);
  if (!Number.isFinite(gpuMs) || gpuMs > ADAPT.raiseMs) return base;
  const dpr = devicePixelRatio || 1;
  return Math.min(ADAPT.maxRatio, Math.max(base, Math.min(WALKTHROUGH.supersampleCap, dpr * WALKTHROUGH.supersampleCap)));
}

// ---- Site traffic (issue #318) ----
// Rhino curves and points on "...::Car Paths::<kind>" layers drive cars.
// The exporter writes each one as a path: kind is the layer kind, points are
// in feet, and a public export names the layer "Car Path - <kind>". The
// viewer never draws the paths. Each curve is a one-way lane in its drawn
// direction. A point path is a stop point, a parked car, or the helipad.
// See references/site-traffic.md for the convention and the checks.
export const CAR_PATH_KINDS = [
  'City Road', 'Site Road', 'Parking', 'Drop-off', 'EM Self-drive',
  'Ambulance', 'Loading', 'Parked', 'Parked Truck', 'Helipad',
];
export const CAR_LANE_KINDS = [
  'City Road', 'Site Road', 'Parking', 'Drop-off', 'EM Self-drive',
  'Ambulance', 'Loading',
];
export const TRAFFIC = {
  linkToleranceFt: 8,     // a lane end this near a curve links to it
  maxTurnDeg: 100,        // a link that turns more than this is refused
  queueCap: 3,            // at most this many cars wait before one stop
  maxCars: 80,
  minorWeight: 3,         // through traffic pays this per foot on minor roads
  speeds: {               // feet per second, by lane kind
    'City Road': 35, 'Site Road': 20, Parking: 10, 'Drop-off': 12,
    'EM Self-drive': 14, Ambulance: 16, Loading: 10, link: 12, manoeuvre: 6,
  },
  intervals: {            // seconds between spawn tries, by trip kind
    through: 4, 'drop-off': 40, em: 80, parking: 70,
    ambulance: 130, delivery: 100, helicopter: 200,
  },
  dwells: {               // seconds at the stop, by trip kind
    'drop-off': 6, em: 20, ambulance: 25, delivery: 30, helicopter: 30,
  },
  parkingDwell: [90, 240],
};
// Clay colour per trip kind. The page uses these for the box vehicles.
export const TRIP_COLORS = {
  through: '#9a9a96', 'drop-off': '#c9a227', em: '#3a7ca5', parking: '#6b8e5a',
  ambulance: '#f4f4f1', delivery: '#b5651d', helicopter: '#5a5a8e',
  'parked-truck': '#7a6a53',
};
// Real vehicle size in feet [length, width, height]. The CC0 Kenney Car Kit
// models are not in this repository. A page that supplies them scales each
// model per axis to this size (the kit is toy-proportioned). Without models
// the page draws box cars and warns on the console. See site-traffic.md.
export const VEHICLE_SIZES = {
  through: [15, 6, 5], 'drop-off': [15, 6, 5], em: [15, 6, 5],
  parking: [15, 6, 5], ambulance: [20, 8, 9], delivery: [26, 8.5, 11],
  helicopter: [36, 8, 10], 'parked-truck': [26, 8.5, 11],
};
export const KENNEY_HANDOFF = {
  kit: 'Kenney Car Kit (CC0)', bundled: false,
  models: { through: 'sedan', 'drop-off': 'sedan', em: 'suv', parking: 'sedan',
    ambulance: 'ambulance', delivery: 'truck', 'parked-truck': 'truck' },
  rule: 'Scale each model per axis to VEHICLE_SIZES. Merge per model into one instanced mesh. Box cars are the fallback, with a console warning.',
};
// Per-axis scale that takes a supplied model to real size.
export function vehicleModelScale(modelSize, tripKind) {
  const want = VEHICLE_SIZES[tripKind] || VEHICLE_SIZES.through;
  if (!Array.isArray(modelSize) || modelSize.length < 3) return null;
  return want.map((w, i) => (Number.isFinite(modelSize[i]) && modelSize[i] > 0 ? w / modelSize[i] : 1));
}

// The kind in a "...::Car Paths::<kind>" layer path, or in a public
// "Car Path - <kind>" layer name. Returns { kind } for a known kind,
// { unknown } for a Car Paths layer with a kind that is not on the list,
// and null when the layer is not a car path layer at all.
export function parseCarPathLayer(layer) {
  const text = simText(layer);
  if (!text) return null;
  const pub = /^Car Path - (.+)$/.exec(text);
  if (pub) {
    const kind = pub[1].trim();
    return CAR_PATH_KINDS.includes(kind) ? { kind } : { unknown: kind };
  }
  const parts = text.split('::').map(p => p.trim()).filter(Boolean);
  const at = parts.lastIndexOf('Car Paths');
  if (at < 0) return null;
  const kind = parts[at + 1];
  if (!kind) return { unknown: '' };
  return CAR_PATH_KINDS.includes(kind) ? { kind } : { unknown: kind };
}

// The car path kind of one exported path, or null. The kind field wins;
// the layer name is the fallback for hand-written files.
export function carPathKind(path) {
  if (!simIsObject(path)) return null;
  if (CAR_PATH_KINDS.includes(path.kind)) return path.kind;
  const parsed = parseCarPathLayer(path.layer);
  return parsed && parsed.kind ? parsed.kind : null;
}

const tSub = (a, b) => [a[0] - b[0], a[1] - b[1], (a[2] || 0) - (b[2] || 0)];
const tAdd = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, (a[2] || 0) + (b[2] || 0) * k];
const tLen = a => Math.hypot(a[0], a[1], a[2] || 0);
const tUnit = a => { const n = tLen(a) || 1; return [a[0] / n, a[1] / n, (a[2] || 0) / n]; };
const tDot = (a, b) => a[0] * b[0] + a[1] * b[1] + (a[2] || 0) * (b[2] || 0);
const tLeft = d => [-d[1], d[0], 0]; // left of a plan direction

function polylineCum(points) {
  const cum = [0];
  for (let i = 1; i < points.length; i++) cum.push(cum[i - 1] + tLen(tSub(points[i], points[i - 1])));
  return cum;
}
function pointAtS(points, cum, s) {
  const total = cum[cum.length - 1];
  const at = Math.max(0, Math.min(total, s));
  let i = 1;
  while (i < cum.length - 1 && cum[i] < at) i++;
  const seg = cum[i] - cum[i - 1] || 1;
  const f = (at - cum[i - 1]) / seg;
  return {
    point: tAdd(points[i - 1], tSub(points[i], points[i - 1]), f),
    dir: tUnit(tSub(points[i], points[i - 1])),
  };
}
function slicePoints(points, cum, fromS, toS) {
  const out = [pointAtS(points, cum, fromS).point];
  for (let i = 0; i < points.length; i++) {
    if (cum[i] > fromS + 1e-9 && cum[i] < toS - 1e-9) out.push(points[i].slice());
  }
  out.push(pointAtS(points, cum, toS).point);
  return out;
}
// Project a point onto a lane polyline. The stop point lands on the segment,
// not on the nearest vertex.
export function projectOnLane(lane, point) {
  let best = null;
  for (let i = 1; i < lane.points.length; i++) {
    const a = lane.points[i - 1], b = lane.points[i];
    const ab = tSub(b, a);
    const len2 = tDot(ab, ab) || 1;
    const f = Math.max(0, Math.min(1, tDot(tSub(point, a), ab) / len2));
    const proj = tAdd(a, ab, f);
    const dist = tLen(tSub(point, proj));
    if (!best || dist < best.dist) {
      best = { s: lane.cum[i - 1] + Math.sqrt(len2) * f, point: proj, dist, dir: tUnit(ab) };
    }
  }
  return best;
}
// A smooth cubic turn from one lane end onto the next curve.
export function cubicLinkPoints(p0, dir0, p1, dir1, samples = 8) {
  const dist = tLen(tSub(p1, p0));
  if (dist < 0.5) return [p0.slice(), p1.slice()]; // snapped curves: no loop
  const reach = dist * 0.75;
  const c0 = tAdd(p0, dir0, reach), c1 = tAdd(p1, dir1, -reach);
  const out = [];
  for (let i = 0; i <= samples; i++) {
    const t = i / samples, u = 1 - t;
    out.push([0, 1, 2].map(k =>
      u * u * u * p0[k] + 3 * u * u * t * c0[k] + 3 * u * t * t * c1[k] + t * t * t * p1[k]));
  }
  return out;
}
function turnDeg(dirA, dirB) {
  const cos = Math.max(-1, Math.min(1, tDot(tUnit(dirA), tUnit(dirB))));
  return (Math.acos(cos) * 180) / Math.PI;
}

// Fillet drawn corners so a car turns in an arc, not on a point. Endpoints
// and the start and end directions stay as drawn.
function filletLanePoints(points, radius = 14) {
  if (points.length < 3) return points;
  const out = [points[0].slice()];
  for (let i = 1; i < points.length - 1; i++) {
    const prev = points[i - 1], at = points[i], next = points[i + 1];
    const inDir = tUnit(tSub(at, prev)), outDir = tUnit(tSub(next, at));
    if (tDot(inDir, outDir) > 0.999) { out.push(at.slice()); continue; }
    const trim = Math.min(radius, tLen(tSub(at, prev)) / 3, tLen(tSub(next, at)) / 3);
    const a = tAdd(at, inDir, -trim), b = tAdd(at, outDir, trim);
    out.push(a);
    for (let k = 1; k < 6; k++) {
      const f = k / 6, u = 1 - f;
      out.push([0, 1, 2].map(axis =>
        u * u * a[axis] + 2 * u * f * at[axis] + f * f * b[axis]));
    }
    out.push(b);
  }
  out.push(points[points.length - 1].slice());
  return out;
}

// Build the lane network from exported paths. Lanes are the drivable kinds
// with 2 or more points. A link joins a lane end to a curve within the
// tolerance; a link that turns more than the limit is refused, with the
// turn measured on the lanes. Entries have nothing feeding them. Exits
// lead nowhere. Cars appear and leave only at those edges.
export function buildTrafficNetwork(paths, opts) {
  const o = simIsObject(opts) ? opts : {};
  const tol = Number.isFinite(o.linkToleranceFt) ? o.linkToleranceFt : TRAFFIC.linkToleranceFt;
  const maxTurn = Number.isFinite(o.maxTurnDeg) ? o.maxTurnDeg : TRAFFIC.maxTurnDeg;
  const lanes = [], stops = [], stalls = [], helipads = [], parkedTrucks = [];
  for (const path of normalizePaths(paths).paths) {
    const kind = carPathKind(path);
    if (!kind) continue;
    if (CAR_LANE_KINDS.includes(kind) && path.points.length >= 2) {
      const points = filletLanePoints(path.points);
      const cum = polylineCum(points);
      if (cum[cum.length - 1] < 1) continue;
      lanes.push({
        id: path.id !== undefined ? String(path.id) : 'lane-' + lanes.length,
        index: lanes.length, kind, points, cum,
        length: cum[cum.length - 1],
        start: points[0], end: points[points.length - 1],
        startDir: pointAtS(points, cum, 0).dir,
        endDir: pointAtS(points, cum, cum[cum.length - 1]).dir,
      });
    } else if (kind === 'Helipad') {
      helipads.push({ point: path.points[0] });
    } else if (kind === 'Parked' || kind === 'Parked Truck') {
      const heading = Number.isFinite(path.heading) ? path.heading
        : path.points.length >= 2
          ? (Math.atan2(path.points[1][1] - path.points[0][1], path.points[1][0] - path.points[0][0]) * 180) / Math.PI
          : null;
      const rec = { id: path.id !== undefined ? String(path.id) : kind + '-' + stalls.length,
        kind, point: path.points[0], heading, stall: path.stall || null };
      if (kind === 'Parked') stalls.push(rec); else parkedTrucks.push(rec);
    } else if (path.points.length === 1) {
      stops.push({ id: path.id !== undefined ? String(path.id) : 'stop-' + stops.length,
        kind, point: path.points[0] });
    }
  }
  const links = [], refused = [], linkKeys = new Set();
  const addLink = (from, fromS, fromPoint, fromDir, to, atS, toPoint, toDir) => {
    const turn = turnDeg(fromDir, toDir); // measured on the lanes
    if (turn > maxTurn) { refused.push({ from: from.id, to: to.id, turnDeg: turn }); return; }
    const key = [from.id, Math.round(fromS), to.id, Math.round(atS)].join('|');
    if (linkKeys.has(key)) return;
    linkKeys.add(key);
    const points = cubicLinkPoints(fromPoint, fromDir, toPoint, toDir);
    links.push({ from: from.id, fromS, to: to.id, atS, point: toPoint,
      points, length: polylineCum(points).pop(), turnDeg: turn });
  };
  for (const lane of lanes) {
    for (const other of lanes) {
      if (other === lane) continue;
      // A lane that ends on another curve links onto it.
      const endProj = projectOnLane(other, lane.end);
      if (endProj.dist <= tol && endProj.s < other.length - 0.5) {
        addLink(lane, lane.length, lane.end, lane.endDir,
          other, endProj.s, endProj.point, endProj.dir);
      }
      // A lane that starts on another curve is fed by that curve.
      const startProj = projectOnLane(other, lane.start);
      if (startProj.dist <= tol && startProj.s < other.length - 0.5) {
        addLink(other, startProj.s, startProj.point, startProj.dir,
          lane, 0, lane.start, lane.startDir);
      }
    }
  }
  // An entry has nothing feeding its start. An exit leads nowhere at its end.
  const entries = lanes.filter(l =>
    !links.some(link => link.to === l.id && link.atS < 1)).map(l => l.id);
  const exits = lanes.filter(l =>
    !links.some(link => link.from === l.id && link.fromS > l.length - 1)).map(l => l.id);
  // A stop point projects onto the nearest lane of its own kind. The
  // fallback is the nearest lane of any kind.
  for (const stop of stops) {
    let best = null;
    for (const lane of lanes) {
      const proj = projectOnLane(lane, stop.point);
      const score = proj.dist + (lane.kind === stop.kind ? 0 : 10000);
      if (!best || score < best.score) best = { score, lane, proj };
    }
    if (best) {
      stop.laneId = best.lane.id; stop.s = best.proj.s;
      stop.projPoint = best.proj.point; stop.dir = best.proj.dir;
    }
  }
  for (const stall of stalls) {
    let best = null;
    for (const lane of lanes) {
      if (lane.kind !== 'Parking') continue;
      const proj = projectOnLane(lane, stall.point);
      if (!best || proj.dist < best.proj.dist) best = { lane, proj };
    }
    if (best) {
      stall.laneId = best.lane.id; stall.s = best.proj.s;
      stall.projPoint = best.proj.point; stall.aisleDir = best.proj.dir;
      if (stall.heading === null) {
        const side = Math.sign(tDot(tSub(stall.point, best.proj.point), tLeft(best.proj.dir))) || 1;
        const nose = tAdd([0, 0, 0], tLeft(best.proj.dir), -side);
        stall.heading = (Math.atan2(nose[1], nose[0]) * 180) / Math.PI;
      }
    }
  }
  return { lanes, links, refused, entries, exits, stops, stalls, helipads, parkedTrucks,
    laneById: Object.fromEntries(lanes.map(l => [l.id, l])) };
}

function laneWeight(kind, tripKind, minorWeight) {
  if (kind === 'City Road') return 1;
  if (kind === 'Site Road') return minorWeight;
  const own = { 'drop-off': 'Drop-off', em: 'EM Self-drive', ambulance: 'Ambulance',
    delivery: 'Loading', parking: 'Parking' }[tripKind];
  return kind === own ? 1.2 : 8; // other special lanes are not shortcuts
}
// Shortest route over the network. from and to are { laneId, s }; to can
// also be { exit: true } for the nearest network exit. Minor roads carry
// a weight, so through traffic prefers the main road.
export function findTrafficRoute(network, from, to, opts) {
  const o = simIsObject(opts) ? opts : {};
  const minorWeight = Number.isFinite(o.minorWeight) ? o.minorWeight : TRAFFIC.minorWeight;
  const splits = new Map();
  const addSplit = (laneId, s) => {
    if (!splits.has(laneId)) splits.set(laneId, new Set());
    splits.get(laneId).add(Math.round(s * 100) / 100);
  };
  for (const lane of network.lanes) { addSplit(lane.id, 0); addSplit(lane.id, lane.length); }
  for (const link of network.links) { addSplit(link.to, link.atS); addSplit(link.from, link.fromS); }
  addSplit(from.laneId, from.s);
  if (to.laneId) addSplit(to.laneId, to.s);
  const key = (laneId, s) => laneId + '@' + (Math.round(s * 100) / 100);
  const edges = new Map();
  const addEdge = (a, b, cost, seg) => {
    if (!edges.has(a)) edges.set(a, []);
    edges.get(a).push({ to: b, cost, seg });
  };
  for (const lane of network.lanes) {
    const ss = [...splits.get(lane.id)].sort((a, b) => a - b);
    for (let i = 1; i < ss.length; i++) {
      const len = ss[i] - ss[i - 1];
      if (len < 1e-6) continue;
      addEdge(key(lane.id, ss[i - 1]), key(lane.id, ss[i]),
        len * laneWeight(lane.kind, o.tripKind, minorWeight),
        { type: 'lane', laneId: lane.id, kind: lane.kind, fromS: ss[i - 1], toS: ss[i],
          points: slicePoints(lane.points, lane.cum, ss[i - 1], ss[i]), length: len });
    }
  }
  for (const link of network.links) {
    addEdge(key(link.from, link.fromS), key(link.to, link.atS),
      Math.max(link.length, 1) * 1.2,
      { type: 'link', laneId: link.from, kind: 'link', fromS: link.fromS,
        toS: link.atS, points: link.points, length: Math.max(link.length, 0.01) });
  }
  const start = key(from.laneId, from.s);
  const goals = new Set(to.exit
    ? network.exits.map(id => key(id, network.laneById[id].length))
    : [key(to.laneId, to.s)]);
  if (goals.has(start)) return { segments: [], length: 0, cost: 0 };
  const dist = new Map([[start, 0]]), prev = new Map(), done = new Set();
  for (;;) {
    let node = null, best = Infinity;
    for (const [n, d] of dist) if (!done.has(n) && d < best) { best = d; node = n; }
    if (node === null) return null;
    if (goals.has(node)) {
      const segments = [];
      for (let n = node; prev.has(n); n = prev.get(n).from) segments.unshift(prev.get(n).seg);
      return { segments, length: segments.reduce((a, s) => a + s.length, 0), cost: best,
        endLaneId: node.slice(0, node.lastIndexOf('@')) };
    }
    done.add(node);
    for (const edge of edges.get(node) || []) {
      const d = best + edge.cost;
      if (d < (dist.get(edge.to) ?? Infinity)) {
        dist.set(edge.to, d);
        prev.set(edge.to, { from: node, seg: edge.seg });
      }
    }
  }
}

// ---- Stall rows from site geometry (issue #318, point 6) ----
// Least squares spine through trace points (total least squares in plan).
export function leastSquaresSpine(points) {
  const n = points.length;
  const cx = points.reduce((a, p) => a + p[0], 0) / n;
  const cy = points.reduce((a, p) => a + p[1], 0) / n;
  let sxx = 0, syy = 0, sxy = 0;
  for (const p of points) {
    const dx = p[0] - cx, dy = p[1] - cy;
    sxx += dx * dx; syy += dy * dy; sxy += dx * dy;
  }
  const theta = 0.5 * Math.atan2(2 * sxy, sxx - syy);
  let dir = [Math.cos(theta), Math.sin(theta), 0];
  const along = tDot(tSub(points[n - 1], points[0]), dir);
  if (along < 0) dir = tAdd([0, 0, 0], dir, -1);
  return { center: [cx, cy, points[0][2] || 0], dir };
}
function pointInPolygon(point, polygon) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i], b = polygon[j];
    if ((a[1] > point[1]) !== (b[1] > point[1]) &&
        point[0] < ((b[0] - a[0]) * (point[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}
function segmentsCross(a, b, c, d) {
  const r = tSub(b, a), s = tSub(d, c);
  const den = r[0] * s[1] - r[1] * s[0];
  if (Math.abs(den) < 1e-12) return false;
  const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den;
  const u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
  return t > 0 && t < 1 && u > 0 && u < 1;
}
// Trace stall rows along walks and islands. Each trace is { points, width,
// side }: the walk centre line, its measured width, and the side the stalls
// sit on (1 is left of the drawn direction, -1 is right). The spine is the
// least squares line through the trace points, offset by half the walk
// width plus half a car. Only stalls fully on pavement and off sidewalks
// stay. Pavement and sidewalks are plan polygons; either can be empty.
export function generateStallRows(input) {
  const o = simIsObject(input) ? input : {};
  const traces = o.traces || o.walks || o.islands || [];
  const pavement = o.pavement || [], sidewalks = o.sidewalks || [];
  const stallWidth = o.stallWidth || 9, stallDepth = o.stallDepth || 18;
  const carWidth = o.carWidth || 6, parallel = o.orientation === 'parallel';
  const stalls = [];
  for (const trace of traces) {
    if (!trace.points || trace.points.length < 2) continue;
    const spine = leastSquaresSpine(trace.points);
    const side = trace.side === -1 ? -1 : 1;
    const normal = tAdd([0, 0, 0], tLeft(spine.dir), side);
    const offset = (trace.width || 6) / 2 + (parallel ? carWidth : stallDepth) / 2;
    const along = trace.points.map(p => tDot(tSub(p, spine.center), spine.dir));
    const lo = Math.min(...along), hi = Math.max(...along);
    const step = parallel ? stallDepth + 4 : stallWidth;
    for (let s = lo + step / 2; s + step / 2 <= hi + 1e-9; s += step) {
      const center = tAdd(tAdd(spine.center, spine.dir, s), normal, offset);
      const halfAlong = (parallel ? stallDepth : stallWidth) / 2;
      const halfAcross = (parallel ? carWidth + 2 : stallDepth) / 2;
      const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) =>
        tAdd(tAdd(center, spine.dir, a * halfAlong), normal, b * halfAcross));
      if (pavement.length &&
          !corners.every(c => pavement.some(poly => pointInPolygon(c, poly)))) continue;
      const onSidewalk = sidewalks.some(poly =>
        corners.some(c => pointInPolygon(c, poly)) || pointInPolygon(center, poly) ||
        corners.some((c, i) => poly.some((p, j) =>
          segmentsCross(c, corners[(i + 1) % 4], p, poly[(j + 1) % poly.length]))));
      if (onSidewalk) continue;
      const nose = parallel ? spine.dir : tAdd([0, 0, 0], normal, -1);
      stalls.push({ center, corners, heading: (Math.atan2(nose[1], nose[0]) * 180) / Math.PI });
    }
  }
  return stalls;
}
// Companion output in exporter shape. The designer Imports the companion
// file once; Rhino merges layers by full path. Nothing rewrites their file.
export function stallCompanionPaths(stalls, layerPath) {
  return (stalls || []).map((stall, i) => ({
    id: 'stall-' + i, kind: 'Parked',
    layer: layerPath || 'Car Path - Parked',
    points: [stall.center], heading: stall.heading, stall: stall.corners,
  }));
}

// ---- The traffic simulation ----
// One leg is one polyline a car drives, forward or in reverse, with an
// optional dwell at its end. Manoeuvres are short scripted legs.
function arcPoints(p0, dir0, p1, dir1, samples = 10) {
  return cubicLinkPoints(p0, dir0, p1, dir1, samples);
}
export function trafficConfig(data, overrides) {
  const fromFile = simIsObject(data) && simIsObject(data.simulation) &&
    simIsObject(data.simulation.traffic) ? data.simulation.traffic : {};
  const cfg = Object.assign({}, fromFile, simIsObject(overrides) ? overrides : {});
  const num = (v, d) => (Number.isFinite(v) && v > 0 ? v : d);
  return {
    enabled: cfg.enabled !== false,
    maxCars: Math.floor(num(cfg.maxCars, TRAFFIC.maxCars)),
    queueCap: Math.floor(num(cfg.queueCap, TRAFFIC.queueCap)),
    linkToleranceFt: num(cfg.linkToleranceFt, TRAFFIC.linkToleranceFt),
    maxTurnDeg: num(cfg.maxTurnDeg, TRAFFIC.maxTurnDeg),
    minorWeight: num(cfg.minorWeight, TRAFFIC.minorWeight),
    intervals: Object.assign({}, TRAFFIC.intervals, simIsObject(cfg.intervals) ? cfg.intervals : {}),
    dwells: Object.assign({}, TRAFFIC.dwells, simIsObject(cfg.dwells) ? cfg.dwells : {}),
    speeds: Object.assign({}, TRAFFIC.speeds, simIsObject(cfg.speeds) ? cfg.speeds : {}),
    parkingDwell: Array.isArray(cfg.parkingDwell) ? cfg.parkingDwell : TRAFFIC.parkingDwell,
    models: simIsObject(cfg.models) ? cfg.models : null,
  };
}

export function createTrafficSim(opts) {
  const o = simIsObject(opts) ? opts : {};
  const data = simIsObject(o.data) ? o.data : null;
  const cfg = trafficConfig(data, o.config);
  const paths = o.paths || (data ? normalizePaths(data).paths : []);
  const network = buildTrafficNetwork(paths, cfg);
  const seed = o.seed === undefined ? 1 : o.seed;
  let rng = o.rng || createSeededRng(seed);
  let stats = createSimStats({ seed });
  const sim = {
    network, config: cfg, stats, time: 0, cars: [], heli: null,
    enabled: cfg.enabled && network.lanes.length > 0,
    nextSpawn: {}, nextId: 1, occupiedStalls: new Set(),
    badExits: 0, exits: 0, maxStuck: 0, maxQueue: 0, badHeadingSteps: 0, badHeadingSamples: [],
    carSeconds: { main: 0, minor: 0, other: 0 },
  };
  const speedOf = kind => cfg.speeds[kind] || cfg.speeds['Site Road'];
  const legOf = (seg, extra) => Object.assign({
    points: seg.points, cum: polylineCum(seg.points), length: seg.length,
    kind: seg.kind, laneId: seg.type === 'lane' ? seg.laneId : null,
    laneFromS: seg.type === 'lane' ? seg.fromS : null,
    speed: speedOf(seg.kind), reverse: false, dwellAfter: 0, flashing: false,
  }, extra || {});
  const routeLegs = (route, extra) => route.segments.map(seg => legOf(seg, extra));
  const manoeuvreLeg = (points, extra) => Object.assign({
    points, cum: polylineCum(points), length: polylineCum(points).pop(),
    kind: 'manoeuvre', laneId: null, laneFromS: null,
    speed: speedOf('manoeuvre'), reverse: false, dwellAfter: 0, flashing: false,
  }, extra || {});

  function entryRouteTo(to, tripKind) {
    const entries = network.entries.slice();
    for (let i = entries.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [entries[i], entries[j]] = [entries[j], entries[i]];
    }
    for (const entryId of entries) {
      const route = findTrafficRoute(network, { laneId: entryId, s: 0 }, to,
        { tripKind, minorWeight: cfg.minorWeight });
      if (route && route.length > 1) return route;
    }
    return null;
  }
  function exitRouteFrom(from, tripKind) {
    return findTrafficRoute(network, from, { exit: true },
      { tripKind, minorWeight: cfg.minorWeight });
  }
  function spawn(tripKind, legs, extra) {
    if (!legs.length || sim.cars.length >= cfg.maxCars) return null;
    // A car appears only at a network edge, and only into a clear gap.
    const first = legs[0];
    if (first.laneId && network.entries.includes(first.laneId) && first.laneFromS === 0) {
      const blocked = sim.cars.some(c => c.laneId === first.laneId && c.laneS < 32);
      if (blocked) return null;
    }
    const car = Object.assign({
      id: sim.nextId++, trip: tripKind, legs, legIndex: 0, s: 0, speed: 0,
      state: 'driving', dwellT: 0, flashing: false, stopId: null, stallId: null,
      pos: legs[0].points[0].slice(), heading: [1, 0, 0], laneId: null, laneS: 0,
      laneKind: null, stuckT: 0, dwellDone: false,
    }, extra || {});
    placeCar(car);
    sim.cars.push(car);
    recordSimEvent(stats, { kind: 'spawn', group: tripKind });
    return car;
  }
  function placeCar(car) {
    const leg = car.legs[car.legIndex];
    if (!leg) return;
    const at = pointAtS(leg.points, leg.cum, car.s);
    car.pos = at.point;
    if (leg.length > 0.01) {
      // Heading reads the chord a car length ahead and behind, so a sharp
      // drawn corner turns the car instead of snapping it sideways.
      const ahead = pointAtS(leg.points, leg.cum, car.s + 3).point;
      const behind = pointAtS(leg.points, leg.cum, car.s - 3).point;
      const chord = tSub(ahead, behind);
      const dir = tLen(chord) > 0.01 ? tUnit(chord) : at.dir;
      car.heading = leg.reverse ? tAdd([0, 0, 0], dir, -1) : dir;
    }
    car.laneId = leg.laneId;
    car.laneS = leg.laneId ? leg.laneFromS + car.s : 0;
    car.laneKind = leg.kind;
    car.flashing = car.state === 'dwell' && leg.flashing;
  }
  function assignedTo(stopId) {
    return sim.cars.filter(c => c.stopId === stopId && !c.dwellDone).length;
  }
  function trySpawn(tripKind) {
    if (tripKind === 'through') {
      const route = entryRouteTo({ exit: true }, tripKind);
      if (route && route.length > 60) return spawn(tripKind, routeLegs(route));
      return null;
    }
    if (tripKind === 'parking') {
      const free = network.stalls.filter(s => s.laneId && !sim.occupiedStalls.has(s.id));
      if (!free.length) return null;
      const stall = rng.pick(free);
      const aisle = { laneId: stall.laneId, s: stall.s };
      const inRoute = entryRouteTo(aisle, tripKind);
      const outRoute = exitRouteFrom(aisle, tripKind);
      if (!inRoute || !outRoute) return null;
      const nose = [Math.cos((stall.heading * Math.PI) / 180),
        Math.sin((stall.heading * Math.PI) / 180), 0];
      const pullIn = manoeuvreLeg(arcPoints(stall.projPoint, stall.aisleDir, stall.point, nose));
      pullIn.dwellAfter = rng.range(cfg.parkingDwell[0], cfg.parkingDwell[1]);
      pullIn.parked = true;
      const backOut = manoeuvreLeg(
        arcPoints(stall.point, tAdd([0, 0, 0], nose, -1), stall.projPoint, stall.aisleDir),
        { reverse: true });
      const car = spawn(tripKind,
        [...routeLegs(inRoute), pullIn, backOut, ...routeLegs(outRoute)],
        { stallId: stall.id });
      if (car) sim.occupiedStalls.add(stall.id);
      return car;
    }
    const stopKind = { 'drop-off': 'Drop-off', em: 'EM Self-drive',
      ambulance: 'Ambulance', delivery: 'Loading' }[tripKind];
    const stops = network.stops.filter(s => s.kind === stopKind && s.laneId &&
      assignedTo(s.id) < cfg.queueCap); // the queue cap gates the spawn
    if (!stops.length) return null;
    const stop = rng.pick(stops);
    const at = { laneId: stop.laneId, s: stop.s };
    const inRoute = entryRouteTo(at, tripKind);
    if (!inRoute) return null;
    const lane = network.laneById[stop.laneId];
    // Resume ahead of the stop, but before the next drawn corner.
    const nextVertex = lane.cum.find(c => c > stop.s + 8);
    const resumeS = Math.min(lane.length, stop.s + 25,
      nextVertex === undefined ? lane.length : Math.max(stop.s + 8, nextVertex - 2));
    const outRoute = exitRouteFrom({ laneId: stop.laneId, s: resumeS }, tripKind);
    const plainOut = exitRouteFrom(at, tripKind);
    if (!plainOut) return null;
    const legs = routeLegs(inRoute);
    const last = legs[legs.length - 1];
    if (tripKind === 'ambulance') {
      // Drive in, back into the bay, wait with flashing lights, drive out
      // onto the exit curve.
      const side = tLeft(stop.dir);
      const bay = tAdd(tAdd(stop.projPoint, side, 14), stop.dir, -6);
      const backIn = manoeuvreLeg(
        arcPoints(stop.projPoint, tAdd([0, 0, 0], stop.dir, -1), bay,
          tAdd([0, 0, 0], stop.dir, -1)), { reverse: true });
      backIn.dwellAfter = cfg.dwells.ambulance;
      backIn.flashing = true;
      const driveOut = manoeuvreLeg(arcPoints(bay, stop.dir,
        pointAtS(lane.points, lane.cum, resumeS).point, stop.dir));
      legs.push(backIn, driveOut, ...routeLegs(outRoute || plainOut));
    } else if (tripKind === 'delivery') {
      // Unload at the dock, back out in a swing, leave.
      last.dwellAfter = cfg.dwells.delivery;
      const side = tLeft(stop.dir);
      const swing = tAdd(tAdd(stop.projPoint, side, 16), stop.dir, -22);
      const backOut = manoeuvreLeg(
        arcPoints(stop.projPoint, tAdd([0, 0, 0], stop.dir, -1), swing,
          tAdd([0, 0, 0], stop.dir, -1)), { reverse: true });
      const driveOut = manoeuvreLeg(arcPoints(swing, stop.dir,
        pointAtS(lane.points, lane.cum, resumeS).point, stop.dir));
      legs.push(backOut, driveOut, ...routeLegs(outRoute || plainOut));
    } else {
      last.dwellAfter = cfg.dwells[tripKind] || 10;
      legs.push(...routeLegs(plainOut));
    }
    return spawn(tripKind, legs, { stopId: stop.id });
  }
  function spawnParked() {
    // Some stalls start full. Those cars back out into the aisle and leave.
    network.stalls.forEach((stall, i) => {
      if (!stall.laneId || i % 2 === 1) return;
      const outRoute = exitRouteFrom({ laneId: stall.laneId, s: stall.s }, 'parking');
      if (!outRoute) return;
      const nose = [Math.cos((stall.heading * Math.PI) / 180),
        Math.sin((stall.heading * Math.PI) / 180), 0];
      const wait = manoeuvreLeg([stall.point, stall.point]);
      wait.dwellAfter = 45 + i * 40;
      wait.parked = true;
      const backOut = manoeuvreLeg(
        arcPoints(stall.point, tAdd([0, 0, 0], nose, -1), stall.projPoint, stall.aisleDir),
        { reverse: true });
      const car = spawn('parking', [wait, backOut, ...routeLegs(outRoute)],
        { stallId: stall.id, parkedStart: true, heading: nose });
      if (car) {
        car.state = 'dwell';
        car.dwellT = wait.dwellAfter;
        car.dwellDone = false;
        sim.occupiedStalls.add(stall.id);
      }
    });
  }
  function reset() {
    if (!o.rng) rng = createSeededRng(seed);
    stats = createSimStats({ seed });
    sim.stats = stats;
    sim.time = 0; sim.cars = []; sim.heli = null; sim.nextId = 1;
    sim.occupiedStalls = new Set();
    sim.badExits = 0; sim.exits = 0; sim.maxStuck = 0; sim.maxQueue = 0;
    sim.badHeadingSteps = 0; sim.badHeadingSamples = [];
    sim.carSeconds = { main: 0, minor: 0, other: 0 };
    sim.nextSpawn = { through: 0, 'drop-off': 12, em: 30, parking: 20,
      ambulance: 40, delivery: 55, helicopter: 15 };
    spawnParked();
  }
  sim.reset = reset;

  function stepCar(car, dt) {
    const leg = car.legs[car.legIndex];
    if (!leg) { car.state = 'done'; return; }
    if (car.state === 'dwell') {
      car.speed = 0;
      car.dwellT -= dt;
      placeCar(car);
      if (car.dwellT <= 0) {
        car.dwellDone = true;
        car.legIndex++;
        car.s = 0;
        car.state = car.legIndex < car.legs.length ? 'driving' : 'done';
        if (car.state === 'driving') placeCar(car);
      }
      return;
    }
    // Car following is per lane. Merges do not yield.
    let target = leg.speed;
    if (leg.laneId) {
      let gap = Infinity;
      for (const other of sim.cars) {
        if (other === car || other.laneId !== leg.laneId) continue;
        const d = other.laneS - car.laneS;
        if (d > 0 && d < gap) gap = d;
      }
      if (gap < 42) target = Math.min(target, Math.max(0, (gap - 20) * 0.9));
    }
    const accel = target > car.speed ? 9 : 22;
    car.speed += Math.max(-accel * dt, Math.min(accel * dt, target - car.speed));
    if (car.speed < 0.05 && target < 0.05) car.speed = 0;
    const before = car.pos.slice();
    car.s += car.speed * dt;
    if (car.s >= leg.length) {
      car.s = leg.length;
      placeCar(car);
      if (leg.dwellAfter > 0) {
        car.state = 'dwell';
        car.dwellT = leg.dwellAfter;
        car.speed = 0;
        recordSimEvent(stats, { kind: 'dwell', group: car.trip, wait: leg.dwellAfter });
      } else {
        car.legIndex++;
        car.s = 0;
        if (car.legIndex >= car.legs.length) car.state = 'done';
        else placeCar(car);
      }
    } else {
      placeCar(car);
    }
    const moved = tSub(car.pos, before);
    if (tLen(moved) > 0.01) {
      const dot = Math.abs(tDot(tUnit(moved), car.heading));
      if (dot < 0.7) {
        sim.badHeadingSteps++;
        if (sim.badHeadingSamples.length < 10) {
          sim.badHeadingSamples.push({ trip: car.trip, kind: leg.kind,
            reverse: leg.reverse, dot: Math.round(dot * 100) / 100,
            pos: car.pos.map(v => Math.round(v)) });
        }
      }
    }
    if (car.speed < 0.5 && car.state === 'driving') {
      car.stuckT += dt;
      if (car.stuckT > sim.maxStuck) sim.maxStuck = car.stuckT;
    } else {
      car.stuckT = 0;
    }
    const group = leg.kind === 'City Road' ? 'main'
      : leg.kind === 'Site Road' ? 'minor' : 'other';
    sim.carSeconds[group] += dt;
  }
  function stepHeli(dt) {
    const pad = network.helipads[0];
    if (!pad) return;
    if (!sim.heli) {
      if (sim.time < sim.nextSpawn.helicopter) return;
      sim.heli = { trip: 'helicopter', phase: 'in', t: 0,
        from: tAdd(pad.point, [-320, -220, 190]), pad: pad.point,
        pos: tAdd(pad.point, [-320, -220, 190]), heading: [1, 0, 0], flashing: false };
      recordSimEvent(stats, { kind: 'spawn', group: 'helicopter' });
    }
    const heli = sim.heli;
    heli.t += dt;
    const fly = 22;
    if (heli.phase === 'in' || heli.phase === 'out') {
      const f = Math.min(1, heli.t / fly);
      const ease = f * f * (3 - 2 * f);
      const a = heli.phase === 'in' ? heli.from : heli.pad;
      const b = heli.phase === 'in' ? heli.pad : heli.from;
      heli.pos = tAdd(a, tSub(b, a), ease);
      heli.pos[2] = a[2] + (b[2] - a[2]) * ease + Math.sin(f * Math.PI) * 25;
      if (f >= 1) {
        heli.t = 0;
        heli.phase = heli.phase === 'in' ? 'wait' : 'gone';
        if (heli.phase === 'gone') {
          sim.heli = null;
          sim.nextSpawn.helicopter = sim.time + cfg.intervals.helicopter;
          recordSimEvent(stats, { kind: 'exit', group: 'helicopter' });
        }
      }
    } else if (heli.phase === 'wait') {
      heli.pos = heli.pad.slice();
      if (heli.t >= cfg.dwells.helicopter) { heli.phase = 'out'; heli.t = 0; }
    }
  }
  sim.step = dt => {
    if (!sim.enabled || !Number.isFinite(dt) || dt <= 0) return;
    sim.time += dt;
    for (const tripKind of Object.keys(cfg.intervals)) {
      if (tripKind === 'helicopter') continue;
      if (sim.time >= (sim.nextSpawn[tripKind] ?? 0)) {
        const car = trySpawn(tripKind);
        sim.nextSpawn[tripKind] = sim.time +
          (car ? cfg.intervals[tripKind] * rng.range(0.75, 1.25) : 3);
      }
    }
    stepHeli(dt);
    for (const car of sim.cars.slice()) stepCar(car, dt);
    for (const stop of network.stops) {
      const queued = sim.cars.filter(c => c.stopId === stop.id && !c.dwellDone &&
        c.state === 'driving' && c.speed < 1).length;
      if (queued > sim.maxQueue) sim.maxQueue = queued;
    }
    sim.cars = sim.cars.filter(car => {
      if (car.state !== 'done') return true;
      const lastLeg = car.legs[car.legs.length - 1];
      const atExit = lastLeg.laneId && network.exits.includes(lastLeg.laneId);
      const atAisle = lastLeg.kind === 'Parking';
      if (atExit || atAisle) sim.exits++; else sim.badExits++;
      if (car.stallId) sim.occupiedStalls.delete(car.stallId);
      recordSimEvent(stats, { kind: 'exit', group: car.trip });
      return false;
    });
  };
  // The five headless checks, each with a number, in am-sim-stats/1 shape.
  sim.checks = () => {
    addSimCheck(stats, { id: 'exits-only', label: 'Cars leave only at network exits or lot aisles',
      pass: sim.badExits === 0, value: sim.badExits, limit: 0, unit: 'cars' });
    addSimCheck(stats, { id: 'no-stuck', label: 'No car stuck for more than 30 s',
      pass: sim.maxStuck <= 30, value: Math.round(sim.maxStuck * 10) / 10, limit: 30, unit: 's' });
    addSimCheck(stats, { id: 'queue-bounded', label: 'Stop queues stay bounded',
      pass: sim.maxQueue <= cfg.queueCap, value: sim.maxQueue, limit: cfg.queueCap, unit: 'cars' });
    addSimCheck(stats, { id: 'main-road', label: 'Main road carries more car-seconds than minor roads',
      pass: sim.carSeconds.main > sim.carSeconds.minor,
      value: Math.round(sim.carSeconds.main), limit: Math.round(sim.carSeconds.minor),
      unit: 'car-s' });
    addSimCheck(stats, { id: 'heading', label: 'Heading faces or backs along movement',
      pass: sim.badHeadingSteps === 0, value: sim.badHeadingSteps, limit: 0, unit: 'steps' });
    return stats.checks.map(c => Object.assign({}, c));
  };
  sim.get = () => ({
    enabled: sim.enabled, time: sim.time,
    lanes: network.lanes.length, links: network.links.length,
    entries: network.entries, exits: network.exits,
    cars: sim.cars.map(car => ({
      id: car.id, trip: car.trip, pos: car.pos.slice(),
      headingDeg: (Math.atan2(car.heading[1], car.heading[0]) * 180) / Math.PI,
      speed: car.speed, state: car.state, flashing: car.flashing,
      laneKind: car.laneKind,
    })),
    helicopter: sim.heli ? { pos: sim.heli.pos.slice(), phase: sim.heli.phase } : null,
    parkedTrucks: network.parkedTrucks.map(t => ({ pos: t.point.slice(), heading: t.heading })),
    carSeconds: Object.assign({}, sim.carSeconds),
    checks: sim.checks(),
    stats: simStatsSnapshot(stats, { time: sim.time, steps: null }),
  });
  reset();
  return sim;
}

// ---- Foot traffic (issue #321) ----
// People walk on the walkable plan surfaces (corridor, lobby, passage).
// No path is drawn. The grid, the doors, the role rulebooks, the operating
// plan, the dispatch, the heat map data and the efficiency card are pure
// data here. The page draws people through __bim.walkthrough.setPeople,
// calls through setCalls, and paints heat inside the floor shader.
// See references/foot-traffic.md for the contract and the limits.
export const FOOT_TRAFFIC = {
  cellSize: 2,          // walkable grid cell, in feet
  erodeCells: 1,        // keep people one cell off the walls
  doorProbeFt: 3,       // a room edge faces the corridor 3 ft out
  clockRate: 10,        // schedule and dwell run 10x; walking is real speed
  substep: 0.1,         // real seconds per movement step
  avoidFanFt: 14,       // avoidance search zone reach
  avoidPredictSec: 3,   // neighbours are predicted this far ahead
  avoidHeadings: 11,    // headings tried in the fan
  heatPercentile: 0.98, // heat colour scale cap
  maxWalkers: 150,      // verified pilot scale; more is not verified
};

// The operating plan. Every number a client team can change lives here,
// with its source. A page overrides any part: objects merge, arrays
// replace. The rulebook text is generated from these same numbers.
export const DEFAULT_SIM = {
  label: 'Hospital bed floor (default plan)',
  preset: 'hospital',
  enabled: true,
  startHour: 7,               // day shift start; handover and bedside report
  clockRate: FOOT_TRAFFIC.clockRate,
  cellSize: FOOT_TRAFFIC.cellSize,
  occupancy: 0.87,            // about 87% on academic units (issue #321)
  stations: null,             // null: one care team per 30 rooms; or points [[x, y], ...]
  stationRoomsPerTeam: 30,
  staffing: {
    roomsPerNurseDay: 5,      // RN ratio 1:5, California Title 22 (medical-surgical)
    roomsPerNurseNight: 6,    // leaner night roster in the pilot plan
    patientsPerDoctor: 13,    // about 13 patients per hospitalist (Tipping 2010)
    // Head counts by hour as [from, to, count] ranges. Nurses and doctors
    // come from the ratios above unless a range list is given here.
    counts: {
      nurse: null,
      doctor: null,
      visitor: [[0, 10, 0], [10, 13, 8], [13, 17, 14], [17, 20, 10], [20, 24, 0]],
      support: [[0, 6, 2], [6, 14, 6], [14, 22, 5], [22, 24, 2]],
      wheelchair: [[0, 24, 1]],
    },
  },
  calls: {
    perPatientDay: 6.43,      // call lights per patient-day (Tzeng 2012)
    answerMinutes: [4, 8],    // time in the room on a call
  },
  alarms: {
    monitoredShare: 0.40,     // about 40% of beds are monitored
    proneShare: 0.25,         // 25% of monitored beds give 71% of alarms
    proneAlarmShare: 0.71,
    perMonitoredBedDay: 6.4,  // pilot rate: 24 alarms in 2.5 h on 89 beds
    answerMinutes: [2, 5],
  },
  tasks: {
    handoverMinutes: 15,
    bedsideReportMinutes: 3,
    medHours: [9, 13, 17, 21],
    medWindowMinutes: 60,     // CMS window: scheduled time +/- 1 h
    medMinutesPerRoom: 3,
    roundingDayMinutes: 60,   // hourly rounding by day
    roundingNightMinutes: 120, // 2-hourly at night
    roundingMinutesPerRoom: 2,
    chartingMinutes: [10, 20], // Hendrich 2008: 38.6% of time at the station
    breakMinutes: 30,
    doctorVisitMinutes: [6, 12],
    visitorMinutes: [30, 60],
    supportVisitMinutes: [15, 30], // therapists, RT, case managers
    supportRoomsPerRound: [4, 6],  // toward 5.5 room entries per patient-hour
    trayHours: [7.5, 12, 17.5],
    labHour: 5.5,
    cleanMinutes: [15, 25],   // room-clean minutes in the pilot plan
    terminalCleanMinutes: [40, 45], // after a discharge, before admission
    restockMinutes: [10, 20],
    patientWalkMinutes: [10, 20],
  },
  throughput: {
    dischargesPerDay: 13,     // about 13 a day on an 89-bed floor
    dischargeBeds: 89,
    dischargeWindow: [13 + 41 / 60, 17 + 46 / 60], // 75% between 13:41 and 17:46
    dischargeWindowShare: 0.75, // median discharge 15:50
    admissionWindow: [17, 22],  // evening ED admissions
    wheelchairConcurrent: 1,  // 1 trip at a time gives about 2.4 discharges/h
    wheelchairTripMinutes: [10, 20],
    imagingTripsPerDay: 8,
  },
  elevator: {
    groupSize: [2, 5],        // arrivals step out in groups of 2-5, one car at a time
    departureWaitSec: [15, 55], // hospital design wait about 35 s (MIL-HDBK-1191)
    arrivalCarMinutes: [2, 5],
  },
  benchmark: {
    nurseMiles12h: [3.0, 4.2], // Hendrich 2008: about 3 mi per 10 h
  },
  speeds: { // feet per second, real walking speed
    nurse: 4.2, doctor: 4.0, visitor: 3.5, patient: 2.2, support: 4.0, wheelchair: 3.0,
  },
};

// Preset shapes. The engine is generic: a preset names its roles, one
// primary role (the call responder), a default operating plan in the
// same config shape, and one agenda list per role. Hospital numbers
// carry researched sources in DEFAULT_SIM. Office, school, lab and
// transit numbers are experience defaults: plain starting points a
// client team edits in the plan panel, not cited research. Each
// preset says so in its sources list, and the rulebook repeats it.
export const FOOT_TRAFFIC_PRESETS = {
  hospital: { id: 'hospital', label: 'Hospital bed floor',
    roles: ['nurse', 'doctor', 'visitor', 'patient', 'support', 'wheelchair'],
    primaryRole: 'nurse', plan: null, agenda: null,
    sources: ['researched defaults in DEFAULT_SIM (see references)'] },
  office: { id: 'office', label: 'Office floor',
    roles: ['worker', 'visitor', 'support'], primaryRole: 'worker',
    sources: ['experience-default: counts, ratios and task minutes'],
    plan: { label: 'Office floor (default plan)', preset: 'office',
      startHour: 8, occupancy: 0.8, stationRoomsPerTeam: 12,
      staffing: { roomsPerNurseDay: 1, roomsPerNurseNight: 12,
        counts: { nurse: null, doctor: null, wheelchair: null,
          visitor: [[0, 9, 0], [9, 12, 4], [12, 14, 6], [14, 17, 4], [17, 24, 0]],
          support: [[0, 7, 2], [7, 18, 3], [18, 22, 4], [22, 24, 1]] } },
      calls: { perPatientDay: 1.5, answerMinutes: [5, 15] },
      speeds: { worker: 4.0, visitor: 3.5, support: 3.8 } },
    agenda: {
      worker: [
        { place: 'station', purpose: 'focus work', minutes: [45, 90], rule: 'O1' },
        { place: 'room', purpose: 'meeting', minutes: [25, 50], rule: 'O1' },
        { place: 'lobby', purpose: 'coffee break', minutes: [5, 10], rule: 'O2' },
        { place: 'room', purpose: 'meeting', minutes: [25, 50], rule: 'O1' },
        { place: 'station', purpose: 'focus work', minutes: [45, 90], rule: 'O1' }],
      visitor: [
        { place: 'room', purpose: 'meeting', minutes: [30, 60], rule: 'O3' },
        { place: 'elevator', purpose: 'leave', minutes: 0, rule: 'O3', leave: true }],
      support: [
        { place: 'rooms', purpose: 'service round', minutes: [5, 10], rule: 'O4' },
        { place: 'support', purpose: 'restocking', minutes: [10, 20], rule: 'O4' },
        { place: 'lobby', purpose: 'front desk', minutes: [10, 20], rule: 'O4' }],
    } },
  school: { id: 'school', label: 'School floor',
    roles: ['teacher', 'student', 'support'], primaryRole: 'teacher',
    sources: ['experience-default: counts, ratios and task minutes'],
    plan: { label: 'School floor (default plan)', preset: 'school',
      startHour: 7, occupancy: 0.9, stationRoomsPerTeam: 8,
      staffing: { roomsPerNurseDay: 1, roomsPerNurseNight: 20,
        counts: { nurse: null, doctor: null, wheelchair: null, visitor: null,
          student: [[0, 7, 0], [7, 8, 20], [8, 15, 36], [15, 17, 12], [17, 24, 0]],
          support: [[0, 7, 2], [7, 16, 4], [16, 20, 3], [20, 24, 0]] } },
      calls: { perPatientDay: 0.8, answerMinutes: [3, 8] },
      speeds: { teacher: 3.8, student: 4.4, support: 3.8 } },
    agenda: {
      teacher: [
        { place: 'room', purpose: 'class', minutes: [40, 50], rule: 'S1' },
        { place: 'station', purpose: 'staff room', minutes: [10, 20], rule: 'S2' },
        { place: 'room', purpose: 'class', minutes: [40, 50], rule: 'S1' },
        { place: 'lobby', purpose: 'hall duty', minutes: [10, 15], rule: 'S2' }],
      student: [
        { place: 'room', purpose: 'class', minutes: [40, 50], rule: 'S3' },
        { place: 'lobby', purpose: 'break', minutes: [10, 15], rule: 'S3' },
        { place: 'room', purpose: 'class', minutes: [40, 50], rule: 'S3' }],
      support: [
        { place: 'rooms', purpose: 'cleaning round', minutes: [8, 15], rule: 'S4' },
        { place: 'support', purpose: 'restocking', minutes: [10, 20], rule: 'S4' }],
    } },
  lab: { id: 'lab', label: 'Lab floor',
    roles: ['researcher', 'technician', 'visitor'],
    primaryRole: 'researcher',
    sources: ['experience-default: counts, ratios and task minutes'],
    plan: { label: 'Lab floor (default plan)', preset: 'lab',
      startHour: 8, occupancy: 0.75, stationRoomsPerTeam: 10,
      staffing: { roomsPerNurseDay: 2, roomsPerNurseNight: 16,
        counts: { nurse: null, doctor: null, wheelchair: null,
          technician: [[0, 7, 1], [7, 18, 6], [18, 22, 2], [22, 24, 1]],
          visitor: [[0, 10, 0], [10, 12, 2], [12, 16, 3], [16, 24, 0]],
          support: null } },
      calls: { perPatientDay: 2.0, answerMinutes: [5, 12] },
      speeds: { researcher: 3.9, technician: 4.0, visitor: 3.5 } },
    agenda: {
      researcher: [
        { place: 'room', purpose: 'bench work', minutes: [60, 120], rule: 'L1' },
        { place: 'support', purpose: 'instrument room', minutes: [15, 30], rule: 'L2' },
        { place: 'station', purpose: 'write-up', minutes: [30, 60], rule: 'L1' },
        { place: 'lobby', purpose: 'break', minutes: [5, 10], rule: 'L2' }],
      technician: [
        { place: 'rooms', purpose: 'equipment service', minutes: [10, 20], rule: 'L3' },
        { place: 'support', purpose: 'stores', minutes: [10, 20], rule: 'L3' },
        { place: 'station', purpose: 'log book', minutes: [10, 15], rule: 'L3' }],
      visitor: [
        { place: 'room', purpose: 'lab tour', minutes: [20, 40], rule: 'L4' },
        { place: 'elevator', purpose: 'leave', minutes: 0, rule: 'L4', leave: true }],
    } },
  transit: { id: 'transit', label: 'Transit hall',
    roles: ['staff', 'passenger', 'support'], primaryRole: 'staff',
    sources: ['experience-default: counts, ratios and task minutes'],
    plan: { label: 'Transit hall (default plan)', preset: 'transit',
      startHour: 6, occupancy: 0.6, stationRoomsPerTeam: 6,
      staffing: { roomsPerNurseDay: 4, roomsPerNurseNight: 8,
        counts: { nurse: null, doctor: null, wheelchair: null, visitor: null,
          passenger: [[0, 5, 4], [5, 7, 25], [7, 9, 60], [9, 16, 30],
            [16, 19, 55], [19, 23, 20], [23, 24, 6]],
          support: [[0, 5, 2], [5, 23, 5], [23, 24, 2]] } },
      calls: { perPatientDay: 3.0, answerMinutes: [2, 6] },
      speeds: { staff: 4.2, passenger: 4.6, support: 3.8 } },
    agenda: {
      staff: [
        { place: 'lobby', purpose: 'patrol', minutes: [15, 25], rule: 'T1' },
        { place: 'station', purpose: 'control point', minutes: [10, 20], rule: 'T1' },
        { place: 'rooms', purpose: 'platform check', minutes: [10, 20], rule: 'T2' }],
      passenger: [
        { place: 'lobby', purpose: 'wait', minutes: [3, 10], rule: 'T3' },
        { place: 'room', purpose: 'platform', minutes: [5, 15], rule: 'T3' },
        { place: 'elevator', purpose: 'depart', minutes: 0, rule: 'T3', leave: true }],
      support: [
        { place: 'lobby', purpose: 'cleaning', minutes: [15, 25], rule: 'T4' },
        { place: 'rooms', purpose: 'zone check', minutes: [8, 15], rule: 'T4' },
        { place: 'support', purpose: 'restocking', minutes: [10, 20], rule: 'T4' }],
    } },
};

const ftIsObject = v => !!v && typeof v === 'object' && !Array.isArray(v);
const ftClone = v => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));

// Merge an operating-plan override into a plan. Objects merge key by
// key. Arrays and scalars replace. The base plan is not changed.
export function mergeSimConfig(base, override) {
  if (!ftIsObject(override)) return ftClone(base);
  const out = ftClone(base) || {};
  for (const [key, value] of Object.entries(override)) {
    if (key === '__proto__' || key === 'constructor' || key === 'prototype') continue;
    out[key] = ftIsObject(value) && ftIsObject(out[key])
      ? mergeSimConfig(out[key], value) : ftClone(value);
  }
  return out;
}

// The operating plan of a model file, with page overrides on top. The
// file form is "simulation": { "footTraffic": { ... } }. Bad numbers
// fall back to the defaults, field by field.
export function footTrafficConfig(data, overrides) {
  const fromFile = ftIsObject(data) && ftIsObject(data.simulation)
    && ftIsObject(data.simulation.footTraffic) ? data.simulation.footTraffic : null;
  const has = !!(fromFile || ftIsObject(overrides));
  // A non-hospital preset brings its own default plan in the same
  // shape. It merges under the file plan, so one edited number in the
  // file or the plan panel wins over the preset default.
  const presetId = simText((ftIsObject(overrides) && overrides.preset)
    || (fromFile && fromFile.preset)) || 'hospital';
  const presetPlan = (FOOT_TRAFFIC_PRESETS[presetId]
    && FOOT_TRAFFIC_PRESETS[presetId].plan) || {};
  let cfg = mergeSimConfig(DEFAULT_SIM, presetPlan);
  cfg = mergeSimConfig(cfg, fromFile || {});
  cfg = mergeSimConfig(cfg, ftIsObject(overrides) ? overrides : {});
  const num = (v, d, lo, hi) => (Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d);
  cfg.enabled = has && cfg.enabled !== false;
  cfg.startHour = num(cfg.startHour, DEFAULT_SIM.startHour, 0, 24) % 24;
  cfg.clockRate = num(cfg.clockRate, FOOT_TRAFFIC.clockRate, 0.1, 100);
  cfg.cellSize = num(cfg.cellSize, FOOT_TRAFFIC.cellSize, 0.5, 8);
  cfg.occupancy = num(cfg.occupancy, DEFAULT_SIM.occupancy, 0, 1);
  cfg.label = simText(cfg.label) || DEFAULT_SIM.label;
  cfg.preset = simText(cfg.preset) || 'hospital';
  if (!Array.isArray(cfg.stations)) cfg.stations = null;
  return cfg;
}

// Station points read back from the model (issue #324): paths with
// kind "station", one point each. The path name is the station label.
// The optional "team" key names the care team. A designer moves the
// point in Rhino or Revit, and the next publish uses the new place,
// so the round trip closes. Config station points still win; model
// points win over the k-means teams.
export function stationsFromPaths(data) {
  const out = [];
  for (const path of normalizePaths(data).paths) {
    if (path.kind !== 'station' || !path.points.length) continue;
    const point = path.points[0];
    out.push({ point: [point[0], point[1]],
      label: simText(path.name) || 'Station ' + (out.length + 1),
      team: simText(path.team) || simText(path.name)
        || 'Team ' + (out.length + 1),
      source: 'model' });
  }
  return out;
}

// Fat-line edges are not floor. LineSegments2 and Line2 objects report
// isMesh true in three.js and pulled the floor height down in the pilot,
// so people sank. Filter them, and LineMaterial, before rasterizing.
export function isFootTrafficSurface(el) {
  if (!ftIsObject(el) || !el.mesh || !Array.isArray(el.mesh.vertices)
    || !Array.isArray(el.mesh.indices)) return false;
  if (el.isLineSegments2 || el.isLine2 || el.isLineSegments || el.isLine) return false;
  const mat = el.material;
  const matType = typeof mat === 'string' ? mat : (mat && (mat.type || mat.name)) || '';
  if (/LineMaterial|LineBasicMaterial|LineDashedMaterial/.test(String(matType))) return false;
  if (/line/i.test(String(el.type || ''))) return false;
  return isFlatMesh(el.mesh.vertices);
}

function ftTextOf(el) {
  const layer = (elementLayer(el) || '').toLowerCase();
  const leaf = layer ? layer.split('::').pop().trim() : '';
  return { layer, leaf,
    text: [leaf, String(el.category || '').toLowerCase(),
      String(el.name || '').toLowerCase(), String(el.family || '').toLowerCase()].join(' ') };
}

// What one flat surface is for foot traffic, or null. Walkable layers
// are corridor, lobby and passage. The other surfaces are destinations:
// patient rooms, support, MEP, elevators and stairs.
export function footSurfaceKind(el) {
  if (!isFootTrafficSurface(el)) return null;
  const { layer, leaf, text } = ftTextOf(el);
  if (/\belevator\b|\blift\b/.test(text)) return 'elevator';
  if (/\bstair/.test(text)) return 'stair';
  if (/\bcorridor\b|\bhallway\b/.test(text) || leaf === 'circulation') return 'corridor';
  if (/\blobby\b/.test(text)) return 'lobby';
  if (/\bpassage\b/.test(text)) return 'passage';
  if (/\bpartition/.test(text) || leaf === 'room walls') return 'partition';
  if (/\bmep\b|mechanical|electrical|plumbing|\bshaft\b/.test(text)) return 'mep';
  if (/imaging|radiology/.test(text)) return 'imaging';
  if (/support|station|utility|clean|soiled|storage|med room|office|core/.test(text)) return 'support';
  if (String(el.category || '').toLowerCase() === 'rooms'
    || String(el.category || '').toLowerCase() === 'spaces'
    || layer.startsWith('rooms::') || /\broom\b|patient|\bbed\b/.test(text)) return 'room';
  return null;
}

const FT_WALKABLE = ['corridor', 'lobby', 'passage'];
const FT_DESTINATIONS = ['room', 'support', 'mep', 'imaging', 'elevator', 'stair'];

function ftSurfaceOf(el, kind) {
  const edges = surfaceOutlineEdges(el);
  if (!edges.length) return null;
  const b = elementBounds(el);
  return { id: el.id, kind, name: typeof el.name === 'string' ? el.name : '',
    label: wtLabel(el), layer: elementLayer(el), z: b.max[2], z0: b.min[2],
    edges, polygons: wtPolygons(edges),
    bounds: { min: [b.min[0], b.min[1]], max: [b.max[0], b.max[1]] },
    center: [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2] };
}

// Rasterize the walkable surfaces to a grid, then erode one cell so
// people keep off walls. A cell is walkable when its centre is inside a
// walkable outline. Erosion needs all four side neighbours walkable.
export function buildWalkableGrid(surfaces, cellSize) {
  const cell = Number.isFinite(cellSize) && cellSize > 0 ? cellSize : FOOT_TRAFFIC.cellSize;
  const walk = (surfaces || []).filter(s => FT_WALKABLE.includes(s.kind));
  if (!walk.length) return null;
  const min = [Math.min(...walk.map(s => s.bounds.min[0])), Math.min(...walk.map(s => s.bounds.min[1]))];
  const max = [Math.max(...walk.map(s => s.bounds.max[0])), Math.max(...walk.map(s => s.bounds.max[1]))];
  const cols = Math.max(1, Math.ceil((max[0] - min[0]) / cell));
  const rows = Math.max(1, Math.ceil((max[1] - min[1]) / cell));
  const raw = new Uint8Array(cols * rows);
  const kindAt = new Array(cols * rows).fill(null);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const p = [min[0] + (c + 0.5) * cell, min[1] + (r + 0.5) * cell];
      const hit = walk.find(s => wtInSurface(s, p));
      if (hit) { raw[r * cols + c] = 1; kindAt[r * cols + c] = hit.kind; }
    }
  }
  const eroded = new Uint8Array(cols * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      if (!raw[r * cols + c]) continue;
      const ok = c > 0 && r > 0 && c < cols - 1 && r < rows - 1
        && raw[r * cols + c - 1] && raw[r * cols + c + 1]
        && raw[(r - 1) * cols + c] && raw[(r + 1) * cols + c];
      if (ok) eroded[r * cols + c] = 1;
    }
  }
  // A corridor too narrow to survive erosion keeps its raw cells. The
  // flag says so; it is not hidden.
  const anyEroded = eroded.some(v => v === 1);
  return { origin: min, cellSize: cell, cols, rows, raw, kindAt,
    cells: anyEroded ? eroded : raw, eroded: anyEroded, bounds: { min, max } };
}

const ftCellIndex = (grid, c, r) => r * grid.cols + c;
const ftCellCenter = (grid, c, r) => [grid.origin[0] + (c + 0.5) * grid.cellSize,
  grid.origin[1] + (r + 0.5) * grid.cellSize];
function ftCellOf(grid, p) {
  return [Math.floor((p[0] - grid.origin[0]) / grid.cellSize),
    Math.floor((p[1] - grid.origin[1]) / grid.cellSize)];
}
function ftCellWalkable(grid, c, r) {
  return c >= 0 && r >= 0 && c < grid.cols && r < grid.rows
    && grid.cells[ftCellIndex(grid, c, r)] === 1;
}
// The walkable cell nearest a point, by ring search out from its cell.
export function nearestWalkableCell(grid, point) {
  if (!grid || !point) return null;
  const [c0, r0] = ftCellOf(grid, point);
  for (let ring = 0; ring <= Math.max(grid.cols, grid.rows); ring++) {
    let best = null;
    for (let r = r0 - ring; r <= r0 + ring; r++) {
      for (let c = c0 - ring; c <= c0 + ring; c++) {
        if (Math.max(Math.abs(c - c0), Math.abs(r - r0)) !== ring) continue;
        if (!ftCellWalkable(grid, c, r)) continue;
        const center = ftCellCenter(grid, c, r);
        const d = wtDist(center, point);
        if (!best || d < best.distance) best = { c, r, center, distance: d };
      }
    }
    if (best) return best;
  }
  return null;
}

// Breadth-first route on the grid, then line-of-sight straightening.
// Diagonal steps need both side cells walkable: no corner cutting.
export function routeOnGrid(grid, from, to, losTest) {
  if (!grid || !from || !to) return null;
  const start = nearestWalkableCell(grid, from);
  const goal = nearestWalkableCell(grid, to);
  if (!start || !goal) return null;
  const prev = new Int32Array(grid.cols * grid.rows).fill(-2);
  const queue = [ftCellIndex(grid, start.c, start.r)];
  prev[queue[0]] = -1;
  const goalIndex = ftCellIndex(grid, goal.c, goal.r);
  for (let head = 0; head < queue.length; head++) {
    const at = queue[head];
    if (at === goalIndex) break;
    const c = at % grid.cols, r = Math.floor(at / grid.cols);
    for (const [dc, dr] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]]) {
      const nc = c + dc, nr = r + dr;
      if (!ftCellWalkable(grid, nc, nr)) continue;
      if (dc && dr && (!ftCellWalkable(grid, c + dc, r) || !ftCellWalkable(grid, c, r + dr))) continue;
      const ni = ftCellIndex(grid, nc, nr);
      if (prev[ni] !== -2) continue;
      prev[ni] = at;
      queue.push(ni);
    }
  }
  if (prev[goalIndex] === -2) return null;
  const cells = [];
  for (let at = goalIndex; at !== -1; at = prev[at]) {
    cells.push([at % grid.cols, Math.floor(at / grid.cols)]);
  }
  cells.reverse();
  const points = cells.map(([c, r]) => ftCellCenter(grid, c, r));
  const los = losTest || ((a, b) => ftGridLos(grid, a, b));
  const straight = [];
  let anchor = 0;
  straight.push(points[0]);
  for (let i = 2; i < points.length; i++) {
    if (!los(points[anchor], points[i])) {
      straight.push(points[i - 1]);
      anchor = i - 1;
    }
  }
  if (points.length > 1) straight.push(points[points.length - 1]);
  let length = 0;
  for (let i = 1; i < straight.length; i++) length += wtDist(straight[i - 1], straight[i]);
  return { points: straight, cells, length, start, goal };
}

function ftGridLos(grid, a, b) {
  const dist = wtDist(a, b);
  const steps = Math.max(1, Math.ceil(dist / (grid.cellSize / 2)));
  for (let i = 0; i <= steps; i++) {
    const p = [a[0] + ((b[0] - a[0]) * i) / steps, a[1] + ((b[1] - a[1]) * i) / steps];
    const [c, r] = ftCellOf(grid, p);
    if (!ftCellWalkable(grid, c, r)) return false;
  }
  return true;
}

// Walking distance between two points on the grid, in feet, or Infinity.
export function gridDistance(grid, from, to) {
  const route = routeOnGrid(grid, from, to);
  return route ? route.length : Infinity;
}

// One door per destination, from geometry. An edge faces the corridor
// when a point 3 ft outside its midpoint is walkable. The door sits at
// the midpoint of the longest corridor edge. The goal for walking is
// the walkable cell nearest the door.
export function findFootDoor(surface, walkableSurfaces, grid) {
  let best = null;
  for (const e of surface.edges) {
    const len = wtDist(e.a, e.b);
    if (len < 1) continue;
    const dir = wtSegDir(e.a, e.b);
    let normal = [-dir[1], dir[0]];
    const mid = wtMid(e.a, e.b);
    if ((mid[0] - surface.center[0]) * normal[0]
      + (mid[1] - surface.center[1]) * normal[1] < 0) normal = [-normal[0], -normal[1]];
    const probe = [mid[0] + normal[0] * FOOT_TRAFFIC.doorProbeFt,
      mid[1] + normal[1] * FOOT_TRAFFIC.doorProbeFt];
    const faces = (walkableSurfaces || []).some(s => wtInSurface(s, probe));
    if (faces && (!best || len > best.length)) {
      best = { center: mid, dir, normal, length: len, probe };
    }
  }
  if (!best) return null;
  const cell = grid ? nearestWalkableCell(grid, best.center) : null;
  return { center: best.center, dir: best.dir, normal: best.normal,
    edgeLength: best.length, cell: cell ? cell.center : null,
    cellIndex: cell ? [cell.c, cell.r] : null };
}

// Care teams by k-means on the room positions, seeded at the far ends
// of the plan (farthest-point seeds, the first far from the centroid).
// One team per wing or segment. Splitting by room number put all three
// stations in one bend in the pilot; do not go back to that.
export function kMeansCareTeams(rooms, k) {
  const list = rooms || [];
  const teams = Math.max(1, Math.min(Math.floor(k) || 1, list.length || 1));
  if (!list.length) return [];
  const centroid = [list.reduce((s, r) => s + r.center[0], 0) / list.length,
    list.reduce((s, r) => s + r.center[1], 0) / list.length];
  const seeds = [];
  let first = list[0], bestD = -1;
  for (const room of list) {
    const d = wtDist(room.center, centroid);
    if (d > bestD) { bestD = d; first = room; }
  }
  seeds.push(first.center.slice());
  while (seeds.length < teams) {
    let pick = null, pickD = -1;
    for (const room of list) {
      const d = Math.min(...seeds.map(s => wtDist(room.center, s)));
      if (d > pickD) { pickD = d; pick = room; }
    }
    seeds.push(pick.center.slice());
  }
  let centers = seeds;
  let groups = centers.map(() => []);
  for (let iter = 0; iter < 50; iter++) {
    groups = centers.map(() => []);
    for (const room of list) {
      let bi = 0, bd = Infinity;
      centers.forEach((c, i) => {
        const d = wtDist(room.center, c);
        if (d < bd) { bd = d; bi = i; }
      });
      groups[bi].push(room);
    }
    const next = centers.map((c, i) => (groups[i].length
      ? [groups[i].reduce((s, r) => s + r.center[0], 0) / groups[i].length,
        groups[i].reduce((s, r) => s + r.center[1], 0) / groups[i].length]
      : c));
    const moved = next.some((c, i) => wtDist(c, centers[i]) > 1e-6);
    centers = next;
    if (!moved) break;
  }
  return centers.map((center, i) => ({ id: 'team-' + (i + 1), index: i,
    center, seed: seeds[i], rooms: groups[i] }));
}

// Dispatch one call or alarm. Order: a nurse charting at the nearest
// staffed station, then the room's own nurse, then the next station,
// then any free nurse. Distances are walking distances, in feet.
// nurses: [{ id, stationIndex, atStation, busy, assignedRoomIds }]
// stations: [{ index, distance }] sorted by the caller or here.
export function chooseDispatch(input) {
  const o = ftIsObject(input) ? input : {};
  const nurses = o.nurses || [];
  const stations = (o.stations || []).slice()
    .sort((a, b) => (a.distance ?? Infinity) - (b.distance ?? Infinity));
  const freeAt = index => nurses.filter(n => n.atStation && !n.busy
    && n.stationIndex === index);
  if (stations.length) {
    const nearest = freeAt(stations[0].index);
    if (nearest.length) return { nurseId: nearest[0].id, source: 'nearest-station',
      stationIndex: stations[0].index };
  }
  const own = nurses.find(n => !n.busy && o.roomId !== undefined
    && (n.assignedRoomIds || []).some(id => String(id) === String(o.roomId)));
  if (own) return { nurseId: own.id, source: 'own-nurse', stationIndex: own.stationIndex };
  for (const station of stations.slice(1)) {
    const free = freeAt(station.index);
    if (free.length) return { nurseId: free[0].id, source: 'next-station',
      stationIndex: station.index };
  }
  const any = nurses.find(n => !n.busy);
  if (any) return { nurseId: any.id, source: 'any-nurse', stationIndex: any.stationIndex };
  // Nobody free: the own nurse takes it next, else it waits in queue.
  const ownBusy = nurses.find(n => o.roomId !== undefined
    && (n.assignedRoomIds || []).some(id => String(id) === String(o.roomId)));
  if (ownBusy) return { nurseId: ownBusy.id, source: 'own-nurse-queued',
    stationIndex: ownBusy.stationIndex, queued: true };
  return null;
}

// Avoidance by a search zone, not contact pushing. The walker looks
// ahead in a 14 ft fan, predicts neighbours 3 s ahead from velocity,
// tries 11 headings and takes the cheapest: closeness to predicted
// neighbours, turn from the goal heading, keep-right, and wall.
// walkableAtPoint(x, y) tests the floor. Returns the heading and the
// cost parts, so a test can read why a heading won.
export function chooseAvoidanceHeading(input) {
  const o = ftIsObject(input) ? input : {};
  const pos = o.pos || [0, 0];
  const goal = Number.isFinite(o.goalHeading) ? o.goalHeading : 0;
  const speed = Number.isFinite(o.speed) && o.speed > 0 ? o.speed : 4;
  const neighbours = (o.neighbours || []).filter(n => {
    const d = Math.hypot(n.pos[0] - pos[0], n.pos[1] - pos[1]);
    if (d > FOOT_TRAFFIC.avoidFanFt || d < 1e-6) return false;
    const ahead = ((n.pos[0] - pos[0]) * Math.cos(goal)
      + (n.pos[1] - pos[1]) * Math.sin(goal)) / d;
    return ahead > -0.2;
  });
  const count = FOOT_TRAFFIC.avoidHeadings;
  const spread = (75 * Math.PI) / 180;
  let best = null;
  for (let i = 0; i < count; i++) {
    const offset = count === 1 ? 0 : -spread + (2 * spread * i) / (count - 1);
    const heading = goal + offset;
    const dir = [Math.cos(heading), Math.sin(heading)];
    let closeness = 0;
    for (const n of neighbours) {
      const vel = n.velocity || [0, 0];
      for (const t of [1, 2, FOOT_TRAFFIC.avoidPredictSec]) {
        const mine = [pos[0] + dir[0] * speed * t, pos[1] + dir[1] * speed * t];
        const theirs = [n.pos[0] + vel[0] * t, n.pos[1] + vel[1] * t];
        const d = Math.hypot(mine[0] - theirs[0], mine[1] - theirs[1]);
        closeness += Math.max(0, 4 - d) ** 2 / t;
      }
    }
    const turn = Math.abs(offset) * 2;
    // Keep right: a heading left of the goal (positive offset, plan
    // angle toward +Y) pays a small cost. Right is free.
    const keepRight = Math.max(0, offset) * 0.8;
    let wall = 0;
    if (o.walkableAtPoint) {
      for (const t of [1, 2, FOOT_TRAFFIC.avoidPredictSec]) {
        const p = [pos[0] + dir[0] * speed * t, pos[1] + dir[1] * speed * t];
        if (!o.walkableAtPoint(p[0], p[1])) wall += 25 / t;
      }
    }
    const cost = closeness + turn + keepRight + wall;
    if (!best || cost < best.cost) {
      best = { heading, offset, cost, parts: { closeness, turn, keepRight, wall },
        neighbours: neighbours.length };
    }
  }
  return best;
}

// Heat colour scale: the 98th percentile of the nonzero cell times, so
// one hot cell does not wash out the floor.
export function heatScale(values) {
  const nonzero = [...(values || [])].filter(v => v > 0).sort((a, b) => a - b);
  if (!nonzero.length) return 0;
  const at = Math.min(nonzero.length - 1,
    Math.ceil(FOOT_TRAFFIC.heatPercentile * nonzero.length) - 1);
  return nonzero[Math.max(0, at)];
}

// Head count of one role at one hour, from [from, to, count] ranges.
export function countAtHour(ranges, hour) {
  if (!Array.isArray(ranges)) return null;
  const h = ((hour % 24) + 24) % 24;
  for (const range of ranges) {
    if (!Array.isArray(range) || range.length < 3) continue;
    const [from, to, count] = range;
    if (from <= to ? (h >= from && h < to) : (h >= from || h < to)) {
      return Math.max(0, Math.floor(count) || 0);
    }
  }
  return 0;
}

// People on the floor by hour, for the timeline bar. Patients in beds
// count as inside; the bar shows the plan, not one run.
export function peopleByHour(config, roomCount) {
  const cfg = footTrafficConfig(null, config);
  const rooms = Math.max(0, roomCount || 0);
  const occupied = Math.round(rooms * cfg.occupancy);
  const preset = FOOT_TRAFFIC_PRESETS[cfg.preset];
  if (preset && preset.id !== 'hospital') {
    const out = [];
    for (let hour = 0; hour < 24; hour++) {
      const day = hour >= 7 && hour < 19;
      const row = { hour, total: 0 };
      for (const role of preset.roles) {
        const count = countAtHour(cfg.staffing.counts[role], hour)
          ?? (role === preset.primaryRole && rooms
            ? Math.max(1, Math.ceil(rooms / (day
              ? cfg.staffing.roomsPerNurseDay
              : cfg.staffing.roomsPerNurseNight))) : 0);
        row[role] = count;
        row.total += count;
      }
      out.push(row);
    }
    return out;
  }
  const out = [];
  for (let hour = 0; hour < 24; hour++) {
    const day = hour >= 7 && hour < 19;
    const nurses = countAtHour(cfg.staffing.counts.nurse, hour)
      ?? Math.ceil(rooms / (day ? cfg.staffing.roomsPerNurseDay
        : cfg.staffing.roomsPerNurseNight) || 0);
    const doctors = countAtHour(cfg.staffing.counts.doctor, hour)
      ?? (day ? Math.ceil(occupied / cfg.staffing.patientsPerDoctor || 0) : 0);
    const visitors = countAtHour(cfg.staffing.counts.visitor, hour) || 0;
    const support = countAtHour(cfg.staffing.counts.support, hour) || 0;
    const wheelchair = countAtHour(cfg.staffing.counts.wheelchair, hour) || 0;
    out.push({ hour, nurse: nurses, doctor: doctors, visitor: visitors,
      support, wheelchair, patient: occupied,
      total: nurses + doctors + visitors + support + wheelchair + occupied });
  }
  return out;
}

const ftHourText = h => {
  const hh = Math.floor(((h % 24) + 24) % 24);
  const mm = Math.round((((h % 24) + 24) % 24 - hh) * 60);
  return String(hh).padStart(2, '0') + ':' + String(mm).padStart(2, '0');
};

// The rulebook text, generated from the operating plan numbers. A new
// plan reads right with no code change. One rule per line, numbered.
export function rulebookText(config, roomCount) {
  const cfg = footTrafficConfig(null, config);
  const rooms = roomCount || 0;
  const preset = FOOT_TRAFFIC_PRESETS[cfg.preset];
  if (preset && preset.id !== 'hospital' && preset.agenda) {
    const lines = ['Plan: ' + cfg.label + ' (' + cfg.preset + ' preset).'];
    for (const role of preset.roles) {
      for (const step of preset.agenda[role] || []) {
        const minutes = Array.isArray(step.minutes)
          ? step.minutes[0] + '-' + step.minutes[1] : step.minutes;
        lines.push(step.rule + ' ' + role + ': ' + step.purpose + ' at '
          + step.place + ', ' + minutes + ' min.');
      }
    }
    lines.push('S1 Staffing: 1 ' + preset.primaryRole + ' per '
      + cfg.staffing.roomsPerNurseDay + ' rooms by day, 1 per '
      + cfg.staffing.roomsPerNurseNight + ' at night; occupancy '
      + Math.round(cfg.occupancy * 100) + '%.');
    lines.push('C1 Calls: ' + cfg.calls.perPatientDay
      + ' per room-day, answered by the nearest staffed station, '
      + cfg.calls.answerMinutes[0] + '-' + cfg.calls.answerMinutes[1]
      + ' min in the room.');
    for (const source of preset.sources || []) {
      lines.push('Source: ' + source + '.');
    }
    if (rooms) lines.push('Floor: ' + rooms + ' rooms in this plan.');
    return lines;
  }
  const lines = [
    'Plan: ' + cfg.label + ' (' + cfg.preset + ' preset).',
    'N1 Handover and bedside report at shift start, '
      + cfg.tasks.handoverMinutes + ' min plus '
      + cfg.tasks.bedsideReportMinutes + ' min per assigned room.',
    'N2 Nurse calls first: ' + cfg.calls.perPatientDay
      + ' calls per patient-day, dispatched to the nearest staffed station, '
      + 'then the room\'s own nurse, then the next station.',
    'N3 Monitor alarms dispatch like calls: '
      + Math.round(cfg.alarms.monitoredShare * 100) + '% of beds monitored, '
      + Math.round(cfg.alarms.proneShare * 100) + '% of those give '
      + Math.round(cfg.alarms.proneAlarmShare * 100) + '% of alarms.',
    'N4 Med pass at ' + cfg.tasks.medHours.map(ftHourText).join(', ')
      + ', each nurse offset inside +/-' + cfg.tasks.medWindowMinutes + ' min.',
    'N5 Rounding every ' + cfg.tasks.roundingDayMinutes + ' min by day, every '
      + cfg.tasks.roundingNightMinutes + ' min at night.',
    'N6 Charting at the team station, ' + cfg.tasks.chartingMinutes[0] + '-'
      + cfg.tasks.chartingMinutes[1] + ' min. Breaks off the floor, '
      + cfg.tasks.breakMinutes + ' min.',
    'S1 Staffing: 1 nurse per ' + cfg.staffing.roomsPerNurseDay
      + ' rooms by day, 1 per ' + cfg.staffing.roomsPerNurseNight
      + ' at night; about ' + cfg.staffing.patientsPerDoctor
      + ' patients per doctor; occupancy '
      + Math.round(cfg.occupancy * 100) + '%.',
    'D1 Doctors round a patient list. Visitors see one patient for '
      + cfg.tasks.visitorMinutes[0] + '-' + cfg.tasks.visitorMinutes[1]
      + ' min. Patients walk out and back to bed.',
    'D2 Support by time of day: trays at '
      + cfg.tasks.trayHours.map(ftHourText).join(', ') + ', lab draws at '
      + ftHourText(cfg.tasks.labHour) + ', room cleans, restocking; '
      + 'therapists, RT and case managers visit '
      + cfg.tasks.supportRoomsPerRound[0] + '-' + cfg.tasks.supportRoomsPerRound[1]
      + ' rooms for ' + cfg.tasks.supportVisitMinutes[0] + '-'
      + cfg.tasks.supportVisitMinutes[1] + ' min.',
    'T1 Discharge: about ' + cfg.throughput.dischargesPerDay + ' a day on '
      + cfg.throughput.dischargeBeds + ' beds, '
      + Math.round(cfg.throughput.dischargeWindowShare * 100) + '% between '
      + ftHourText(cfg.throughput.dischargeWindow[0]) + ' and '
      + ftHourText(cfg.throughput.dischargeWindow[1])
      + '; terminal clean ' + cfg.tasks.terminalCleanMinutes[0] + '-'
      + cfg.tasks.terminalCleanMinutes[1] + ' min first, then admission.',
    'T2 Wheelchair trips to imaging and discharge: at most '
      + cfg.throughput.wheelchairConcurrent + ' at a time, '
      + cfg.throughput.wheelchairTripMinutes[0] + '-'
      + cfg.throughput.wheelchairTripMinutes[1] + ' min each.',
    'E1 Elevators: arrivals in groups of ' + cfg.elevator.groupSize[0] + '-'
      + cfg.elevator.groupSize[1] + ', one car at a time; departures wait '
      + cfg.elevator.departureWaitSec[0] + '-' + cfg.elevator.departureWaitSec[1]
      + ' s at the car door.',
    'B1 Benchmark: nurse walking ' + cfg.benchmark.nurseMiles12h[0] + '-'
      + cfg.benchmark.nurseMiles12h[1] + ' mi per 12 h shift.',
  ];
  if (rooms) lines.push('Floor: ' + rooms + ' patient rooms in this plan.');
  return lines;
}

// Build the foot-traffic model from a model file: walkable grid,
// destinations with doors, rooms numbered from the elevator lobby,
// care teams and stations. Pure data in, pure data out.
export function buildFootTrafficModel(data, overrides) {
  const cfg = footTrafficConfig(data, overrides);
  const elements = ftIsObject(data) && Array.isArray(data.elements) ? data.elements : [];
  const surfaces = [];
  let filteredLines = 0;
  for (const el of elements) {
    if (el && (el.isLineSegments2 || el.isLine2
      || /LineMaterial/.test(String((el.material && el.material.type) || '')))) filteredLines++;
    const kind = footSurfaceKind(el);
    if (!kind || kind === 'partition') continue;
    const surface = ftSurfaceOf(el, kind);
    if (surface) surfaces.push(surface);
  }
  const walkable = surfaces.filter(s => FT_WALKABLE.includes(s.kind));
  const empty = { available: false, config: cfg, surfaces, walkable, destinations: [],
    rooms: [], stations: [], teams: [], grid: null, floorZ: null,
    noDoor: [], filteredLines, lobby: null };
  if (!walkable.length) return empty;
  // Floor height from the top of the walkable surfaces, never from lines.
  const floorZ = Math.max(...walkable.map(s => s.z));
  const grid = buildWalkableGrid(walkable, cfg.cellSize);
  if (!grid) return empty;
  const destinations = [];
  const noDoor = [];
  for (const s of surfaces.filter(x => FT_DESTINATIONS.includes(x.kind))) {
    const door = findFootDoor(s, walkable, grid);
    if (!door || !door.cell) {
      noDoor.push({ id: s.id, label: s.label, kind: s.kind,
        reason: door ? 'no walkable cell near the door' : 'no corridor-facing edge' });
      continue;
    }
    destinations.push({ id: String(s.id), surfaceId: s.id, kind: s.kind,
      label: s.label, name: s.name, center: s.center, bounds: s.bounds,
      door: door.center, doorDir: door.dir, doorNormal: door.normal,
      cell: door.cell, teamIndex: null, number: null });
  }
  // Room fronts from partition strips: rooms are one zone surface split
  // by thin partitions. The door is centred between two partition ends
  // that face the corridor. Pair nearest plus opposite-direction
  // nearest, as in the walk-through mode; nearest-only loses rooms.
  const partitionEnds = [];
  const addLine = points => {
    if (points.length < 2) return;
    partitionEnds.push({ point: points[0], dir: wtSegDir(points[1], points[0]) });
    const last = points[points.length - 1];
    partitionEnds.push({ point: last, dir: wtSegDir(points[points.length - 2], last) });
  };
  for (const path of normalizePaths(data).paths) {
    if (/^partition/.test(path.kind)) addLine(path.points.map(p => [p[0], p[1]]));
  }
  for (const el of elements) {
    if (footSurfaceKind(el) !== 'partition' || !isFootTrafficSurface(el)) continue;
    const b = elementBounds(el);
    const w = b.max[0] - b.min[0], d = b.max[1] - b.min[1];
    if (Math.min(w, d) > 1.5) continue; // a wide strip is a zone, not a line
    const c = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2];
    addLine(w >= d ? [[b.min[0], c[1]], [b.max[0], c[1]]]
      : [[c[0], b.min[1]], [c[0], b.max[1]]]);
  }
  const facing = partitionEnds.filter(end => [0.5, 1, 1.5].some(t =>
    walkable.some(s => wtInSurface(s,
      [end.point[0] + end.dir[0] * t, end.point[1] + end.dir[1] * t]))));
  const { pairs } = pairPartitionEnds(facing, {
    blocked: (x, y) => {
      const mid = wtMid(x.point, y.point);
      return walkable.some(s => wtInSurface(s, mid)
        && Math.min(...s.edges.map(e => wtPointSegDist(mid, e.a, e.b))) > 1);
    },
  });
  for (const pair of pairs) {
    if (destinations.some(d => wtDist(d.door, pair.center) < 3)) continue;
    const cell = nearestWalkableCell(grid, pair.center);
    if (!cell) continue;
    const behind = [pair.center[0] - pair.a.dir[0] * 6, pair.center[1] - pair.a.dir[1] * 6];
    destinations.push({ id: 'front-' + destinations.length, surfaceId: null,
      kind: 'room', label: 'Room', name: '', center: behind,
      bounds: null, door: pair.center, doorDir: wtSegDir(pair.a.point, pair.b.point),
      doorNormal: pair.a.dir, cell: cell.center, teamIndex: null, number: null,
      partitionPair: [pair.a.point, pair.b.point] });
  }
  const rooms = destinations.filter(d => d.kind === 'room');
  const elevators = destinations.filter(d => d.kind === 'elevator');
  const lobbySurfaces = walkable.filter(s => s.kind === 'lobby');
  const lobbyCenter = lobbySurfaces.length
    ? [lobbySurfaces.reduce((s, x) => s + x.center[0], 0) / lobbySurfaces.length,
      lobbySurfaces.reduce((s, x) => s + x.center[1], 0) / lobbySurfaces.length]
    : (elevators.length ? elevators[0].cell : grid.bounds.min);
  // Rooms are numbered from the elevator lobby, by walking distance.
  const lobbyDist = new Map(rooms.map(r => [r.id, gridDistance(grid, lobbyCenter, r.cell)]));
  const numbered = rooms.slice().sort((a, b) => lobbyDist.get(a.id) - lobbyDist.get(b.id));
  numbered.forEach((room, i) => { room.number = 101 + i; });
  // Care teams and stations. Config points win, then station points
  // read back from the model, else k-means teams.
  let teams = [];
  let stations = [];
  const modelStations = stationsFromPaths(data);
  const stationPoints = Array.isArray(cfg.stations) && cfg.stations.length
    ? cfg.stations.map((point, i) => ({ point,
        label: 'Station ' + (i + 1), team: 'Team ' + (i + 1),
        source: 'config' }))
    : modelStations;
  if (stationPoints.length) {
    stations = stationPoints.map((entry, i) => {
      const cell = nearestWalkableCell(grid, entry.point);
      return { id: 'station-' + (i + 1), index: i,
        point: cell ? cell.center : entry.point,
        label: entry.label, team: entry.team, source: entry.source,
        surfaceId: null, rooms: [] };
    });
    teams = stations.map((station, i) => ({ id: 'team-' + (i + 1), index: i,
      label: station.team, center: station.point, seed: station.point,
      rooms: [] }));
    for (const room of rooms) {
      let bi = 0, bd = Infinity;
      stations.forEach((s, i) => {
        const d = gridDistance(grid, s.point, room.cell);
        if (d < bd) { bd = d; bi = i; }
      });
      room.teamIndex = bi;
      teams[bi].rooms.push(room);
      stations[bi].rooms.push(room);
    }
  } else if (rooms.length) {
    const k = Math.max(1, Math.ceil(rooms.length / Math.max(1, cfg.stationRoomsPerTeam)));
    teams = kMeansCareTeams(rooms, k);
    stations = teams.map((team, i) => {
      const cell = nearestWalkableCell(grid, team.center);
      return { id: 'station-' + (i + 1), index: i,
        point: cell ? cell.center : team.center, label: 'Station ' + (i + 1),
        surfaceId: null, rooms: team.rooms };
    });
    teams.forEach((team, i) => team.rooms.forEach(room => { room.teamIndex = i; }));
  }
  // Station rooms are tinted, with an HTML tag in every view. The tint
  // surface is the support room nearest the station point, if one is near.
  const support = destinations.filter(d => d.kind === 'support');
  for (const station of stations) {
    let best = null, bd = Infinity;
    for (const dest of support) {
      const d = wtDist(dest.center, station.point);
      if (d < bd) { bd = d; best = dest; }
    }
    if (best && bd < 40) station.surfaceId = best.surfaceId;
    station.tag = { text: station.label, center: [station.point[0], station.point[1], floorZ + 8] };
  }
  return { available: rooms.length > 0 || destinations.length > 0, config: cfg,
    surfaces, walkable, destinations, rooms, elevators, stations, teams,
    grid, floorZ, noDoor, filteredLines,
    lobby: { center: lobbyCenter, surfaces: lobbySurfaces.map(s => s.id) } };
}

// The foot-traffic simulation. The schedule clock runs at clockRate
// (10x by default) for agendas and dwell. Walking is real speed, so a
// 12 h shift takes about 72 min on the page and room time still reads
// right: about 40% of people are inside rooms in the pilot. Agents use
// the seeded source only, never Math.random, so a run repeats.
export function createFootTrafficSim(opts) {
  const o = ftIsObject(opts) ? opts : {};
  const data = ftIsObject(o.data) ? o.data : null;
  const cfg = footTrafficConfig(data, o.config);
  const model = o.model || buildFootTrafficModel(data, o.config);
  const seed = o.seed === undefined
    ? (data && data.simulation && data.simulation.seed !== undefined
      ? data.simulation.seed : 1) : o.seed;
  const customPreset = ftIsObject(o.preset) ? o.preset : null;
  const preset = customPreset || FOOT_TRAFFIC_PRESETS[cfg.preset]
    || FOOT_TRAFFIC_PRESETS.hospital;
  const hospital = preset.id === 'hospital' && !customPreset;
  const generic = !hospital && !customPreset && !!preset.agenda
    && typeof preset.agenda === 'object';
  const primaryRole = preset.primaryRole || 'nurse';
  const enabled = cfg.enabled && model.available && !!model.grid
    && (hospital || generic || typeof preset.agenda === 'function');
  const grid = model.grid;
  const rooms = model.rooms || [];
  const destById = new Map((model.destinations || []).map(d => [String(d.id), d]));
  const elevators = model.elevators || [];
  const stations = model.stations || [];
  let rng = createSeededRng(seed);
  let stats = createSimStats({ seed });
  const sim = { enabled, model, config: cfg, preset, seed, time: 0,
    clockAbs: cfg.startHour * 3600, agents: [], calls: [], heat: null,
    card: null };
  let nextId = 1, nextCallId = 1, accumulator = 0, runStartAbs = sim.clockAbs;
  let heat = grid ? new Float64Array(grid.cols * grid.rows) : new Float64Array(0);
  let roomState = new Map(), cleanQueue = [], dischargeQueue = [], imagingQueue = [];
  let pendingArrivals = [], dischargeTimes = [], dischargeDay = -1;
  let nextCarAbs = 0, nextImagingAbs = 0, lastMinute = -1;
  let totals = null, sampled = { n: 0, inside: 0 };
  const freshTotals = () => ({ distanceByRole: {}, nurseVisits: 0, nurseSeconds: 0,
    callsMade: 0, callsAnswered: 0, alarmsMade: 0, alarmsAnswered: 0,
    callWaitsMin: [], alarmWaitsMin: [], dispatchSources: {},
    arrivals: 0, departures: 0, arrivalGroups: [], departureWaitsSec: [],
    discharges: 0, admissions: 0, terminalCleans: 0, medStarts: [],
    maxCleanWaitRooms: 0 });
  totals = freshTotals();

  const hourOf = abs => ((abs / 3600) % 24 + 24) % 24;
  const dayOf = abs => Math.floor(abs / 86400);
  const isDay = abs => { const h = hourOf(abs); return h >= 7 && h < 19; };
  const range = (v, fallback) => {
    if (Array.isArray(v) && v.length >= 2 && v.every(Number.isFinite)) {
      return rng.range(Math.min(v[0], v[1]), Math.max(v[0], v[1]));
    }
    return Number.isFinite(v) ? v : fallback;
  };
  const inWalkable = p => (model.walkable || []).some(s =>
    p[0] >= s.bounds.min[0] && p[0] <= s.bounds.max[0]
    && p[1] >= s.bounds.min[1] && p[1] <= s.bounds.max[1] && wtInSurface(s, p));
  const losWalkable = (a, b) => {
    const dist = wtDist(a, b);
    const steps = Math.max(1, Math.ceil(dist / 1));
    for (let i = 0; i <= steps; i++) {
      const p = [a[0] + ((b[0] - a[0]) * i) / steps, a[1] + ((b[1] - a[1]) * i) / steps];
      if (!inWalkable(p)) return false;
    }
    return true;
  };
  const routeTo = (from, to) => routeOnGrid(grid, from, to, losWalkable);
  const lobbyPoint = () => {
    const cell = nearestWalkableCell(grid, model.lobby.center);
    return cell ? cell.center : grid.bounds.min;
  };
  const elevatorDest = () => elevators.length ? rng.pick(elevators) : null;
  const stationOf = agent => stations[agent.stationIndex || 0] || stations[0] || null;

  function task(placeKind, placeId, purpose, minutes, rule, extra) {
    return Object.assign({ placeKind, placeId: placeId === undefined ? null : placeId,
      purpose, minutes: range(minutes, 5), rule, priority: 0 }, extra || {});
  }
  function resolvePlace(t, agent) {
    if (t.placeKind === 'station') {
      const station = stations[t.placeId] || stationOf(agent);
      return station ? { point: station.point, inside: null, label: station.label } : null;
    }
    if (t.placeKind === 'lobby') return { point: lobbyPoint(), inside: null, label: 'Lobby' };
    if (t.placeKind === 'point') return { point: t.point, inside: null, label: t.purpose };
    if (t.placeKind === 'elevator') {
      const dest = (t.placeId !== null && destById.get(String(t.placeId))) || elevatorDest();
      if (!dest) return { point: lobbyPoint(), inside: null, label: 'Lobby' };
      t.placeId = dest.id;
      return { point: dest.cell, inside: null, label: dest.label, dest };
    }
    const dest = destById.get(String(t.placeId));
    if (!dest) return null;
    return { point: dest.cell, inside: dest.center, label: dest.label, dest };
  }

  function newAgent(role, extra) {
    const agent = Object.assign({ id: role + '-' + (nextId++), role,
      pos: lobbyPoint().slice(), heading: 0, velocity: [0, 0],
      speed: cfg.speeds[role] || 3.5, state: 'dwelling', hidden: false,
      queue: [], current: null, route: [], routeIndex: 0, dwellUntil: 0,
      place: null, teamIndex: 0, stationIndex: 0, assignedRoomIds: [],
      homeRoomId: null, distanceFt: 0, visits: 0, exitAfter: false,
      shiftKey: null, breakDay: -1, medDone: {}, nextRoundingAbs: 0,
      arriveAtReal: 0, carryPatientId: null, subtype: null }, extra || {});
    sim.agents.push(agent);
    return agent;
  }
  function removeAgent(agent) {
    agent.state = 'gone';
    sim.agents = sim.agents.filter(a => a !== agent);
    pendingArrivals = pendingArrivals.filter(a => a !== agent);
  }
  const agentsOf = role => sim.agents.filter(a => a.role === role && a.state !== 'gone');
  const onFloor = () => sim.agents.filter(a => a.state !== 'gone' && a.state !== 'pending');

  function assignNurseRooms() {
    const nurses = agentsOf(generic ? primaryRole : 'nurse');
    nurses.forEach((nurse, i) => {
      const teamRooms = rooms.filter(r => r.teamIndex === nurse.teamIndex);
      const teamNurses = nurses.filter(n => n.teamIndex === nurse.teamIndex);
      const at = teamNurses.indexOf(nurse);
      nurse.assignedRoomIds = teamRooms
        .filter((_, j) => j % Math.max(1, teamNurses.length) === at)
        .map(r => r.id);
      if (!nurse.assignedRoomIds.length && rooms.length) {
        nurse.assignedRoomIds = [rooms[i % rooms.length].id];
      }
    });
  }
  function desiredCounts(abs) {
    const hour = hourOf(abs);
    const day = isDay(abs);
    const counts = cfg.staffing.counts;
    if (generic) {
      const want = {};
      for (const role of preset.roles) {
        want[role] = countAtHour(counts[role], hour)
          ?? (role === primaryRole && rooms.length
            ? Math.max(1, Math.ceil(rooms.length / (day
              ? cfg.staffing.roomsPerNurseDay
              : cfg.staffing.roomsPerNurseNight))) : 0);
      }
      return want;
    }
    const occupied = rooms.filter(r => roomState.get(r.id)?.occupied).length;
    return {
      nurse: countAtHour(counts.nurse, hour) ?? (rooms.length
        ? Math.max(1, Math.ceil(rooms.length
          / (day ? cfg.staffing.roomsPerNurseDay : cfg.staffing.roomsPerNurseNight))) : 0),
      doctor: countAtHour(counts.doctor, hour) ?? (day && occupied
        ? Math.max(1, Math.ceil(occupied / cfg.staffing.patientsPerDoctor)) : 0),
      visitor: countAtHour(counts.visitor, hour) || 0,
      support: countAtHour(counts.support, hour) || 0,
      wheelchair: Math.max(1, Math.floor(cfg.throughput.wheelchairConcurrent) || 1),
    };
  }
  function spawnAgent(role, spread) {
    const counts = agentsOf(role).length;
    const agent = newAgent(role);
    if (role === 'nurse' || (generic && role === primaryRole)) {
      agent.teamIndex = stations.length ? counts % stations.length : 0;
      agent.stationIndex = agent.teamIndex;
      assignNurseRooms();
    }
    if (role === 'visitor') {
      const occupied = rooms.filter(r => roomState.get(r.id)?.occupied);
      agent.homeRoomId = occupied.length ? rng.pick(occupied).id : null;
    }
    if (spread) placeSpread(agent);
    else if (role === 'nurse' || role === 'wheelchair'
      || (generic && role === primaryRole)) {
      const station = stationOf(agent);
      agent.pos = (station ? station.point : lobbyPoint()).slice();
      agent.state = 'dwelling';
      agent.place = { kind: 'station', label: station ? station.label : 'Lobby' };
      agent.dwellUntil = sim.clockAbs + rng.range(0, 300);
    } else {
      // Doctors, visitors and support ride in: groups, one car at a time.
      agent.state = 'pending';
      agent.hidden = true;
      agent.pendingSinceAbs = sim.clockAbs;
      pendingArrivals.push(agent);
    }
    return agent;
  }
  function placeSpread(agent) {
    // A jump respawns that hour's people already spread out: some at
    // stations, some in rooms, some in the lobby, dwell partly spent.
    const roll = rng();
    const occupied = rooms.filter(r => roomState.get(r.id)?.occupied);
    if (agent.role === 'patient') {
      const dest = destById.get(String(agent.homeRoomId));
      agent.pos = dest ? dest.center.slice() : lobbyPoint().slice();
      agent.hidden = true;
      agent.state = 'dwelling';
      agent.place = { kind: 'room', id: agent.homeRoomId, label: dest ? dest.label : 'Room' };
      agent.dwellUntil = sim.clockAbs + rng.range(600, 7200);
      return;
    }
    if (roll < 0.4 && occupied.length && agent.role !== 'wheelchair') {
      const dest = agent.role === 'visitor' && agent.homeRoomId
        ? destById.get(String(agent.homeRoomId)) : rng.pick(occupied);
      agent.pos = dest.center.slice();
      agent.hidden = true;
      agent.state = 'dwelling';
      agent.place = { kind: 'room', id: dest.id, label: dest.label };
      agent.dwellUntil = sim.clockAbs + rng.range(60, 1800);
    } else if (roll < 0.75) {
      const station = stationOf(agent);
      agent.pos = (station ? station.point : lobbyPoint()).slice();
      agent.hidden = false;
      agent.state = 'dwelling';
      agent.place = { kind: 'station', label: station ? station.label : 'Lobby' };
      agent.dwellUntil = sim.clockAbs + rng.range(0, 900);
    } else {
      agent.pos = lobbyPoint().slice();
      agent.hidden = false;
      agent.state = 'dwelling';
      agent.place = { kind: 'lobby', label: 'Lobby' };
      agent.dwellUntil = sim.clockAbs + rng.range(0, 300);
    }
    agent.heading = rng.range(0, Math.PI * 2);
  }
  function reconcile(spread) {
    if (!hospital && !generic && typeof preset.agenda !== 'function') return;
    const want = desiredCounts(sim.clockAbs);
    const roles = generic ? preset.roles
      : ['nurse', 'doctor', 'visitor', 'support', 'wheelchair'];
    for (const role of roles) {
      let have = agentsOf(role).length;
      while (have < want[role]) { spawnAgent(role, spread); have++; }
      if (have > want[role]) {
        const excess = agentsOf(role).slice(want[role]);
        for (const agent of excess) {
          if (agent.state === 'pending') removeAgent(agent);
          else agent.exitAfter = true;
        }
      }
    }
    assignNurseRooms();
  }

  // ---- Role rulebooks: agenda tasks in priority order ----
  // Each task is place, purpose, minutes and rule number. Calls and
  // alarms interrupt through dispatch; the agenda below is the routine.
  function hospitalAgenda(agent) {
    const abs = sim.clockAbs, hour = hourOf(abs), day = isDay(abs);
    const occupied = rooms.filter(r => roomState.get(r.id)?.occupied);
    const assigned = agent.assignedRoomIds
      .map(id => destById.get(String(id))).filter(Boolean)
      .filter(r => roomState.get(r.id)?.occupied);
    const roomTasks = (list, purpose, minutes, rule) =>
      list.map(r => task('room', r.id, purpose, minutes, rule));
    if (agent.role === 'nurse') {
      const shiftStart = day ? 7 : 19;
      const shiftKey = dayOf(abs) + ':' + shiftStart;
      if (agent.shiftKey !== shiftKey && hour >= shiftStart && hour < shiftStart + 1) {
        agent.shiftKey = shiftKey;
        return [task('station', agent.stationIndex, 'handover',
          cfg.tasks.handoverMinutes, 'N1'),
          ...roomTasks(assigned, 'bedside report', cfg.tasks.bedsideReportMinutes, 'N1')];
      }
      if (agent.breakDay !== dayOf(abs) * 2 + (day ? 0 : 1)
        && ((day && hour >= 11 && hour < 14) || (!day && hour >= 1 && hour < 4))
        && rng() < 0.5) {
        agent.breakDay = dayOf(abs) * 2 + (day ? 0 : 1);
        return [task('elevator', null, 'break', cfg.tasks.breakMinutes, 'N6',
          { leaveFloor: true, returnAfter: true })];
      }
      const interval = (day ? cfg.tasks.roundingDayMinutes
        : cfg.tasks.roundingNightMinutes) * 60;
      if (!agent.nextRoundingAbs || abs >= agent.nextRoundingAbs) {
        agent.nextRoundingAbs = abs + interval;
        if (assigned.length) {
          return roomTasks(assigned, 'rounding',
            cfg.tasks.roundingMinutesPerRoom, 'N5');
        }
      }
      // Charting at the team station between rounds. Dispatch can pull
      // a charting nurse up; that is what makes the station staffed.
      return [task('station', agent.stationIndex, 'charting',
        cfg.tasks.chartingMinutes, 'N6')];
    }
    if (agent.role === 'doctor') {
      const list = occupied.filter((_, i) => i % Math.max(1, agentsOf('doctor').length)
        === agentsOf('doctor').indexOf(agent));
      return [...roomTasks(list.slice(0, 6), 'doctor round',
        cfg.tasks.doctorVisitMinutes, 'D1'),
        task('station', agent.stationIndex, 'charting', [5, 10], 'D1')];
    }
    if (agent.role === 'visitor') {
      const roomId = agent.homeRoomId && roomState.get(agent.homeRoomId)?.occupied
        ? agent.homeRoomId : (occupied.length ? rng.pick(occupied).id : null);
      agent.homeRoomId = roomId;
      if (!roomId) return [task('elevator', null, 'leave', 0, 'D1', { leaveFloor: true })];
      return [task('room', roomId, 'visit', cfg.tasks.visitorMinutes, 'D1'),
        task('elevator', null, 'leave', 0, 'D1', { leaveFloor: true })];
    }
    if (agent.role === 'patient') {
      return [task('room', agent.homeRoomId, 'in bed', [60, 180], 'D1'),
        task('lobby', null, 'patient walk', cfg.tasks.patientWalkMinutes, 'D1'),
        task('room', agent.homeRoomId, 'in bed', [60, 180], 'D1')];
    }
    if (agent.role === 'support') {
      // Terminal cleans first: a discharged room waits for no one.
      const clean = cleanQueue[0];
      if (clean && !clean.takenBy) {
        clean.takenBy = agent.id;
        return [task('room', clean.roomId, clean.terminal ? 'terminal clean' : 'room clean',
          clean.terminal ? cfg.tasks.terminalCleanMinutes : cfg.tasks.cleanMinutes,
          'T1', { cleanJob: clean })];
      }
      const tray = cfg.tasks.trayHours.some(h => Math.abs(hour - h) < 0.6);
      if (tray && occupied.length) {
        return roomTasks(occupied.slice(0, 4), 'meal tray', [2, 4], 'D2');
      }
      if (Math.abs(hour - cfg.tasks.labHour) < 0.6 && occupied.length) {
        return roomTasks(occupied.slice(0, 4), 'lab draw', [3, 6], 'D2');
      }
      if (day && occupied.length) {
        const n = Math.round(range(cfg.tasks.supportRoomsPerRound, 5));
        const start = Math.floor(rng() * occupied.length);
        const list = Array.from({ length: Math.min(n, occupied.length) },
          (_, i) => occupied[(start + i) % occupied.length]);
        agent.subtype = rng.pick(['therapist', 'respiratory therapy', 'case manager']);
        return roomTasks(list, agent.subtype + ' visit',
          cfg.tasks.supportVisitMinutes, 'D2');
      }
      const supportDest = (model.destinations || []).find(d => d.kind === 'support');
      if (supportDest) {
        return [task('support', supportDest.id, 'restocking',
          cfg.tasks.restockMinutes, 'D2')];
      }
      return [task('station', agent.stationIndex, 'charting', [5, 10], 'D2')];
    }
    if (agent.role === 'wheelchair') {
      const discharge = dischargeQueue.find(j => !j.takenBy);
      if (discharge) {
        discharge.takenBy = agent.id;
        const trip = range(cfg.throughput.wheelchairTripMinutes, 15);
        return [task('room', discharge.roomId, 'discharge pickup', [3, 5], 'T1',
          { dischargeJob: discharge, tripMinutes: trip, tripStartAbs: abs }),
          task('elevator', null, 'discharge transport', 0, 'T1',
            { dischargeJob: discharge, tripMinutes: trip, tripStartAbs: abs,
              leaveFloor: true })];
      }
      const imaging = imagingQueue.find(j => !j.takenBy);
      const imagingDest = (model.destinations || []).find(d => d.kind === 'imaging')
        || (model.destinations || []).find(d => d.kind === 'support');
      if (imaging && imagingDest) {
        imaging.takenBy = agent.id;
        const trip = range(cfg.throughput.wheelchairTripMinutes, 15);
        return [task('room', imaging.roomId, 'imaging pickup', [2, 4], 'T2',
          { imagingJob: imaging, tripMinutes: trip, tripStartAbs: abs }),
          task(imagingDest.kind, imagingDest.id, 'imaging', [5, 10], 'T2',
            { imagingJob: imaging, tripMinutes: trip, tripStartAbs: abs }),
          task('room', imaging.roomId, 'imaging return', [2, 3], 'T2',
            { imagingJob: imaging })];
      }
      return [task('lobby', null, 'wheelchair wait', [5, 10], 'T2')];
    }
    return [];
  }
  function genericAgenda(agent) {
    const steps = (preset.agenda && preset.agenda[agent.role]) || [];
    const occupied = rooms.filter(r => roomState.get(r.id)?.occupied);
    const pool = occupied.length ? occupied : rooms;
    const out = [];
    for (const step of steps) {
      if (step.place === 'rooms') {
        const list = agent.assignedRoomIds.length
          ? agent.assignedRoomIds.map(id => destById.get(String(id)))
            .filter(Boolean)
          : pool.slice(0, 4);
        for (const room of list.slice(0, 6)) {
          out.push(task('room', room.id, step.purpose, step.minutes,
            step.rule));
        }
      } else if (step.place === 'room') {
        const assigned = agent.assignedRoomIds
          .map(id => destById.get(String(id))).filter(Boolean);
        const room = assigned.length ? rng.pick(assigned)
          : (pool.length ? rng.pick(pool) : null);
        if (room) out.push(task('room', room.id, step.purpose,
          step.minutes, step.rule));
      } else if (step.place === 'support') {
        const dest = (model.destinations || [])
          .find(d => d.kind === 'support' || d.kind === 'imaging');
        if (dest) out.push(task(dest.kind, dest.id, step.purpose,
          step.minutes, step.rule));
        else out.push(task('station', agent.stationIndex, step.purpose,
          step.minutes, step.rule));
      } else if (step.place === 'elevator') {
        out.push(task('elevator', null, step.purpose, step.minutes,
          step.rule, step.leave ? { leaveFloor: true } : {}));
      } else if (step.place === 'lobby') {
        out.push(task('lobby', null, step.purpose, step.minutes, step.rule));
      } else {
        out.push(task('station', agent.stationIndex, step.purpose,
          step.minutes, step.rule));
      }
    }
    return out;
  }
  function agendaFor(agent) {
    if (generic) return genericAgenda(agent);
    if (customPreset && typeof preset.agenda === 'function') {
      return preset.agenda(agent, { config: cfg, model, hour: hourOf(sim.clockAbs),
        task }) || [];
    }
    return hospitalAgenda(agent);
  }

  // ---- Calls, alarms and dispatch ----
  function dispatch(call) {
    const room = destById.get(String(call.roomId));
    if (!room) return false;
    const nurses = agentsOf(generic ? primaryRole : 'nurse').map(n => ({
      id: n.id, stationIndex: n.stationIndex,
      atStation: n.state === 'dwelling' && n.place && n.place.kind === 'station'
        && !n.current?.callId,
      busy: !!(n.current && n.current.callId)
        || n.queue.some(t => t.callId)
        || (n.state === 'dwelling' && n.place && n.place.kind === 'room')
        || n.state === 'pending' || n.state === 'gone',
      assignedRoomIds: n.assignedRoomIds,
    }));
    const stationDistances = stations.map(s => ({
      index: s.index, distance: gridDistance(grid, s.point, room.cell) }));
    const pick = chooseDispatch({ nurses, stations: stationDistances,
      roomId: call.roomId });
    if (!pick) return false;
    const nurse = sim.agents.find(a => a.id === pick.nurseId);
    if (!nurse) return false;
    call.assignedNurseId = nurse.id;
    call.source = pick.source;
    totals.dispatchSources[pick.source] = (totals.dispatchSources[pick.source] || 0) + 1;
    const t = task('room', call.roomId, call.kind === 'alarm' ? 'monitor alarm' : 'nurse call',
      call.kind === 'alarm' ? cfg.alarms.answerMinutes : cfg.calls.answerMinutes,
      call.kind === 'alarm' ? 'N3' : 'N2', { callId: call.id, priority: 10 });
    if (generic) t.purpose = 'call';
    const interruptible = !nurse.current || generic
      || ['charting', 'rounding', 'med pass', 'restocking', 'handover']
        .includes(nurse.current.purpose);
    if (!pick.queued && interruptible && nurse.state !== 'pending') {
      if (nurse.current && nurse.current.purpose !== 'charting') {
        nurse.queue.unshift(nurse.current);
      }
      nurse.current = null;
      nurse.queue.unshift(t);
      startNext(nurse);
    } else {
      nurse.queue.push(t);
      nurse.queue.sort((a, b) => (b.priority || 0) - (a.priority || 0));
    }
    return true;
  }
  function makeCall(kind, roomId) {
    const room = destById.get(String(roomId));
    const call = { id: nextCallId++, kind, roomId, createdAbs: sim.clockAbs,
      state: 'waiting', assignedNurseId: null, source: null,
      pos: room ? room.door.slice() : lobbyPoint() };
    sim.calls.push(call);
    if (kind === 'alarm') totals.alarmsMade++; else totals.callsMade++;
    recordSimEvent(stats, { kind: kind + '-made', group: 'nurse' });
    dispatch(call);
    return call;
  }
  function answerCall(call, nurse) {
    call.state = 'answered';
    call.answeredAbs = sim.clockAbs;
    const waitMin = (sim.clockAbs - call.createdAbs) / 60;
    if (call.kind === 'alarm') {
      totals.alarmsAnswered++;
      totals.alarmWaitsMin.push(waitMin);
    } else {
      totals.callsAnswered++;
      totals.callWaitsMin.push(waitMin);
    }
    recordSimEvent(stats, { kind: call.kind + '-answered', group: 'nurse',
      wait: sim.clockAbs - call.createdAbs });
    sim.calls = sim.calls.filter(c => c !== call);
  }

  // ---- Scheduled events: meds, rounding, discharge, elevators ----
  function scheduleDischarges(day) {
    dischargeDay = day;
    const scaled = cfg.throughput.dischargesPerDay * rooms.length
      / Math.max(1, cfg.throughput.dischargeBeds);
    const count = Math.floor(scaled) + (rng() < scaled % 1 ? 1 : 0);
    dischargeTimes = [];
    for (let i = 0; i < count; i++) {
      const inWindow = rng() < cfg.throughput.dischargeWindowShare;
      const hour = inWindow
        ? rng.range(cfg.throughput.dischargeWindow[0], cfg.throughput.dischargeWindow[1])
        : rng.range(10, 19);
      dischargeTimes.push(day * 86400 + hour * 3600);
    }
    dischargeTimes.sort((a, b) => a - b);
  }
  function minuteEvents() {
    const abs = sim.clockAbs, hour = hourOf(abs), day = dayOf(abs);
    if (generic) {
      // Generic presets keep calls and staffing. Discharge, meds,
      // alarms and cleans are hospital rulebook work.
      for (const room of rooms) {
        const state = roomState.get(room.id);
        if (!state || !state.occupied) continue;
        if (!state.nextCallAbs) {
          state.nextCallAbs = abs
            + exponentialHours(cfg.calls.perPatientDay / 24) * 3600;
        }
        if (abs >= state.nextCallAbs) {
          state.nextCallAbs = abs
            + exponentialHours(cfg.calls.perPatientDay / 24) * 3600;
          makeCall('call', room.id);
        }
      }
      reconcile(false);
      return;
    }
    if (dischargeDay !== day) scheduleDischarges(day);
    while (dischargeTimes.length && dischargeTimes[0] <= abs) {
      dischargeTimes.shift();
      const occupied = rooms.filter(r => roomState.get(r.id)?.occupied
        && !dischargeQueue.some(j => j.roomId === r.id));
      if (occupied.length) dischargeQueue.push({ roomId: rng.pick(occupied).id,
        createdAbs: abs, takenBy: null });
    }
    if (abs >= nextImagingAbs) {
      const perDay = cfg.throughput.imagingTripsPerDay * rooms.length
        / Math.max(1, cfg.throughput.dischargeBeds);
      nextImagingAbs = abs + (perDay > 0 ? rng.range(0.5, 1.5) * 86400 / perDay : 86400);
      const occupied = rooms.filter(r => roomState.get(r.id)?.occupied);
      if (occupied.length && hour >= 7 && hour < 19) {
        imagingQueue.push({ roomId: rng.pick(occupied).id, createdAbs: abs, takenBy: null });
      }
    }
    // Med pass spread over the CMS window: each RN has an own offset,
    // so starts do not spike on the hour.
    for (const nurse of agentsOf('nurse')) {
      for (const medHour of cfg.tasks.medHours) {
        const key = day + ':' + medHour;
        if (nurse.medDone[key]) continue;
        const offsetRng = createSeededRng(String(seed) + ':med:' + nurse.id + ':' + key);
        const offsetMin = offsetRng.range(-cfg.tasks.medWindowMinutes,
          cfg.tasks.medWindowMinutes);
        const at = day * 86400 + medHour * 3600 + offsetMin * 60;
        if (abs >= at && abs < at + 3600) {
          nurse.medDone[key] = true;
          totals.medStarts.push(hourOf(abs));
          const list = nurse.assignedRoomIds
            .map(id => destById.get(String(id))).filter(Boolean)
            .filter(r => roomState.get(r.id)?.occupied);
          nurse.queue.push(...list.map(r => task('room', r.id, 'med pass',
            cfg.tasks.medMinutesPerRoom, 'N4', { priority: 5 })));
          nurse.queue.sort((a, b) => (b.priority || 0) - (a.priority || 0));
        }
      }
    }
    // Nurse calls per occupied room, at the cited rate.
    for (const room of rooms) {
      const state = roomState.get(room.id);
      if (!state || !state.occupied) continue;
      if (!state.nextCallAbs) {
        state.nextCallAbs = abs + exponentialHours(cfg.calls.perPatientDay / 24) * 3600;
      }
      if (abs >= state.nextCallAbs) {
        state.nextCallAbs = abs + exponentialHours(cfg.calls.perPatientDay / 24) * 3600;
        makeCall('call', room.id);
      }
    }
    // Monitor alarms concentrate on a few beds. The prone beds carry a
    // weight that makes their share of alarms match the cited share.
    const monitored = rooms.filter(r => roomState.get(r.id)?.occupied
      && roomState.get(r.id)?.monitored);
    if (monitored.length) {
      if (!sim.nextAlarmAbs) {
        sim.nextAlarmAbs = abs + exponentialHours(
          cfg.alarms.perMonitoredBedDay * monitored.length / 24) * 3600;
      }
      if (abs >= sim.nextAlarmAbs) {
        sim.nextAlarmAbs = abs + exponentialHours(
          cfg.alarms.perMonitoredBedDay * monitored.length / 24) * 3600;
        const proneShare = cfg.alarms.proneShare;
        const weight = proneShare > 0 && proneShare < 1
          ? (cfg.alarms.proneAlarmShare * (1 - proneShare))
            / (proneShare * (1 - cfg.alarms.proneAlarmShare)) : 1;
        let total = 0;
        const weights = monitored.map(r => {
          const w = roomState.get(r.id)?.prone ? weight : 1;
          total += w;
          return w;
        });
        let pick = rng() * total, chosen = monitored[monitored.length - 1];
        for (let i = 0; i < monitored.length; i++) {
          pick -= weights[i];
          if (pick <= 0) { chosen = monitored[i]; break; }
        }
        makeCall('alarm', chosen.id);
      }
    }
    // A terminal clean goes first: it jumps the support queue, it does
    // not wait for a therapist round to end.
    for (const job of cleanQueue.filter(j => !j.takenBy)) {
      const free = agentsOf('support').find(a => a.state !== 'pending'
        && !(a.current && a.current.cleanJob)
        && !a.queue.some(t => t.cleanJob));
      if (!free) break;
      job.takenBy = free.id;
      free.queue.unshift(task('room', job.roomId,
        job.terminal ? 'terminal clean' : 'room clean',
        job.terminal ? cfg.tasks.terminalCleanMinutes : cfg.tasks.cleanMinutes,
        'T1', { cleanJob: job, priority: 8 }));
    }
    totals.maxCleanWaitRooms = Math.max(totals.maxCleanWaitRooms,
      cleanQueue.filter(j => !j.takenBy).length);
    reconcile(false);
  }
  function exponentialHours(ratePerHour) {
    if (!(ratePerHour > 0)) return 24 * 365;
    return -Math.log(1 - rng()) / ratePerHour;
  }
  function elevatorEvents() {
    const abs = sim.clockAbs;
    if (!nextCarAbs) nextCarAbs = abs + range(cfg.elevator.arrivalCarMinutes, 3) * 60;
    const ready = pendingArrivals.filter(a => !a.readyAtAbs || a.readyAtAbs <= abs);
    // Groups of 2-5: one waiting person holds for the next car group,
    // unless they have waited 10 min already.
    const groupReady = ready.length >= cfg.elevator.groupSize[0]
      || ready.some(a => abs - (a.pendingSinceAbs || abs) > 600);
    if (abs < nextCarAbs || !ready.length || !groupReady) return;
    nextCarAbs = abs + range(cfg.elevator.arrivalCarMinutes, 3) * 60;
    // One car at a time: a group of 2-5 steps out together.
    const cap = Math.round(range(cfg.elevator.groupSize, 3));
    const group = ready.slice(0, Math.max(1, cap));
    pendingArrivals = pendingArrivals.filter(a => !group.includes(a));
    totals.arrivalGroups.push(group.length);
    group.forEach((agent, i) => {
      const dest = elevatorDest();
      agent.pos = dest ? dest.cell.slice() : lobbyPoint().slice();
      agent.hidden = false;
      agent.state = 'arriving';
      agent.arriveAtReal = sim.time + i * 1.5;
      agent.place = { kind: 'elevator', label: dest ? dest.label : 'Lobby' };
      totals.arrivals++;
      recordSimEvent(stats, { kind: 'arrival', group: agent.role });
    });
  }

  // ---- Task execution and walking ----
  function startNext(agent) {
    if (agent.state === 'gone' || agent.state === 'pending'
      || agent.state === 'arriving') return;
    if (agent.exitAfter && !agent.queue.some(t => t.callId)) {
      agent.exitAfter = false;
      agent.queue = [task('elevator', null, 'leave', 0, 'D1', { leaveFloor: true })];
    }
    if (!agent.queue.length) {
      // Waiting calls go to the first nurse who comes free.
      if (agent.role === 'nurse' || (generic && agent.role === primaryRole)) {
        const waiting = sim.calls.find(c => c.state === 'waiting' && !c.assignedNurseId);
        if (waiting && dispatch(waiting)) return;
      }
      agent.queue = agendaFor(agent);
    }
    const t = agent.queue.shift();
    if (!t) {
      agent.state = 'dwelling';
      agent.dwellUntil = sim.clockAbs + 300;
      return;
    }
    agent.current = t;
    const place = resolvePlace(t, agent);
    if (!place) { agent.current = null; startNext(agent); return; }
    t.resolved = place;
    if (agent.hidden && place.inside && agent.place
      && String(agent.place.id) === String(t.placeId)) {
      agent.state = 'dwelling';
      agent.dwellUntil = sim.clockAbs + Math.max(0, t.minutes) * 60;
      return;
    }
    const from = agent.hidden && agent.place && agent.place.id
      && destById.get(String(agent.place.id))
      ? destById.get(String(agent.place.id)).cell : agent.pos;
    const route = routeTo(from, place.point);
    agent.route = route ? route.points.slice() : [place.point.slice()];
    // Arrivals use the lobby between the facing banks, not the
    // corridors behind them.
    if (agent.justArrived) {
      agent.justArrived = false;
      const lobby = lobbyPoint();
      if (wtDist(agent.pos, lobby) > 4 && wtDist(place.point, lobby) > 4) {
        const via = routeTo(lobby, place.point);
        if (via) agent.route = [lobby, ...via.points.slice(1)];
      }
    }
    const exiting = agent.hidden && from !== agent.pos;
    if (exiting) agent.route.unshift(from.slice());
    agent.routeIndex = 0;
    // Hidden inside a room until the door cell: sampled visible
    // positions stay inside the walkable outlines.
    agent.hidden = exiting && !inWalkable(agent.pos);
    agent.state = 'walking';
    if (agent.route.length && wtDist(agent.pos, agent.route[0]) < 0.5) agent.routeIndex = 1;
    if (agent.routeIndex >= agent.route.length) arrive(agent);
  }
  function arrive(agent) {
    const t = agent.current;
    if (!t) return;
    const place = t.resolved || resolvePlace(t, agent);
    agent.velocity = [0, 0];
    if (t.callId) {
      const call = sim.calls.find(c => c.id === t.callId);
      if (call) answerCall(call, agent);
    }
    if (((agent.role === 'nurse'
        && ['nurse call', 'monitor alarm', 'med pass', 'rounding', 'bedside report']
          .includes(t.purpose))
      || (generic && agent.role === primaryRole && t.callId))
      && t.placeKind === 'room') {
      agent.visits++;
      totals.nurseVisits++;
      recordSimEvent(stats, { kind: 'room-visit', group: 'nurse' });
    }
    if (t.purpose === 'discharge pickup' || t.purpose === 'imaging pickup') {
      const state = roomState.get(t.placeId);
      if (state && state.patientId) agent.carryPatientId = state.patientId;
    }
    if (t.leaveFloor || t.purpose === 'break') {
      // Departures wait at the car door. Without the wait, the lobby
      // stops being a hot spot.
      let waitSec = range(cfg.elevator.departureWaitSec, 35);
      if (t.tripMinutes && t.tripStartAbs !== undefined) {
        waitSec = Math.max(waitSec,
          t.tripMinutes * 60 - (sim.clockAbs - t.tripStartAbs));
      }
      if (!t.dischargeJob) totals.departureWaitsSec.push(waitSec);
      agent.state = 'waiting';
      agent.hidden = false;
      agent.place = { kind: 'elevator', label: place ? place.label : 'Elevator' };
      agent.dwellUntil = sim.clockAbs + waitSec;
      return;
    }
    if (place && place.inside && t.placeKind !== 'station') {
      agent.pos = place.inside.slice();
      agent.hidden = true;
      agent.place = { kind: t.placeKind, id: t.placeId, label: place.label };
    } else {
      agent.hidden = false;
      agent.place = { kind: t.placeKind, id: t.placeId,
        label: place ? place.label : t.purpose };
    }
    agent.state = 'dwelling';
    let minutes = t.minutes;
    // A wheelchair trip takes its calibrated minutes in all, so the
    // discharge rate per hour matches the source, not the head count.
    if (t.tripMinutes && t.tripStartAbs !== undefined
      && (t.purpose === 'imaging' || t.purpose === 'discharge transport')) {
      const elapsedMin = (sim.clockAbs - t.tripStartAbs) / 60;
      minutes = Math.max(minutes, t.tripMinutes - elapsedMin);
    }
    agent.dwellUntil = sim.clockAbs + Math.max(0, minutes) * 60;
    if (agent.carryPatientId) {
      const patient = sim.agents.find(a => a.id === agent.carryPatientId);
      if (patient && t.purpose !== 'imaging return') {
        patient.pos = agent.pos.slice();
        patient.hidden = true;
        patient.state = 'dwelling';
        patient.dwellUntil = agent.dwellUntil + 60;
      }
    }
  }
  function completeTask(agent) {
    const t = agent.current;
    agent.current = null;
    if (!t) { startNext(agent); return; }
    if (t.leaveFloor || t.purpose === 'break') {
      totals.departures++;
      recordSimEvent(stats, { kind: 'departure', group: agent.role });
      if (t.dischargeJob) {
        // The patient steps in. The wheelchair stays on the floor.
        finishDischarge(agent, t);
        startNext(agent);
        return;
      }
      if (t.returnAfter) {
        agent.state = 'pending';
        agent.hidden = true;
        agent.queue = [];
        agent.readyAtAbs = sim.clockAbs + cfg.tasks.breakMinutes * 60;
        agent.pendingSinceAbs = agent.readyAtAbs;
        pendingArrivals.push(agent);
        return;
      }
      removeAgent(agent);
      return;
    }
    if (t.cleanJob) {
      cleanQueue = cleanQueue.filter(j => j !== t.cleanJob);
      const state = roomState.get(t.cleanJob.roomId);
      if (state) {
        state.needsClean = false;
        if (t.cleanJob.terminal) {
          totals.terminalCleans++;
          recordSimEvent(stats, { kind: 'terminal-clean', group: 'support' });
          admitPatient(t.cleanJob.roomId);
        }
      }
    }
    if (t.purpose === 'imaging return' && agent.carryPatientId) {
      const patient = sim.agents.find(a => a.id === agent.carryPatientId);
      if (patient) {
        patient.hidden = true;
        patient.state = 'dwelling';
        patient.place = { kind: 'room', id: t.placeId, label: 'Room' };
        patient.dwellUntil = sim.clockAbs + rng.range(1800, 7200);
      }
      agent.carryPatientId = null;
      if (t.imagingJob) imagingQueue = imagingQueue.filter(j => j !== t.imagingJob);
    }
    startNext(agent);
  }
  function finishDischarge(agent, t) {
    const job = t.dischargeJob;
    dischargeQueue = dischargeQueue.filter(j => j !== job);
    const state = roomState.get(job.roomId);
    if (state) {
      state.occupied = false;
      state.needsClean = true;
      if (state.patientId) {
        const patient = sim.agents.find(a => a.id === state.patientId);
        if (patient) removeAgent(patient);
        state.patientId = null;
      }
    }
    agent.carryPatientId = null;
    totals.discharges++;
    recordSimEvent(stats, { kind: 'discharge', group: 'wheelchair' });
    // A discharge flags its room. Housekeeping does the terminal
    // clean first, before any admission.
    cleanQueue.unshift({ roomId: job.roomId, terminal: true,
      createdAbs: sim.clockAbs, takenBy: null });
  }
  function admitPatient(roomId) {
    const state = roomState.get(roomId);
    if (!state || state.occupied) return;
    const hour = hourOf(sim.clockAbs);
    const inWindow = hour >= cfg.throughput.admissionWindow[0]
      && hour < cfg.throughput.admissionWindow[1];
    if (!inWindow && hour >= 7 && hour < cfg.throughput.admissionWindow[0]) {
      // Evening ED admissions: the clean room waits for the wave.
      state.admitAtAbs = dayOf(sim.clockAbs) * 86400
        + cfg.throughput.admissionWindow[0] * 3600 + rng.range(0, 3600);
      return;
    }
    state.occupied = true;
    state.nextCallAbs = 0;
    const patient = newAgent('patient', { homeRoomId: roomId });
    state.patientId = patient.id;
    patient.state = 'pending';
    patient.hidden = true;
    patient.queue = [task('room', roomId, 'admission', [30, 60], 'T1')];
    patient.pendingSinceAbs = sim.clockAbs;
    pendingArrivals.push(patient);
    totals.admissions++;
    recordSimEvent(stats, { kind: 'admission', group: 'patient' });
  }

  function moveAgent(agent, dtReal, neighbours) {
    if (agent.state !== 'walking') { agent.velocity = [0, 0]; return; }
    const target = agent.route[agent.routeIndex];
    if (!target) { arrive(agent); return; }
    const to = [target[0] - agent.pos[0], target[1] - agent.pos[1]];
    const dist = Math.hypot(to[0], to[1]);
    if (dist < Math.max(0.6, agent.speed * dtReal)) {
      agent.pos = target.slice();
      if (agent.hidden && inWalkable(agent.pos)) agent.hidden = false;
      agent.routeIndex++;
      if (agent.routeIndex >= agent.route.length) arrive(agent);
      return;
    }
    const goalHeading = Math.atan2(to[1], to[0]);
    const near = neighbours || [];
    const headings = near.length
      ? [chooseAvoidanceHeading({ pos: agent.pos, goalHeading,
          speed: agent.speed, neighbours: near,
          walkableAtPoint: (x, y) => inWalkable([x, y]) }).heading, goalHeading]
      : [goalHeading];
    let moved = false;
    for (const heading of headings) {
      const step = [Math.cos(heading) * agent.speed * dtReal,
        Math.sin(heading) * agent.speed * dtReal];
      const next = [agent.pos[0] + step[0], agent.pos[1] + step[1]];
      // Leaving a room: the hidden segment to the door cell crosses
      // the room, not the corridor. Allow it toward the target.
      const exiting = agent.hidden && !inWalkable(agent.pos)
        && Math.hypot(target[0] - next[0], target[1] - next[1]) < dist;
      if (inWalkable(next) || exiting) {
        agent.distanceFt += Math.hypot(step[0], step[1]);
        totals.distanceByRole[agent.role] = (totals.distanceByRole[agent.role] || 0)
          + Math.hypot(step[0], step[1]);
        agent.pos = next;
        if (agent.hidden && inWalkable(next)) agent.hidden = false;
        agent.heading = heading;
        agent.velocity = [Math.cos(heading) * agent.speed,
          Math.sin(heading) * agent.speed];
        moved = true;
        break;
      }
    }
    if (!moved) agent.velocity = [0, 0];
    if (agent.carryPatientId) {
      const patient = sim.agents.find(a => a.id === agent.carryPatientId);
      if (patient) {
        patient.pos = agent.pos.slice();
        patient.hidden = true;
        patient.state = 'dwelling';
        patient.dwellUntil = sim.clockAbs + 3600;
      }
    }
  }
  function substep(dtReal) {
    const dtSched = dtReal * cfg.clockRate;
    sim.time += dtReal;
    sim.clockAbs += dtSched;
    const minute = Math.floor(sim.clockAbs / 60);
    if (minute !== lastMinute) { lastMinute = minute; minuteEvents(); }
    elevatorEvents();
    for (const agent of sim.agents.slice()) {
      if (agent.state === 'arriving' && sim.time >= agent.arriveAtReal) {
        agent.state = 'dwelling';
        agent.justArrived = true;
        agent.dwellUntil = sim.clockAbs;
        startNext(agent);
      } else if ((agent.state === 'dwelling' || agent.state === 'waiting')
        && sim.clockAbs >= agent.dwellUntil) {
        if (agent.current) completeTask(agent);
        else startNext(agent);
      }
    }
    const visible = onFloor().filter(a => !a.hidden);
    // Only a walking agent steers, and only neighbours inside the fan
    // count. Build that short list, not a copy of the whole floor.
    const neighboursOf = agent => {
      const near = [];
      if (agent.state !== 'walking') return near;
      const x = agent.pos[0], y = agent.pos[1], fan = FOOT_TRAFFIC.avoidFanFt;
      for (const other of visible) {
        if (other === agent) continue;
        const dx = other.pos[0] - x, dy = other.pos[1] - y;
        if (Math.abs(dx) > fan || Math.abs(dy) > fan || Math.hypot(dx, dy) > fan) continue;
        near.push({ pos: other.pos, velocity: other.velocity });
      }
      return near;
    };
    for (const agent of sim.agents.slice()) moveAgent(agent, dtReal, neighboursOf(agent));
    // Heat: time spent per cell, visible people only. The lobby cells
    // are measured where people actually stand.
    for (const agent of onFloor()) {
      if (agent.hidden) continue;
      sampled.n++;
      if (inWalkable(agent.pos)) sampled.inside++;
      const [c, r] = ftCellOf(grid, agent.pos);
      if (c >= 0 && r >= 0 && c < grid.cols && r < grid.rows) {
        heat[ftCellIndex(grid, c, r)] += dtSched;
      }
    }
    totals.nurseSeconds += agentsOf(generic ? primaryRole : 'nurse')
      .filter(a => a.state !== 'pending').length * dtSched;
    for (const room of rooms) {
      const state = roomState.get(room.id);
      if (state && state.admitAtAbs && sim.clockAbs >= state.admitAtAbs
        && !state.occupied && !state.needsClean) {
        state.admitAtAbs = 0;
        admitPatient(room.id);
      }
    }
  }

  // ---- Reset, jump, step and plain-data results ----
  function initRooms() {
    roomState = new Map();
    const order = rooms.slice();
    for (let i = order.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
    const occupiedCount = Math.round(rooms.length * cfg.occupancy);
    const monitoredCount = Math.round(rooms.length * cfg.alarms.monitoredShare);
    const proneCount = Math.round(monitoredCount * cfg.alarms.proneShare);
    order.forEach((room, i) => {
      roomState.set(room.id, { occupied: i < occupiedCount,
        monitored: i < monitoredCount, prone: i < proneCount,
        patientId: null, needsClean: false, nextCallAbs: 0, admitAtAbs: 0 });
    });
    if (generic) return;
    for (const room of rooms) {
      const state = roomState.get(room.id);
      if (!state.occupied) continue;
      const patient = newAgent('patient', { homeRoomId: room.id });
      state.patientId = patient.id;
      patient.pos = room.center.slice();
      patient.hidden = true;
      patient.state = 'dwelling';
      patient.place = { kind: 'room', id: room.id, label: room.label };
      patient.dwellUntil = sim.clockAbs + rng.range(600, 7200);
    }
  }
  function resetInternal(spread) {
    sim.agents = [];
    sim.calls = [];
    sim.time = 0;
    sim.nextAlarmAbs = 0;
    nextId = 1;
    nextCallId = 1;
    accumulator = 0;
    runStartAbs = sim.clockAbs;
    heat = grid ? new Float64Array(grid.cols * grid.rows) : new Float64Array(0);
    sim.heat = heat;
    cleanQueue = [];
    dischargeQueue = [];
    imagingQueue = [];
    pendingArrivals = [];
    dischargeTimes = [];
    dischargeDay = -1;
    nextCarAbs = 0;
    nextImagingAbs = 0;
    lastMinute = -1;
    totals = freshTotals();
    sampled = { n: 0, inside: 0 };
    stats = createSimStats({ seed });
    sim.stats = stats;
    if (!enabled) return;
    initRooms();
    reconcile(spread);
    for (const agent of sim.agents) {
      if (agent.state === 'dwelling' && agent.role !== 'patient' && !spread) {
        agent.dwellUntil = sim.clockAbs + rng.range(0, 120);
      }
    }
  }
  sim.reset = nextSeed => {
    rng = createSeededRng(nextSeed === undefined ? seed : nextSeed);
    sim.clockAbs = cfg.startHour * 3600;
    resetInternal(false);
    return sim.get();
  };
  // Drag the timeline: jump to an hour. That hour's people respawn
  // already spread out. Heat and the card start again at the jump.
  sim.jumpTo = hour => {
    const h = ((Number.isFinite(hour) ? hour : cfg.startHour) % 24 + 24) % 24;
    rng = createSeededRng(String(seed) + ':jump:' + h);
    sim.clockAbs = h * 3600;
    resetInternal(true);
    return sim.get();
  };
  // advance() runs the clock and builds no results. The page calls it on
  // every fixed step; step() also returns get(), which sums the whole card.
  sim.advance = dtReal => {
    if (!enabled || !Number.isFinite(dtReal) || dtReal <= 0) return;
    accumulator += dtReal;
    const sub = FOOT_TRAFFIC.substep;
    while (accumulator >= sub - 1e-9) {
      substep(sub);
      accumulator -= sub;
    }
  };
  sim.step = dtReal => {
    sim.advance(dtReal);
    return sim.get();
  };
  sim.people = () => onFloor().map(a => ({ id: a.id, role: a.role,
    pos: [a.pos[0], a.pos[1], model.floorZ || 0], heading: a.heading,
    hidden: !!a.hidden, state: a.state,
    speed: a.velocity ? Math.hypot(a.velocity[0], a.velocity[1]) : 0,
    distanceFt: a.distanceFt || 0,
    purpose: a.current ? a.current.purpose : null,
    place: a.place ? a.place.label : null }));
  sim.callsList = () => sim.calls.map(c => ({ id: c.id, kind: c.kind,
    roomId: c.roomId, pos: [c.pos[0], c.pos[1], model.floorZ || 0],
    state: c.state, source: c.source, assignedNurseId: c.assignedNurseId,
    color: c.kind === 'alarm' ? '#d97706' : '#c0392b' }));
  function heatSummary() {
    if (!grid) return { scale: 0, lobbyAvg: 0, corridorAvg: 0, hottest: null };
    let lobbySum = 0, lobbyN = 0, corrSum = 0, corrN = 0;
    for (let i = 0; i < heat.length; i++) {
      if (!grid.cells[i]) continue;
      if (grid.kindAt[i] === 'lobby') { lobbySum += heat[i]; lobbyN++; }
      else { corrSum += heat[i]; corrN++; }
    }
    const lobbyAvg = lobbyN ? lobbySum / lobbyN : 0;
    const corridorAvg = corrN ? corrSum / corrN : 0;
    return { scale: heatScale(heat), lobbyAvg, corridorAvg,
      lobbyCells: lobbyN, corridorCells: corrN,
      hottest: lobbyN && lobbyAvg >= corridorAvg ? 'lobby' : 'corridor' };
  }
  sim.heatData = () => {
    const summary = heatSummary();
    const scale = summary.scale || 1;
    return { cols: grid ? grid.cols : 0, rows: grid ? grid.rows : 0,
      bounds: grid ? grid.bounds : null, cellSize: grid ? grid.cellSize : 0,
      scale: summary.scale, lobbyAvg: summary.lobbyAvg,
      corridorAvg: summary.corridorAvg, hottest: summary.hottest,
      values: [...heat].map(v => Math.min(1, v / scale)) };
  };
  const p90 = list => {
    if (!list.length) return null;
    const sorted = list.slice().sort((a, b) => a - b);
    return sorted[Math.ceil(0.9 * sorted.length) - 1];
  };
  const mean = list => (list.length
    ? list.reduce((s, v) => s + v, 0) / list.length : null);
  sim.card = () => {
    const elapsedSec = Math.max(1, sim.clockAbs - runStartAbs);
    const elapsedHours = elapsedSec / 3600;
    const nurses = agentsOf(generic ? primaryRole : 'nurse')
      .filter(a => a.state !== 'pending').length;
    const avgNurses = Math.max(1, totals.nurseSeconds / elapsedSec || nurses || 1);
    const nurseFt = totals.distanceByRole[generic ? primaryRole : 'nurse'] || 0;
    const heatNow = heatSummary();
    const floor = onFloor();
    const nonPatient = floor.filter(a => a.role !== 'patient');
    const inside = nonPatient.filter(a => a.hidden).length;
    return {
      label: cfg.label, preset: preset.id, primaryRole,
      staffMiles12h: (nurseFt / 5280) / avgNurses / elapsedHours * 12,
      staff: nurses, byRole: Object.fromEntries(preset.roles.map(role =>
        [role, agentsOf(role).filter(a => a.state !== 'pending').length])),
      clock: ftHourText(hourOf(sim.clockAbs)), hour: hourOf(sim.clockAbs),
      dayNight: isDay(sim.clockAbs) ? 'day' : 'night',
      elapsedHours,
      nurseMiles12h: (nurseFt / 5280) / avgNurses / elapsedHours * 12,
      benchmarkMiles12h: cfg.benchmark.nurseMiles12h.slice(),
      visitsPerShift: totals.nurseVisits / avgNurses / elapsedHours * 12,
      roomsPerRN: nurses ? rooms.length / nurses : null,
      nurses, rooms: rooms.length,
      callWaitAvgMin: mean(totals.callWaitsMin),
      callWaitP90Min: p90(totals.callWaitsMin),
      alarmWaitAvgMin: mean(totals.alarmWaitsMin),
      callsMade: totals.callsMade, callsAnswered: totals.callsAnswered,
      callsWaiting: sim.calls.filter(c => c.kind === 'call').length,
      alarmsMade: totals.alarmsMade, alarmsAnswered: totals.alarmsAnswered,
      alarmsWaiting: sim.calls.filter(c => c.kind === 'alarm').length,
      dispatchSources: Object.assign({}, totals.dispatchSources),
      discharges: totals.discharges,
      dischargesPerHour: totals.discharges / elapsedHours,
      admissions: totals.admissions, terminalCleans: totals.terminalCleans,
      roomsWaitingClean: cleanQueue.filter(j => !j.takenBy).length,
      maxRoomsWaitingClean: totals.maxCleanWaitRooms,
      arrivals: totals.arrivals, departures: totals.departures,
      arrivalGroups: totals.arrivalGroups.slice(),
      departureWaitAvgSec: mean(totals.departureWaitsSec),
      medStarts: totals.medStarts.slice(),
      peopleOnFloor: floor.length,
      peopleVisible: floor.filter(a => !a.hidden).length,
      insideShare: nonPatient.length ? inside / nonPatient.length : 0,
      sampledInsideShare: sampled.n ? sampled.inside / sampled.n : 1,
      sampledPositions: sampled.n,
      heat: heatNow,
    };
  };
  sim.statsSnapshot = () => {
    const card = sim.card();
    addSimCheck(stats, { id: 'inside-corridor', label: 'Sampled positions inside walkable outlines',
      pass: card.sampledInsideShare >= 0.99, value: card.sampledInsideShare,
      limit: 0.99, unit: 'share' });
    addSimCheck(stats, { id: 'lobby-hottest', label: 'Lobby heat above corridor heat',
      pass: card.heat.lobbyAvg > card.heat.corridorAvg,
      value: card.heat.lobbyAvg, limit: card.heat.corridorAvg, unit: 's/cell' });
    addSimCheck(stats, { id: 'call-wait-p90', label: 'Nurse-call wait p90',
      pass: card.callWaitP90Min === null || card.callWaitP90Min <= 20,
      value: card.callWaitP90Min === null ? 0 : card.callWaitP90Min,
      limit: 20, unit: 'min' });
    const snap = simStatsSnapshot(stats, { time: sim.time,
      steps: Math.round(sim.time / FOOT_TRAFFIC.substep) });
    snap.totals.distanceFt = Object.values(totals.distanceByRole)
      .reduce((s, v) => s + v, 0);
    for (const [role, ft] of Object.entries(totals.distanceByRole)) {
      if (!snap.byGroup[role]) snap.byGroup[role] = { counts: {}, totals: {} };
      snap.byGroup[role].totals.distanceFt = ft;
    }
    snap.card = card;
    return snap;
  };
  sim.rulebook = () => rulebookText(cfg, rooms.length);
  sim.timeline = () => peopleByHour(cfg, rooms.length);
  sim.get = () => {
    const card = sim.card();
    const byRole = {};
    for (const a of onFloor()) byRole[a.role] = (byRole[a.role] || 0) + 1;
    return { enabled, preset: preset.id, label: cfg.label,
      clock: card.clock, hour: card.hour, dayNight: card.dayNight,
      time: sim.time, people: card.peopleOnFloor, visible: card.peopleVisible,
      byRole, calls: sim.callsList(), card,
      stations: stations.map(s => ({ id: s.id, label: s.label, point: s.point,
        team: s.team || null, source: s.source || 'k-means',
        surfaceId: s.surfaceId, rooms: s.rooms.map(r => r.number) })),
      teams: (model.teams || []).map(t => ({ id: t.id, label: t.label || null,
        center: t.center, rooms: t.rooms.map(r => r.number) })),
      noDoor: model.noDoor || [], filteredLines: model.filteredLines || 0,
      stats: sim.statsSnapshot() };
  };
  resetInternal(false);
  return sim;
}

// ---- Entourage figures (issue #323) ----
// Neutral standing figures, rigged in the vertex shader and dressed by
// role, drawn instanced. SkinnedMesh does not instance, so each vertex
// holds a rig attribute and each instance holds a gait attribute (phase
// from the ground covered, amplitude from speed). The colour material
// and the shadow depth material share one deformation. Any pass that
// renders with an override material (AO, outlines, picking, a depth
// pre-pass) must apply the same deformation or leave the figures out:
// an AO pass that drew the rest pose left a still ghost behind every
// walker in the pilot. Roles live in data, so any figure can take any
// role; no avatar library is bundled. See references/entourage.md.
// Figure local frame: x forward, y to the left, z up, feet at z = 0.
// Units are feet, the viewer frame. The pure logic is here; the page
// builds the instanced meshes from it.

export const ENTOURAGE = {
  heightFt: 5.7,          // default standing figure height
  crotch: 0.47,           // joint heights as a share of figure height,
  hipPivot: 0.50,         // measured on the pilot meshes (issue #323)
  knee: 0.28,
  armpit: 0.72,           // below this, each arm is its own connected piece
  thighDeg: 23,           // thigh swing, plus and minus
  kneeMinDeg: 6,          // knee bend range; the peak is in the swing
  kneeMaxDeg: 60,
  ankleDeg: 18,           // toe lift in the swing
  armDeg: 15,             // arm swing, against the same-side leg
  elbowBaseDeg: 12,       // elbow bend, more on the forward swing
  elbowExtraDeg: 20,
  riseFt: 0.06,           // body rise at mid-stance
  strideFt: 4.8,          // ground covered per full gait cycle
  fullSpeedFtS: 4.4,      // speed at which the gait amplitude reaches 1
  looks: 3,               // seeded looks per figure and role (variant cap)
  maxFull: 100,           // full figures drawn at once (the budget below)
  fullDistFt: 160,        // nearer than this: full rigged figure
  simpleDistFt: 420,      // nearer than this: simple figure; else a dot
};

// Role colours, picked by hue distance (issue #323): nurse navy, doctor
// white, patient rose, visitor orange, support green, wheelchair gold.
// Navy next to a light-blue gown was confused at plan scale, and a
// purple wheelchair clashed with the violet interface accent, so the
// accent hue stays reserved for the interface and no role uses it.
// This is the design exception to the gray-only viewer, as the minimap
// role dots already are: a gray figure does not read by role.
export const INTERFACE_ACCENT = '#7d3c98'; // violet: interface only
export const ROLE_PALETTES = {
  nurse: { primary: '#1b3a6b', torso: '#1b3a6b', arm: '#1b3a6b', leg: '#16305a', hips: '#16305a', shoe: '#e8e8e4' },
  doctor: { primary: '#f2f2ee', torso: '#f2f2ee', arm: '#f2f2ee', leg: '#2e3440', hips: '#2e3440', shoe: '#3a3a38' },
  patient: { primary: '#d98a9e', torso: '#d98a9e', arm: '#d98a9e', leg: '#e3b3c0', hips: '#d98a9e', shoe: '#f4f4f1' },
  visitor: { primary: '#e07b24', torso: '#e07b24', arm: '#e07b24', leg: '#4a5a6a', hips: '#4a5a6a', shoe: '#5a4632' },
  support: { primary: '#2e7d4f', torso: '#2e7d4f', arm: '#2e7d4f', leg: '#26543a', hips: '#26543a', shoe: '#3a3a38' },
  wheelchair: { primary: '#c9a227', torso: '#8a6d1f', arm: '#8a6d1f', leg: '#4a4a48', hips: '#4a4a48',
    shoe: '#3a3a38', seat: '#6b6b68', back: '#6b6b68', frame: '#c9a227', wheel: '#c9a227', caster: '#9a9a96' },
  worker: { primary: '#2471a3', torso: '#2471a3', arm: '#2471a3', leg: '#2e3440', hips: '#2e3440', shoe: '#3a3a38' },
  teacher: { primary: '#148f77', torso: '#148f77', arm: '#148f77', leg: '#2e3440', hips: '#2e3440', shoe: '#3a3a38' },
  student: { primary: '#b7950b', torso: '#b7950b', arm: '#b7950b', leg: '#4a5a6a', hips: '#4a5a6a', shoe: '#f4f4f1' },
  researcher: { primary: '#f2f2ee', torso: '#f2f2ee', arm: '#f2f2ee', leg: '#148f77', hips: '#148f77', shoe: '#3a3a38' },
  technician: { primary: '#ca6f1e', torso: '#ca6f1e', arm: '#ca6f1e', leg: '#4a4a48', hips: '#4a4a48', shoe: '#3a3a38' },
  staff: { primary: '#922b21', torso: '#922b21', arm: '#922b21', leg: '#2e3440', hips: '#2e3440', shoe: '#3a3a38' },
  passenger: { primary: '#5d6d7e', torso: '#5d6d7e', arm: '#5d6d7e', leg: '#3a3a38', hips: '#3a3a38', shoe: '#f4f4f1' },
  person: { primary: '#6b6b68', torso: '#6b6b68', arm: '#6b6b68', leg: '#3a3a38', hips: '#3a3a38', shoe: '#2e2e2c' },
};
// Visitor outfits vary by seed inside the orange family, clear of the
// staff, patient and interface hues.
const VISITOR_TOPS = ['#e07b24', '#d96c1e', '#e8912d'];
const SKIN_TONES = ['#f1c8a5', '#e0ac82', '#c68863', '#a0663f', '#7a4a2b', '#5a3520'];
const HAIR_COLORS = ['#2b2118', '#4a3220', '#7a5a34', '#b08d57', '#9a9a96', '#3a3a38'];

export function rolePalette(role) {
  return ROLE_PALETTES[String(role || 'person')] || ROLE_PALETTES.person;
}

// Hue of a '#rrggbb' colour in degrees, or null for a gray.
export function hexHue(hex) {
  const n = parseInt(String(hex).slice(1), 16);
  const r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  if (max - min < 0.04) return null;
  let h;
  if (max === r) h = ((g - b) / (max - min)) % 6;
  else if (max === g) h = (b - r) / (max - min) + 2;
  else h = (r - g) / (max - min) + 4;
  return ((h * 60) + 360) % 360;
}
export function hueDistance(a, b) {
  const ha = hexHue(a), hb = hexHue(b);
  if (ha === null || hb === null) return 180; // a gray reads apart from a hue
  const d = Math.abs(ha - hb) % 360;
  return Math.min(d, 360 - d);
}
function hexToLinearRgb(hex) {
  const n = parseInt(String(hex).slice(1), 16);
  return [16, 8, 0].map(shift => {
    const c = ((n >> shift) & 255) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
}

function figureHash(text) {
  let h = 2166136261;
  for (const ch of String(text)) h = Math.imul(h ^ ch.codePointAt(0), 16777619) >>> 0;
  return h;
}
// One seeded look: skin, hair and (for visitors) the top shade. The
// look index caps the variant count; the seed picks inside the look.
export function figureLookByIndex(role, look) {
  const index = Math.max(0, Math.floor(look) || 0);
  const rng = createSeededRng('figure-look:' + String(role || 'person') + ':' + index);
  return { look: index, skin: rng.pick(SKIN_TONES), hair: rng.pick(HAIR_COLORS),
    top: String(role) === 'visitor' ? VISITOR_TOPS[index % VISITOR_TOPS.length] : null };
}
export function figureLook(role, seed, looks) {
  const count = Math.max(1, Math.min(8, Math.floor(looks) || ENTOURAGE.looks));
  const look = figureHash(String(role || 'person') + ':' + String(seed)) % count;
  return figureLookByIndex(role, look);
}
export function figureVariantKey(figure, role, look) {
  return String(figure) + '|' + String(role || 'person') + '|' + look;
}
// Which neutral figure a person gets. The role never picks the figure
// (except the wheelchair, which is equipment, not a look): the seed
// does, so any figure can take any role.
export function figureForPerson(person, figures) {
  if (person && person.figure) return String(person.figure);
  if (person && person.role === 'wheelchair') return 'wheelchair';
  const list = (figures && figures.length ? figures : ['standing-a', 'standing-b'])
    .filter(f => f !== 'wheelchair');
  return list[figureHash(person ? person.id : '') % list.length];
}

// Connected pieces of an indexed mesh, by shared vertices. With
// `belowZ`, only triangles fully at or below that height count, which
// is how the arms separate from the body below the armpit.
export function connectedPieces(indices, vertexCount, belowZ, positions) {
  const parent = new Int32Array(vertexCount).map((_, i) => i);
  const find = i => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const union = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) parent[rb] = ra; };
  const active = new Uint8Array(vertexCount);
  for (let t = 0; t + 2 < indices.length; t += 3) {
    const tri = [indices[t], indices[t + 1], indices[t + 2]];
    if (belowZ !== undefined && positions
        && tri.some(v => positions[v * 3 + 2] > belowZ)) continue;
    tri.forEach(v => { active[v] = 1; });
    union(tri[0], tri[1]); union(tri[1], tri[2]);
  }
  if (positions) { // weld duplicate vertices (box corners, split seams)
    const seen = new Map();
    for (let v = 0; v < vertexCount; v++) {
      if (!active[v]) continue;
      const key = [0, 1, 2].map(k => Math.round(positions[v * 3 + k] * 10000)).join(',');
      if (seen.has(key)) union(seen.get(key), v); else seen.set(key, v);
    }
  }
  const pieces = new Map();
  for (let v = 0; v < vertexCount; v++) {
    if (!active[v]) continue;
    const root = find(v);
    if (!pieces.has(root)) pieces.set(root, []);
    pieces.get(root).push(v);
  }
  return [...pieces.values()].sort((a, b) => b.length - a.length);
}

function figureBounds(positions) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < positions.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      min[k] = Math.min(min[k], positions[i + k]);
      max[k] = Math.max(max[k], positions[i + k]);
    }
  }
  return { min, max, height: Math.max(0.01, max[2] - min[2]) };
}
function pieceStats(positions, piece) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  const mean = [0, 0, 0];
  for (const v of piece) {
    for (let k = 0; k < 3; k++) {
      const c = positions[v * 3 + k];
      min[k] = Math.min(min[k], c); max[k] = Math.max(max[k], c); mean[k] += c;
    }
  }
  return { size: piece.length, min, max, mean: mean.map(s => s / piece.length) };
}

// Segment a figure mesh for clothing and rigging: height bands plus
// connected pieces. Returns one label per vertex (hair, head, neck,
// torso, arm, hand, hips, leg, shoe; seat, back, frame, wheel and
// caster on a wheelchair), the measured joints, and which vertices
// belong to an arm piece. Arms come from connectivity below the
// armpit: each arm is its own piece there and the body is the largest
// piece. When no arm piece separates (arms touching the body), the
// arms stay still and `armsFound` says so.
export function segmentFigure(mesh) {
  const positions = mesh.positions, indices = mesh.indices;
  const n = positions.length / 3;
  const bounds = figureBounds(positions);
  const H = bounds.height, z0 = bounds.min[2];
  const rel = v => (positions[v * 3 + 2] - z0) / H;
  const kind = mesh.kind === 'wheelchair' ? 'wheelchair' : 'standing';
  const labels = new Array(n).fill('torso');
  const armSide = new Int8Array(n); // +1 left, -1 right, 0 not an arm
  const pieces = connectedPieces(indices, n, undefined, positions);
  const pieceOf = new Int32Array(n).fill(-1);
  pieces.forEach((piece, i) => piece.forEach(v => { pieceOf[v] = i; }));
  const stats = pieces.map(piece => pieceStats(positions, piece));
  const joints = {
    heightFt: H, baseZ: z0,
    crotchZ: z0 + ENTOURAGE.crotch * H, hipZ: z0 + ENTOURAGE.hipPivot * H,
    kneeZ: z0 + ENTOURAGE.knee * H, armpitZ: z0 + ENTOURAGE.armpit * H,
    ankleZ: z0 + 0.06 * H, shoulder: {}, elbow: {}, armsFound: false,
  };
  if (kind === 'wheelchair') {
    pieces.forEach((piece, i) => {
      const s = stats[i];
      const thinY = (s.max[1] - s.min[1]) < 0.08 * H;
      const lateral = Math.abs(s.mean[1]) > 0.12 * H;
      let label = null;
      if (lateral && (s.max[2] - z0) < 0.2 * H && (s.max[2] - s.min[2]) > 0.07 * H) label = 'caster';
      else if (lateral && (s.max[2] - z0) < 0.55 * H && (s.max[0] - s.min[0]) > 0.3 * H) label = 'wheel';
      else if (lateral && thinY) label = 'frame';
      else if (s.mean[0] < -0.08 * H && (s.max[2] - s.min[2]) > 0.25 * H
          && rel(piece[0]) < 0.85) label = 'back';
      else if ((s.max[2] - s.min[2]) < 0.06 * H && (s.max[0] - s.min[0]) > 0.2 * H
          && s.mean[2] < z0 + 0.5 * H) label = 'seat';
      if (label) piece.forEach(v => { labels[v] = label; });
    });
    for (let v = 0; v < n; v++) {
      if (labels[v] !== 'torso') continue;
      const r = rel(v), y = positions[v * 3 + 1];
      if (r > 0.92 && positions[v * 3] < 0) labels[v] = 'hair';
      else if (r > 0.8) labels[v] = 'head';
      else if (r < 0.08) labels[v] = 'shoe';
      else if (Math.abs(y) > 0.17 * H && r < 0.82 && r > 0.4) labels[v] = 'arm';
      else if (r < 0.48) labels[v] = 'leg';
      else if (r < 0.58) labels[v] = 'hips';
    }
    return { labels, armSide, joints, bounds, kind, pieces: stats };
  }
  // Arms by connectivity below the armpit.
  const below = connectedPieces(indices, n, joints.armpitZ, positions);
  const armPieces = [];
  for (const piece of below) {
    const s = pieceStats(positions, piece);
    const top = (s.max[2] - z0) / H, bottom = (s.min[2] - z0) / H;
    if (top > 0.56 && bottom > 0.28 && bottom < 0.55
        && Math.abs(s.mean[1]) > 0.09 * H && piece.length < n * 0.4) {
      armPieces.push({ piece, side: s.mean[1] > 0 ? 1 : -1, stats: s });
    }
  }
  // One arm per side: keep the largest candidate on each side.
  for (const side of [1, -1]) {
    const candidates = armPieces.filter(a => a.side === side)
      .sort((a, b) => b.piece.length - a.piece.length);
    if (!candidates.length) continue;
    const arm = candidates[0];
    joints.armsFound = true;
    arm.piece.forEach(v => { armSide[v] = side; });
    // A hand modelled as its own piece joins the arm on its side.
    pieces.forEach((piece, i) => {
      const s = stats[i];
      if (Math.sign(s.mean[1]) === side && Math.abs(s.mean[1]) > 0.12 * H
          && (s.max[2] - z0) / H < 0.5 && (s.min[2] - z0) / H > 0.3
          && piece.length < n * 0.2) piece.forEach(v => { armSide[v] = side; });
    });
    const key = side > 0 ? 'left' : 'right';
    const fullPiece = pieces[pieceOf[arm.piece[0]]] || arm.piece;
    const topVerts = fullPiece.filter(v => rel(v) > ENTOURAGE.armpit - 0.04);
    const band = fullPiece.filter(v => rel(v) > 0.54 && rel(v) < 0.62);
    const centroid = list => list.length
      ? [0, 1, 2].map(k => list.reduce((s, v) => s + positions[v * 3 + k], 0) / list.length)
      : arm.stats.mean.slice();
    joints.shoulder[key] = centroid(topVerts);
    joints.shoulder[key][2] = Math.max(joints.shoulder[key][2], joints.armpitZ);
    joints.elbow[key] = centroid(band.length ? band : arm.piece);
  }
  // Hair piece: a small top piece set back from the face, when the
  // mesh holds one. A one-piece figure falls back to the top band.
  const hairPieces = new Set();
  pieces.forEach((piece, i) => {
    const s = stats[i];
    if (i > 0 && (s.min[2] - z0) / H > 0.78 && s.mean[0] < -0.02 * H
        && piece.length < n * 0.25) hairPieces.add(i);
  });
  for (let v = 0; v < n; v++) {
    const r = rel(v), y = positions[v * 3 + 1];
    if (hairPieces.has(pieceOf[v])) { labels[v] = 'hair'; continue; }
    if (armSide[v]) { labels[v] = r < 0.44 ? 'hand' : 'arm'; continue; }
    if (r > 0.95 && positions[v * 3] < 0) labels[v] = 'hair';
    else if (r > 0.86) labels[v] = 'head';
    else if (r > 0.82 && Math.abs(y) < 0.05 * H) labels[v] = 'neck';
    else if (r < 0.055) labels[v] = 'shoe';
    else if (r < ENTOURAGE.crotch) labels[v] = 'leg';
    else if (r < 0.58) labels[v] = 'hips';
    else labels[v] = 'torso';
  }
  return { labels, armSide, joints, bounds, kind, pieces: stats };
}

// Rig attributes per vertex, packed for the shader:
//   aRig  = [leg weight, leg side, shin weight, arm weight]
//   aRig2 = [arm side, elbow weight, ankle weight, 0]
// The leg weight fades over the hips and is full below the crotch.
// The shin weight is full below the knee. The arm weight fades at the
// shoulder and the elbow weight below the elbow. A wheelchair figure
// holds still: every weight is 0. The modelled normals stay as they
// are; nothing here recomputes them (that gives flat shading).
export function rigFigureMesh(mesh, segment) {
  const seg = segment || segmentFigure(mesh);
  const positions = mesh.positions;
  const n = positions.length / 3;
  const { heightFt: H, baseZ: z0 } = seg.joints;
  const rig = new Float32Array(n * 4), rig2 = new Float32Array(n * 4);
  const fade = (r, top, bottom) => {
    const t = Math.max(0, Math.min(1, (top - r) / Math.max(1e-6, top - bottom)));
    return t * t * (3 - 2 * t);
  };
  if (seg.kind !== 'wheelchair') {
    for (let v = 0; v < n; v++) {
      const r = (positions[v * 3 + 2] - z0) / H;
      const y = positions[v * 3 + 1];
      const lateral = Math.max(0, Math.min(1, Math.abs(y) / (0.045 * H)));
      const legW = seg.armSide[v] ? 0 : fade(r, 0.58, ENTOURAGE.crotch) * lateral;
      rig[v * 4] = legW;
      rig[v * 4 + 1] = y >= 0 ? 1 : -1;
      rig[v * 4 + 2] = legW * fade(r, ENTOURAGE.knee + 0.05, ENTOURAGE.knee - 0.03);
      rig2[v * 4 + 2] = legW * fade(r, 0.09, 0.045);
      if (seg.armSide[v]) {
        const key = seg.armSide[v] > 0 ? 'left' : 'right';
        const shoulderR = seg.joints.shoulder[key]
          ? (seg.joints.shoulder[key][2] - z0) / H : ENTOURAGE.armpit;
        const elbowR = seg.joints.elbow[key]
          ? (seg.joints.elbow[key][2] - z0) / H : 0.58;
        rig[v * 4 + 3] = fade(r, shoulderR + 0.03, shoulderR - 0.06);
        rig2[v * 4] = seg.armSide[v];
        rig2[v * 4 + 1] = fade(r, elbowR + 0.04, elbowR - 0.04);
      }
    }
  }
  return { rig, rig2, segment: seg };
}

// Clothing by role as vertex colours. One colour buffer per figure,
// role and look; the position, normal and rig buffers are shared, so
// only the colours cost memory per variant.
export function figureColors(segment, role, lookIndex) {
  const palette = rolePalette(role);
  const look = figureLookByIndex(role, lookIndex);
  const colors = new Float32Array(segment.labels.length * 3);
  const byLabel = {
    hair: look.hair, head: look.skin, neck: look.skin, hand: look.skin,
    torso: look.top || palette.torso, arm: look.top || palette.arm,
    hips: palette.hips, leg: palette.leg, shoe: palette.shoe,
    seat: palette.seat || '#6b6b68', back: palette.back || '#6b6b68',
    frame: palette.frame || palette.primary, wheel: palette.wheel || palette.primary,
    caster: palette.caster || '#9a9a96',
  };
  const linear = {};
  for (const [label, hex] of Object.entries(byLabel)) linear[label] = hexToLinearRgb(hex);
  segment.labels.forEach((label, v) => {
    const rgb = linear[label] || linear.torso;
    colors.set(rgb, v * 3);
  });
  return { colors, look };
}

// Gait: phase from the ground covered, amplitude from speed. A still
// person holds the standing pose (amplitude 0). The standing figure
// is the walker; a baked walking pose plus a rig bends a knee back.
// Never fake a gait by mirroring: a negative scale flips the normals
// and the light jumps each step.
export function gaitPhase(distanceFt, strideFt) {
  const stride = Number.isFinite(strideFt) && strideFt > 0 ? strideFt : ENTOURAGE.strideFt;
  return ((Number.isFinite(distanceFt) ? distanceFt : 0) / stride) * Math.PI * 2;
}
export function gaitAmplitude(speedFtS) {
  const speed = Number.isFinite(speedFtS) ? Math.abs(speedFtS) : 0;
  if (speed < 0.2) return 0;
  const t = Math.min(1, speed / ENTOURAGE.fullSpeedFtS);
  return t * t * (3 - 2 * t);
}
// One gait pose in radians (rise in feet). Phase 0: the left leg
// passes under the body in its swing, knee bent most; the right leg
// is at mid-stance and the body is at its highest. The shader holds
// the same formulas; the tests hold the two together.
export function gaitPose(phase, amplitude) {
  const a = Math.max(0, Math.min(1, Number.isFinite(amplitude) ? amplitude : 0));
  const s = Math.sin(phase), c = Math.cos(phase);
  const knee = swing => a * (ENTOURAGE.kneeMinDeg
    + (ENTOURAGE.kneeMaxDeg - ENTOURAGE.kneeMinDeg) * Math.max(0, swing) ** 1.5) * DEG;
  const elbow = forward => a * (ENTOURAGE.elbowBaseDeg
    + ENTOURAGE.elbowExtraDeg * Math.max(0, forward)) * DEG;
  return {
    thighLeft: a * ENTOURAGE.thighDeg * DEG * s,
    thighRight: -a * ENTOURAGE.thighDeg * DEG * s,
    kneeLeft: knee(c), kneeRight: knee(-c),
    ankleLeft: a * ENTOURAGE.ankleDeg * DEG * Math.max(0, c),
    ankleRight: a * ENTOURAGE.ankleDeg * DEG * Math.max(0, -c),
    armLeft: -a * ENTOURAGE.armDeg * DEG * s,
    armRight: a * ENTOURAGE.armDeg * DEG * s,
    elbowLeft: elbow(-s), elbowRight: elbow(s),
    rise: a * ENTOURAGE.riseFt * (0.5 + 0.5 * Math.cos(2 * phase)),
  };
}
function swingRotate(p, pivot, angle, weight) {
  if (!weight || !angle) return p;
  const dx = p[0] - pivot[0], dz = p[2] - pivot[2];
  const cos = Math.cos(angle), sin = Math.sin(angle);
  return [p[0] + weight * (dx * cos - dz * sin - dx), p[1],
    p[2] + weight * (dx * sin + dz * cos - dz)];
}
// The shader deformation, in plain code, for tests and side views:
// shin about the knee, then leg about the hip; forearm about the
// elbow, then arm about the shoulder; toe lift about the ankle; the
// body rises at mid-stance. Positive angles swing a limb forward.
export function deformFigureVertex(position, rig, rig2, joints, pose) {
  let p = position.slice();
  const left = rig[1] > 0;
  const thigh = left ? pose.thighLeft : pose.thighRight;
  const knee = left ? pose.kneeLeft : pose.kneeRight;
  const ankle = left ? pose.ankleLeft : pose.ankleRight;
  const hipPivot = [0, position[1], joints.hipZ];
  const kneePivot = [0, position[1], joints.kneeZ];
  p = swingRotate(p, [0, position[1], joints.ankleZ], ankle, rig2[2]);
  p = swingRotate(p, kneePivot, -knee, rig[2]);
  p = swingRotate(p, hipPivot, thigh, rig[0]);
  if (rig[3] > 0 && rig2[0]) {
    const key = rig2[0] > 0 ? 'left' : 'right';
    const shoulder = joints.shoulder[key] || [0, position[1], joints.armpitZ];
    const elbow = joints.elbow[key] || [0, position[1], joints.baseZ + 0.58 * joints.heightFt];
    const arm = rig2[0] > 0 ? pose.armLeft : pose.armRight;
    const bend = rig2[0] > 0 ? pose.elbowLeft : pose.elbowRight;
    p = swingRotate(p, elbow, bend, rig2[1]);
    p = swingRotate(p, shoulder, arm, rig[3]);
  }
  p[2] += pose.rise * (1 - 0.7 * rig[0]);
  return p;
}

// The one deformation, as GLSL. The colour material and the shadow
// depth material both take this chunk, so shadows walk with the
// figure. Uniforms hold the measured joints of the figure variant.
export const FIGURE_SHADER_HEAD = [
  'attribute vec4 aRig;',
  'attribute vec4 aRig2;',
  'attribute vec2 aGait;',
  'uniform vec4 uFigureJoints;', // hip z, knee z, ankle z, armpit z
  'uniform vec3 uShoulderLeft;',
  'uniform vec3 uShoulderRight;',
  'uniform vec3 uElbowLeft;',
  'uniform vec3 uElbowRight;',
  'vec3 amSwing(vec3 p, vec3 pivot, float angle, float weight) {',
  '  float c = cos(angle); float s = sin(angle);',
  '  vec2 d = vec2(p.x - pivot.x, p.z - pivot.z);',
  '  vec2 r = vec2(d.x * c - d.y * s, d.x * s + d.y * c);',
  '  p.x += weight * (r.x - d.x);',
  '  p.z += weight * (r.y - d.y);',
  '  return p;',
  '}',
  'void amFigureDeform(inout vec3 p, inout vec3 n) {',
  '  float phase = aGait.x;',
  '  float amp = clamp(aGait.y, 0.0, 1.0);',
  '  float s = sin(phase); float c = cos(phase);',
  '  float side = aRig.y;',
  '  float thigh = amp * ' + (ENTOURAGE.thighDeg * Math.PI / 180).toFixed(5) + ' * s * side;',
  '  float swing = c * side;',
  '  float knee = amp * (' + (ENTOURAGE.kneeMinDeg * Math.PI / 180).toFixed(5)
    + ' + ' + ((ENTOURAGE.kneeMaxDeg - ENTOURAGE.kneeMinDeg) * Math.PI / 180).toFixed(5)
    + ' * pow(max(swing, 0.0), 1.5));',
  '  float ankle = amp * ' + (ENTOURAGE.ankleDeg * Math.PI / 180).toFixed(5) + ' * max(swing, 0.0);',
  '  vec3 hipPivot = vec3(0.0, p.y, uFigureJoints.x);',
  '  vec3 kneePivot = vec3(0.0, p.y, uFigureJoints.y);',
  '  vec3 anklePivot = vec3(0.0, p.y, uFigureJoints.z);',
  '  p = amSwing(p, anklePivot, ankle, aRig2.z);',
  '  p = amSwing(p, kneePivot, -knee, aRig.z);',
  '  n = amSwing(n, vec3(0.0), -knee, aRig.z);',
  '  p = amSwing(p, hipPivot, thigh, aRig.x);',
  '  n = amSwing(n, vec3(0.0), thigh, aRig.x);',
  '  if (aRig.w > 0.0 && aRig2.x != 0.0) {',
  '    float armSide = aRig2.x;',
  '    vec3 shoulder = armSide > 0.0 ? uShoulderLeft : uShoulderRight;',
  '    vec3 elbow = armSide > 0.0 ? uElbowLeft : uElbowRight;',
  '    float arm = -amp * ' + (ENTOURAGE.armDeg * Math.PI / 180).toFixed(5) + ' * s * armSide;',
  '    float bend = amp * (' + (ENTOURAGE.elbowBaseDeg * Math.PI / 180).toFixed(5)
    + ' + ' + (ENTOURAGE.elbowExtraDeg * Math.PI / 180).toFixed(5)
    + ' * max(-s * armSide, 0.0));',
  '    p = amSwing(p, elbow, bend, aRig2.y);',
  '    n = amSwing(n, vec3(0.0), bend, aRig2.y);',
  '    p = amSwing(p, shoulder, arm, aRig.w);',
  '    n = amSwing(n, vec3(0.0), arm, aRig.w);',
  '  }',
  '  float rise = amp * ' + ENTOURAGE.riseFt.toFixed(3) + ' * (0.5 + 0.5 * cos(2.0 * phase));',
  '  p.z += rise * (1.0 - 0.7 * aRig.x);',
  '}',
].join('\n');

// Level of detail by distance and count. The budget: 100 full figures
// at a steady frame. A procedural figure holds about 1,200 triangles,
// so 100 figures hold about 120k triangles in at most one draw call
// per figure, role and look variant present (looks cap the variants).
// Past the full count, or past the full distance, a person draws as a
// simple figure; far away, as a dot. Measure again on a real GPU:
// the headless tests hold the counts, not the frame rate.
export const FIGURE_BUDGET = {
  maxFull: ENTOURAGE.maxFull, trianglesPerFigure: 1600,
  trianglesAtBudget: ENTOURAGE.maxFull * 1600, looks: ENTOURAGE.looks,
};
export function figuresConfig(data, overrides) {
  const fromFile = data && typeof data === 'object' && data.simulation
    && typeof data.simulation === 'object' && data.simulation.figures
    && typeof data.simulation.figures === 'object' && !Array.isArray(data.simulation.figures)
    ? data.simulation.figures : {};
  const merged = { ...fromFile, ...(overrides && typeof overrides === 'object' ? overrides : {}) };
  const num = (v, fallback, lo, hi) => Number.isFinite(v)
    ? Math.max(lo, Math.min(hi, v)) : fallback;
  return {
    enabled: merged.enabled !== false,
    heightFt: num(merged.heightFt, ENTOURAGE.heightFt, 3, 8),
    looks: Math.floor(num(merged.looks, ENTOURAGE.looks, 1, 8)),
    maxFull: Math.floor(num(merged.maxFull, ENTOURAGE.maxFull, 0, 1000)),
    fullDistFt: num(merged.fullDistFt, ENTOURAGE.fullDistFt, 10, 5000),
    simpleDistFt: num(merged.simpleDistFt, ENTOURAGE.simpleDistFt, 20, 10000),
    figures: Array.isArray(merged.figures) ? merged.figures.map(String) : null,
  };
}
export function assignFigureLod(people, cameraPos, config) {
  const cfg = config && config.maxFull !== undefined ? config : figuresConfig(null, config);
  const visible = (people || []).filter(p => p && p.pos && !p.hidden);
  const ranked = visible.map(p => ({ id: String(p.id),
    dist: cameraPos ? Math.hypot(p.pos[0] - cameraPos[0], p.pos[1] - cameraPos[1],
      (p.pos[2] || 0) - (cameraPos[2] || 0)) : 0 }))
    .sort((a, b) => a.dist - b.dist);
  const lod = new Map();
  ranked.forEach((entry, i) => {
    lod.set(entry.id, i < cfg.maxFull && entry.dist <= cfg.fullDistFt ? 'full'
      : entry.dist <= cfg.simpleDistFt ? 'simple' : 'dot');
  });
  return lod;
}

// The override-pass rule as a hook. The page has no composer and no
// AO pass today, so this is the convention a future pass must use:
// hide the rigged meshes for the override pass only, then restore
// them. Real shadows still come from the rigged depth material.
export function createOverrideGuard() {
  const meshes = new Set();
  const guard = {
    meshes,
    add(mesh) { if (mesh) meshes.add(mesh); return mesh; },
    remove(mesh) { meshes.delete(mesh); },
    countVisible() { return [...meshes].filter(m => m.visible).length; },
    hideForOverride(fn) {
      const saved = [...meshes].map(m => [m, m.visible]);
      saved.forEach(([m]) => { m.visible = false; });
      try { return fn(); } finally { saved.forEach(([m, v]) => { m.visible = v; }); }
    },
    // Wrap a GTAO-style pass: its renderOverride draws the scene with
    // the pass's own material, which knows nothing of the rig.
    wrapPass(pass) {
      if (!pass || typeof pass.renderOverride !== 'function') return pass;
      const original = pass.renderOverride.bind(pass);
      pass.renderOverride = (...args) => guard.hideForOverride(() => original(...args));
      return pass;
    },
    // Deterministic check, after the pilot: count the figure meshes
    // visible in each pass through scene.onBeforeRender. Expect 0 in
    // an override pass and every variant in the main pass.
    installPassCounter(scene, onCount) {
      const counts = { passes: 0, lastVisible: 0, history: [] };
      const previous = scene.onBeforeRender;
      scene.onBeforeRender = function (...args) {
        if (typeof previous === 'function') previous.apply(this, args);
        counts.passes++;
        counts.lastVisible = guard.countVisible();
        counts.history.push(counts.lastVisible);
        if (counts.history.length > 60) counts.history.shift();
        if (onCount) onCount(counts.lastVisible, counts);
      };
      return counts;
    },
  };
  return guard;
}

// External figures: a GLB file, checked before any assumption. The
// pilot files held no skins and no animations, so the loader reads
// the counts from the GLB JSON and reports them; the shader rig does
// the walking either way. Only the first mesh primitive loads, with
// its modelled normals. A figure with no normals is refused: normals
// recomputed on a triangle list give flat shading.
export function parseGlbJson(bytes) {
  const view = new DataView(bytes.buffer || bytes, bytes.byteOffset || 0, bytes.byteLength);
  if (bytes.byteLength < 20 || view.getUint32(0, true) !== 0x46546c67) {
    throw new Error('not a GLB file (bad magic)');
  }
  const jsonLength = view.getUint32(12, true);
  if (view.getUint32(16, true) !== 0x4e4f534a) throw new Error('GLB first chunk is not JSON');
  const text = new TextDecoder().decode(new Uint8Array(bytes.buffer || bytes,
    (bytes.byteOffset || 0) + 20, jsonLength));
  return JSON.parse(text);
}
export function inspectFigureAsset(json) {
  const skins = Array.isArray(json.skins) ? json.skins.length : 0;
  const animations = Array.isArray(json.animations) ? json.animations.length : 0;
  return { skins, animations, meshes: Array.isArray(json.meshes) ? json.meshes.length : 0,
    rigged: skins > 0, animated: animations > 0,
    warning: skins === 0 && animations === 0
      ? 'no skins and no animations in the file: the shader rig does the walking'
      : null };
}
export function decodeGlbFigure(bytes, opts) {
  const o = opts && typeof opts === 'object' ? opts : {};
  const json = parseGlbJson(bytes);
  const report = inspectFigureAsset(json);
  const view = new DataView(bytes.buffer || bytes, bytes.byteOffset || 0, bytes.byteLength);
  const jsonLength = view.getUint32(12, true);
  let bin = null;
  const binAt = 20 + jsonLength;
  if (binAt + 8 <= bytes.byteLength && view.getUint32(binAt + 4, true) === 0x004e4942) {
    bin = new Uint8Array(bytes.buffer || bytes, (bytes.byteOffset || 0) + binAt + 8,
      view.getUint32(binAt, true));
  }
  if (!bin) throw new Error('GLB holds no binary chunk');
  const readAccessor = index => {
    const accessor = json.accessors[index];
    const bufferView = json.bufferViews[accessor.bufferView];
    if (bufferView.byteStride && bufferView.byteStride !== undefined
        && accessor.type === 'VEC3' && bufferView.byteStride !== 12) {
      throw new Error('interleaved GLB attributes are not supported');
    }
    const start = (bufferView.byteOffset || 0) + (accessor.byteOffset || 0);
    const count = accessor.count;
    const sizes = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
    const size = sizes[accessor.type];
    const types = { 5126: Float32Array, 5123: Uint16Array, 5125: Uint32Array, 5121: Uint8Array };
    const Type = types[accessor.componentType];
    if (!Type || !size) throw new Error('unsupported GLB accessor type');
    return new Type(bin.buffer, bin.byteOffset + start, count * size).slice();
  };
  const primitive = json.meshes && json.meshes[0] && json.meshes[0].primitives
    && json.meshes[0].primitives[0];
  if (!primitive || !primitive.attributes || primitive.attributes.POSITION === undefined) {
    throw new Error('GLB first mesh holds no POSITION attribute');
  }
  if (primitive.attributes.NORMAL === undefined) {
    throw new Error('GLB figure holds no normals: keep the modelled normals, do not recompute them');
  }
  const rawPos = readAccessor(primitive.attributes.POSITION);
  const rawNor = readAccessor(primitive.attributes.NORMAL);
  const indices = primitive.indices !== undefined
    ? readAccessor(primitive.indices)
    : Uint32Array.from({ length: rawPos.length / 3 }, (_, i) => i);
  // glTF is Y-up with forward -Z; the viewer is Z-up with forward +X.
  const convert = (raw, isNormal) => {
    const out = new Float32Array(raw.length);
    for (let i = 0; i < raw.length; i += 3) {
      out[i] = -raw[i + 2]; out[i + 1] = -raw[i]; out[i + 2] = raw[i + 1];
    }
    return out;
  };
  let positions = convert(rawPos), normals = convert(rawNor);
  const bounds = figureBounds(positions);
  const targetH = Number.isFinite(o.heightFt) ? o.heightFt : ENTOURAGE.heightFt;
  const scale = targetH / bounds.height;
  const cx = (bounds.min[0] + bounds.max[0]) / 2;
  const cy = (bounds.min[1] + bounds.max[1]) / 2;
  for (let i = 0; i < positions.length; i += 3) {
    positions[i] = (positions[i] - cx) * scale;
    positions[i + 1] = (positions[i + 1] - cy) * scale;
    positions[i + 2] = (positions[i + 2] - bounds.min[2]) * scale;
    const n = Math.hypot(normals[i], normals[i + 1], normals[i + 2]) || 1;
    normals[i] /= n; normals[i + 1] /= n; normals[i + 2] /= n;
  }
  return { positions, normals, indices: Uint32Array.from(indices),
    kind: o.kind === 'wheelchair' ? 'wheelchair' : 'standing', report };
}

// Procedural neutral figures, the default assets. No downloaded
// avatar library: roles stay in data. Two standing figures (different
// build and hair) and a wheelchair user with the chair. Each part is
// its own connected piece, so segmentation and the arm rig read the
// same geometry an external figure would give. Normals are analytic
// (smooth), never recomputed from the triangle list.
function figureBuilder() {
  const positions = [], normals = [], indices = [];
  const push = (p, n) => { positions.push(...p); normals.push(...n); return positions.length / 3 - 1; };
  const tri = (a, b, c) => indices.push(a, b, c);
  function tube(a, b, ra, rb, radial, scaleX) {
    const axis = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const len = Math.hypot(...axis) || 1;
    const dir = axis.map(v => v / len);
    const ref = Math.abs(dir[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
    let u = [dir[1] * ref[2] - dir[2] * ref[1], dir[2] * ref[0] - dir[0] * ref[2],
      dir[0] * ref[1] - dir[1] * ref[0]];
    const ul = Math.hypot(...u) || 1; u = u.map(v => v / ul);
    const w = [dir[1] * u[2] - dir[2] * u[1], dir[2] * u[0] - dir[0] * u[2],
      dir[0] * u[1] - dir[1] * u[0]];
    const ring = (center, radius) => {
      const ids = [];
      for (let i = 0; i < radial; i++) {
        const t = (i / radial) * Math.PI * 2;
        const off = [0, 1, 2].map(k => (u[k] * Math.cos(t) + w[k] * Math.sin(t)) * radius);
        if (scaleX) off[0] *= scaleX;
        const nl = Math.hypot(...off) || 1;
        ids.push(push([center[0] + off[0], center[1] + off[1], center[2] + off[2]],
          off.map(v => v / nl)));
      }
      return ids;
    };
    const ringA = ring(a, ra), ringB = ring(b, rb);
    for (let i = 0; i < radial; i++) {
      const j = (i + 1) % radial;
      tri(ringA[i], ringB[i], ringA[j]); tri(ringA[j], ringB[i], ringB[j]);
    }
    const cap = (center, ringIds, flip) => {
      const c = push(center, dir.map(v => v * flip));
      for (let i = 0; i < radial; i++) {
        const j = (i + 1) % radial;
        if (flip > 0) tri(c, ringIds[i], ringIds[j]); else tri(c, ringIds[j], ringIds[i]);
      }
    };
    cap(a, ringA, -1); cap(b, ringB, 1);
  }

  function tubeChain(points, radii, radial) {
    // One connected piece through every point: rings are shared
    // between segments, so connectivity reads one arm or one leg.
    const rings = points.map((point, i) => {
      const next = points[Math.min(i + 1, points.length - 1)];
      const prev = points[Math.max(i - 1, 0)];
      const axis = [next[0] - prev[0], next[1] - prev[1], next[2] - prev[2]];
      const len = Math.hypot(...axis) || 1;
      const dir = axis.map(v => v / len);
      const ref = Math.abs(dir[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
      let u = [dir[1] * ref[2] - dir[2] * ref[1], dir[2] * ref[0] - dir[0] * ref[2],
        dir[0] * ref[1] - dir[1] * ref[0]];
      const ul = Math.hypot(...u) || 1; u = u.map(v => v / ul);
      const w = [dir[1] * u[2] - dir[2] * u[1], dir[2] * u[0] - dir[0] * u[2],
        dir[0] * u[1] - dir[1] * u[0]];
      const ids = [];
      for (let j = 0; j < radial; j++) {
        const a = (j / radial) * Math.PI * 2;
        const off = [0, 1, 2].map(k => (u[k] * Math.cos(a) + w[k] * Math.sin(a)) * radii[i]);
        const nl = Math.hypot(...off) || 1;
        ids.push(push([point[0] + off[0], point[1] + off[1], point[2] + off[2]],
          off.map(v => v / nl)));
      }
      return ids;
    });
    for (let i = 0; i + 1 < rings.length; i++) {
      for (let j = 0; j < radial; j++) {
        const k = (j + 1) % radial;
        tri(rings[i][j], rings[i + 1][j], rings[i][k]);
        tri(rings[i][k], rings[i + 1][j], rings[i + 1][k]);
      }
    }
    const cap = (point, ringIds, flip) => {
      const c = push(point, [0, 0, flip]);
      for (let j = 0; j < radial; j++) {
        const k = (j + 1) % radial;
        if (flip > 0) tri(c, ringIds[j], ringIds[k]); else tri(c, ringIds[k], ringIds[j]);
      }
    };
    cap(points[0], rings[0], 1);
    cap(points[points.length - 1], rings[rings.length - 1], -1);
  }
  function sphere(center, radii, lon, lat) {
    const ids = [];
    for (let i = 0; i <= lat; i++) {
      const phi = (i / lat) * Math.PI;
      const row = [];
      for (let j = 0; j < lon; j++) {
        const theta = (j / lon) * Math.PI * 2;
        const d = [Math.sin(phi) * Math.cos(theta), Math.sin(phi) * Math.sin(theta), Math.cos(phi)];
        const n = [d[0] / radii[0], d[1] / radii[1], d[2] / radii[2]];
        const nl = Math.hypot(...n) || 1;
        row.push(push([center[0] + d[0] * radii[0], center[1] + d[1] * radii[1],
          center[2] + d[2] * radii[2]], n.map(v => v / nl)));
      }
      ids.push(row);
    }
    for (let i = 0; i < lat; i++) {
      for (let j = 0; j < lon; j++) {
        const k = (j + 1) % lon;
        tri(ids[i][j], ids[i + 1][j], ids[i][k]);
        tri(ids[i][k], ids[i + 1][j], ids[i + 1][k]);
      }
    }
  }
  function box(center, size) {
    const faces = [
      [[1, 0, 0], [0, 1, 0], [0, 0, 1]], [[-1, 0, 0], [0, 0, 1], [0, 1, 0]],
      [[0, 1, 0], [0, 0, 1], [1, 0, 0]], [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
      [[0, 0, 1], [1, 0, 0], [0, 1, 0]], [[0, 0, -1], [0, 1, 0], [1, 0, 0]],
    ];
    for (const [normal, u, w] of faces) {
      const ids = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([su, sw]) => push(
        [0, 1, 2].map(k => center[k] + normal[k] * size[k] / 2
          + u[k] * su * size[k === 0 ? 0 : k] / 2 * (u[k] ? 1 : 0)
          + w[k] * sw * size[k] / 2 * (w[k] ? 1 : 0)), normal));
      tri(ids[0], ids[1], ids[2]); tri(ids[0], ids[2], ids[3]);
    }
  }
  function ring(center, radius, tubeRadius, segments) {
    // A wheel in the x-z plane: a torus around the y axis.
    const ids = [];
    const sides = 6;
    for (let i = 0; i < segments; i++) {
      const t = (i / segments) * Math.PI * 2;
      const c = [center[0] + Math.cos(t) * radius, center[1], center[2] + Math.sin(t) * radius];
      const row = [];
      for (let j = 0; j < sides; j++) {
        const s = (j / sides) * Math.PI * 2;
        const off = [Math.cos(t) * Math.cos(s) * tubeRadius, Math.sin(s) * tubeRadius,
          Math.sin(t) * Math.cos(s) * tubeRadius];
        const nl = Math.hypot(...off) || 1;
        row.push(push([c[0] + off[0], c[1] + off[1], c[2] + off[2]], off.map(v => v / nl)));
      }
      ids.push(row);
    }
    for (let i = 0; i < segments; i++) {
      const next = ids[(i + 1) % segments];
      for (let j = 0; j < sides; j++) {
        const k = (j + 1) % sides;
        tri(ids[i][j], next[j], ids[i][k]); tri(ids[i][k], next[j], next[k]);
      }
    }
  }
  return { tube, tubeChain, sphere, box, ring,
    build: kind => ({ positions: Float32Array.from(positions),
      normals: Float32Array.from(normals), indices: Uint32Array.from(indices), kind }) };
}

export function buildProceduralFigure(kind, heightFt) {
  const H = Number.isFinite(heightFt) ? heightFt : ENTOURAGE.heightFt;
  const s = H / ENTOURAGE.heightFt;
  const b = figureBuilder();
  const P = (x, y, z) => [x * s, y * s, z * s];
  if (kind === 'wheelchair') {
    // Seated figure and chair. The chair parts are their own pieces,
    // so segmentation reads seat, back, frame and wheels by position.
    b.tube(P(-0.05, 0, 2.1), P(-0.12, 0, 3.85), 0.72 * s, 0.62 * s, 10, 0.72); // torso
    b.sphere(P(0, 0, 2.12), [0.5 * s, 0.72 * s, 0.42 * s], 10, 6); // hips
    b.tube(P(-0.1, 0, 3.8), P(-0.08, 0, 4.12), 0.2 * s, 0.19 * s, 8); // neck
    b.sphere(P(-0.05, 0, 4.42), [0.4 * s, 0.37 * s, 0.44 * s], 10, 7); // head
    b.sphere(P(-0.2, 0, 4.56), [0.42 * s, 0.4 * s, 0.42 * s], 10, 7); // hair
    for (const side of [1, -1]) {
      b.tubeChain([P(0.05, side * 0.4, 2.12), P(1.32, side * 0.46, 2.02),
        P(1.42, side * 0.48, 0.42)], [0.3 * s, 0.23 * s, 0.15 * s], 8); // leg
      b.box(P(1.62, side * 0.48, 0.16), [0.78 * s, 0.34 * s, 0.3 * s]); // shoe
      b.tubeChain([P(-0.1, side * 0.74, 3.72), P(-0.3, side * 0.94, 2.92),
        P(0.32, side * 1.0, 2.42)], [0.19 * s, 0.16 * s, 0.13 * s], 8); // arm
      b.sphere(P(0.42, side * 1.0, 2.38), [0.2 * s, 0.15 * s, 0.13 * s], 8, 5); // hand
      b.ring(P(-0.18, side * 1.06, 1.08), 1.0 * s, 0.07 * s, 20); // wheel
      for (let spoke = 0; spoke < 4; spoke++) {
        const t = spoke * Math.PI / 4 + 0.4;
        b.tube(P(-0.18, side * 1.06, 1.06),
          P(-0.18 + Math.cos(t) * 0.96, side * 1.06, 1.06 + Math.sin(t) * 0.96),
          0.03 * s, 0.03 * s, 5);
      }
      b.ring(P(1.38, side * 0.72, 0.34), 0.27 * s, 0.06 * s, 12); // caster
      b.tube(P(-0.45, side * 0.62, 1.92), P(1.38, side * 0.72, 0.42), 0.055 * s, 0.055 * s, 6); // frame
      b.tube(P(-0.45, side * 0.62, 1.92), P(-0.18, side * 1.0, 1.06), 0.055 * s, 0.055 * s, 6);
      b.box(P(1.55, side * 0.48, 0.04), [0.7 * s, 0.4 * s, 0.07 * s]); // footrest
    }
    b.box(P(-0.02, 0, 1.9), [1.25 * s, 1.35 * s, 0.14 * s]); // seat
    b.box(P(-0.62, 0, 2.85), [0.14 * s, 1.3 * s, 1.85 * s]); // back
    return b.build('wheelchair');
  }
  const slim = kind === 'standing-b';
  const shoulderHalf = slim ? 0.68 : 0.78;
  const hipHalf = slim ? 0.36 : 0.42;
  b.tube(P(0, 0, 2.72), P(0, 0, 4.72), (slim ? 0.62 : 0.72) * s,
    shoulderHalf * s, 12, 0.7); // torso
  b.sphere(P(0, 0, 2.85), [0.46 * s, (slim ? 0.6 : 0.68) * s, 0.5 * s], 10, 6); // pelvis
  b.tube(P(0, 0, 4.66), P(0, 0, 5.02), 0.2 * s, 0.19 * s, 8); // neck
  b.sphere(P(0.02, 0, 5.22), [0.4 * s, 0.37 * s, 0.44 * s], 12, 8); // head
  b.sphere(P(-0.16, 0, 5.34), [0.43 * s, 0.41 * s, 0.4 * s], 12, 8); // hair
  if (slim) b.tube(P(-0.42, 0, 5.3), P(-0.48, 0, 3.85), 0.34 * s, 0.3 * s, 8, 0.55); // long hair
  for (const side of [1, -1]) {
    const hip = P(0, side * hipHalf, 2.85), knee = P(0.02, side * (hipHalf + 0.02), 1.6);
    const ankle = P(0, side * (hipHalf + 0.04), 0.34);
    b.tubeChain([hip, knee, ankle], [0.31 * s, 0.23 * s, 0.15 * s], 9); // leg
    b.box(P(0.24, side * (hipHalf + 0.04), 0.14), [0.92 * s, 0.34 * s, 0.28 * s]); // shoe
    const shoulder = P(0, side * (shoulderHalf + 0.08), 4.58);
    const elbow = P(-0.04, side * (shoulderHalf + 0.2), 3.52);
    const wrist = P(0.04, side * (shoulderHalf + 0.24), 2.56);
    b.tubeChain([shoulder, elbow, wrist], [0.2 * s, 0.17 * s, 0.13 * s], 9); // arm
    b.sphere(P(0.06, side * (shoulderHalf + 0.25), 2.36),
      [0.2 * s, 0.15 * s, 0.24 * s], 8, 5); // hand
  }
  return b.build('standing');
}
// The simple figure and the dot: level-of-detail stand-ins with the
// same footprint, drawn in the role colour. No gait deformation.
export function buildSimpleFigure(heightFt) {
  const s = (Number.isFinite(heightFt) ? heightFt : ENTOURAGE.heightFt) / ENTOURAGE.heightFt;
  const b = figureBuilder();
  b.tube([0, 0, 0.2 * s], [0, 0, 4.55 * s], 0.52 * s, 0.46 * s, 8, 0.8);
  b.sphere([0, 0, 5.15 * s], [0.42 * s, 0.4 * s, 0.5 * s], 8, 6);
  return b.build('simple');
}
export function buildFigureDot(heightFt) {
  const s = (Number.isFinite(heightFt) ? heightFt : ENTOURAGE.heightFt) / ENTOURAGE.heightFt;
  const b = figureBuilder();
  b.tube([0, 0, 0], [0, 0, 5.3 * s], 0.48 * s, 0.48 * s, 10);
  return b.build('dot');
}

// ---- Guided tour, video record and stills (issue #324) ----
// A scripted camera tour over any model, plus fixed stills for a deck.
// The pilot page proved the shape: about 75 s, seven shots, eye height
// 5.2 ft, a 46 degree lens, a level horizon, smoothstep easing on
// Catmull-Rom paths, 0.35 s fades and one caption per shot. No project
// data lives here. A page configures the tour in the model file under
// "simulation": { "tour": { ... } }; with no config, the seven shots
// come from the model bounds and, when present, the foot-traffic model
// (lobby, station, room door). The pure logic is here; the page plays
// it, records it with MediaRecorder and draws the stills. See
// references/tour-stills.md.
export const TOUR = {
  eyeHeightFt: 5.2,       // pilot eye height; 1.5-1.6 m in the issue
  lensDeg: 46,            // pilot lens, vertical field of view
  fadeSec: 0.35,          // fade at each shot edge
  turnRateDegSec: 35,     // heading turn cap for eye-level shots
  hideNearFt: 3,          // people this near an eye camera are not drawn
  recordMinHeightPx: 1080,
  totalSeconds: 75,
};
export const TOUR_SHOT_KINDS = ['overview', 'arrival', 'station', 'room',
  'corridor', 'follow', 'plan-heat', 'custom'];

const tourIsObject = v => !!v && typeof v === 'object' && !Array.isArray(v);
const tourNum = (v, d, lo, hi) => (Number.isFinite(v)
  ? Math.min(hi, Math.max(lo, v)) : d);
const tourPoint = (p, floorZ) => (Array.isArray(p)
  && (p.length === 2 || p.length === 3) && p.every(Number.isFinite)
  ? [p[0], p[1], p.length === 3 ? p[2] : floorZ] : null);

// One raw shot in, a clean shot out, or null when it cannot play. A shot
// needs a path of two or more points, or one "at" point with a "lookAt".
function tourShot(raw, index, cfg) {
  if (!tourIsObject(raw)) return null;
  const floorZ = cfg.floorZ;
  let path = Array.isArray(raw.path)
    ? raw.path.map(p => tourPoint(p, floorZ + cfg.eyeHeightFt)).filter(Boolean)
    : [];
  const at = tourPoint(raw.at, floorZ + cfg.eyeHeightFt);
  if (path.length < 2 && at) path = [at, at.slice()];
  if (path.length < 2) return null;
  let look = Array.isArray(raw.lookPath)
    ? raw.lookPath.map(p => tourPoint(p, floorZ + cfg.eyeHeightFt)).filter(Boolean)
    : [];
  const lookAt = tourPoint(raw.lookAt, floorZ + cfg.eyeHeightFt);
  if (!look.length && lookAt) look = [lookAt];
  if (!look.length) look = [path[path.length - 1].slice()];
  const kind = TOUR_SHOT_KINDS.includes(raw.kind) ? raw.kind : 'custom';
  return {
    id: simText(raw.id) || 'shot-' + (index + 1),
    kind,
    caption: simText(raw.caption) || kind,
    seconds: tourNum(raw.seconds, 10, 1, 120),
    path, look,
    projection: raw.projection === 'parallel' ? 'parallel' : 'perspective',
    eyeLevel: raw.eyeLevel !== false && kind !== 'overview' && kind !== 'plan-heat',
    clockHour: Number.isFinite(raw.clockHour)
      ? Math.round((((raw.clockHour % 24) + 24) % 24) * 10000) / 10000 : null,
    heat: raw.heat === 'focus' || raw.heat === true ? 'focus'
      : raw.heat === false ? 'off' : null,
    followRole: simText(raw.followRole)
      || (kind === 'follow' ? cfg.followRole : null),
  };
}

// The tour config of a model file, with page overrides on top. Bad
// values fall back to the defaults. Bad shots drop and count.
export function tourConfig(data, overrides) {
  const fromFile = tourIsObject(data) && tourIsObject(data.simulation)
    && tourIsObject(data.simulation.tour) ? data.simulation.tour : {};
  const raw = Object.assign({}, fromFile,
    tourIsObject(overrides) ? overrides : {});
  const cfg = {
    enabled: raw.enabled !== false,
    eyeHeightFt: tourNum(raw.eyeHeightFt, TOUR.eyeHeightFt, 3, 8),
    lensDeg: tourNum(raw.lensDeg, TOUR.lensDeg, 20, 90),
    fadeSec: tourNum(raw.fadeSec, TOUR.fadeSec, 0, 2),
    turnRateDegSec: tourNum(raw.turnRateDegSec, TOUR.turnRateDegSec, 5, 180),
    floorZ: tourNum(raw.floorZ, 0, -1e5, 1e5),
    followRole: simText(raw.followRole) || 'nurse',
    shots: [], droppedShots: 0,
  };
  if (Array.isArray(raw.shots)) {
    raw.shots.forEach((shot, i) => {
      const clean = tourShot(shot, i, cfg);
      if (clean) cfg.shots.push(clean); else cfg.droppedShots++;
    });
  }
  return cfg;
}

// Smoothstep easing: slow at both ends of a shot.
export function tourEase(t) {
  const u = Math.min(1, Math.max(0, t));
  return u * u * (3 - 2 * u);
}

// One point on a Catmull-Rom path through the points, u in 0..1. The
// path passes through every point. One point stays put.
export function catmullRomPoint(points, u) {
  const pts = (points || []).filter(p => Array.isArray(p) && p.length >= 3);
  if (!pts.length) return [0, 0, 0];
  if (pts.length === 1) return pts[0].slice();
  const t = Math.min(1, Math.max(0, u)) * (pts.length - 1);
  const i = Math.min(pts.length - 2, Math.floor(t));
  const f = t - i;
  const p0 = pts[Math.max(0, i - 1)], p1 = pts[i];
  const p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)];
  return [0, 1, 2].map(k => 0.5 * ((2 * p1[k])
    + (-p0[k] + p2[k]) * f
    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * f * f
    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * f * f * f));
}

// Build the tour to play. Config shots win. Else seven generic shots
// from the bounds and the foot-traffic anchors when the page has them:
// opts { bounds, floorZ, lobby, station, roomDoor, corridor, config }.
// Points are [x, y] or [x, y, z] in feet. The total is about 75 s.
// Camera walks on the floor for the generic eye-level shots. route(a, b)
// gives the walking polyline from a to b, or null.
function tourWalks(route, a) {
  const measure = pts => pts.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0);
  const to = (from, target) => {
    const pts = route(from, target);
    return pts && pts.length > 1 ? { pts, length: measure(pts) } : null;
  };
  // The longest walk that ends at the target.
  const longest = target => [a.lobby, ...a.stops].map(from => to(from, target))
    .filter(Boolean).sort((x, y) => y.length - x.length)[0] || null;
  const at = (pts, s) => {
    for (let i = 1; i < pts.length; i++) {
      const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      if (s <= d && d > 0) {
        return [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * s / d,
          pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * s / d];
      }
      s -= d;
    }
    return pts[pts.length - 1].slice(0, 2);
  };
  // Camera from `far` ft to `near` ft before the end, sampled close so
  // the spline does not cut a corner. The look point stays 10 ft ahead.
  const piece = (walk, far, near, lastLook) => {
    if (!walk || walk.length < 4) return null;
    const s0 = Math.max(0, walk.length - far);
    const s1 = Math.max(s0 + 1, walk.length - near);
    const n = Math.max(1, Math.ceil((s1 - s0) / 3));
    const s = Array.from({ length: n + 1 }, (_, i) => s0 + (s1 - s0) * i / n);
    const look = s.map(x => at(walk.pts, Math.min(walk.length, x + 10)));
    if (lastLook) look[look.length - 1] = lastLook;
    return { path: s.map(x => at(walk.pts, x)), look };
  };
  const direct = to(a.lobby, a.station);
  const toStation = longest(a.station);
  const along = longest(a.lobby);
  const out = {
    arrival: piece(direct && direct.length >= 34 ? direct : toStation, 34, 14),
    station: piece(toStation, 18, 8),
    room: piece(to(a.station, a.roomCell) || longest(a.roomCell), 16, 5, a.roomDoor),
    corridor: along && piece(along, along.length, Math.max(8, along.length - 50)),
    follow: piece(toStation, 30, 8),
  };
  return out;
}

export function buildTour(data, opts) {
  const o = tourIsObject(opts) ? opts : {};
  const cfg = tourConfig(data, o.config);
  if (Number.isFinite(o.floorZ)) cfg.floorZ = o.floorZ;
  if (cfg.shots.length) {
    return { enabled: cfg.enabled, config: cfg, shots: cfg.shots,
      totalSeconds: cfg.shots.reduce((s, x) => s + x.seconds, 0),
      droppedShots: cfg.droppedShots, source: 'config' };
  }
  const b = tourIsObject(o.bounds) && Array.isArray(o.bounds.min)
    ? o.bounds : { min: [0, 0, 0], max: [100, 60, 12] };
  const cx = (b.min[0] + b.max[0]) / 2, cy = (b.min[1] + b.max[1]) / 2;
  const spanX = Math.max(10, b.max[0] - b.min[0]);
  const spanY = Math.max(10, b.max[1] - b.min[1]);
  const diag = Math.hypot(spanX, spanY);
  const floorZ = cfg.floorZ;
  const eye = floorZ + cfg.eyeHeightFt;
  const anchor = (p, fallback) => {
    const q = tourPoint(p, floorZ);
    return q ? [q[0], q[1]] : fallback;
  };
  const lobby = anchor(o.lobby, [cx, b.min[1] + spanY * 0.15]);
  const station = anchor(o.station, [cx, cy]);
  const roomDoor = anchor(o.roomDoor, [b.min[0] + spanX * 0.25, cy]);
  const corridor = (Array.isArray(o.corridor) ? o.corridor : [])
    .map(p => anchor(p, null)).filter(Boolean);
  const toward = (from, to, dist) => {
    const dx = to[0] - from[0], dy = to[1] - from[1];
    const len = Math.hypot(dx, dy) || 1;
    return [from[0] + dx / len * dist, from[1] + dy / len * dist];
  };
  const eyePath = pts => pts.map(p => [p[0], p[1], eye]);
  const arc = [];
  for (let i = 0; i <= 4; i++) {
    const a = (-50 + i * 12) * DEG;
    arc.push([cx + Math.cos(a) * diag * 0.85, cy + Math.sin(a) * diag * 0.85,
      floorZ + diag * 0.5]);
  }
  const corrPts = corridor.length >= 2 ? corridor
    : [[b.min[0] + spanX * 0.1, cy], [cx, cy], [b.max[0] - spanX * 0.1, cy]];
  // A straight line between two anchors crosses walls. With a route
  // function (opts.route and opts.stops), each eye-level shot walks the
  // floor and looks a few steps ahead.
  const walks = typeof o.route === 'function'
    ? tourWalks(o.route, { lobby, station, roomDoor,
      roomCell: anchor(o.roomCell, roomDoor),
      stops: (Array.isArray(o.stops) ? o.stops : []).map(p => anchor(p, null)).filter(Boolean) }) : {};
  const walked = shot => {
    const walk = walks[shot.id];
    if (!walk) return shot;
    const out = Object.assign({}, shot, { path: eyePath(walk.path), lookPath: eyePath(walk.look) });
    delete out.lookAt;
    return out;
  };
  const raw = [
    { id: 'overview', kind: 'overview', caption: 'Overview', seconds: 10,
      path: arc, lookAt: [cx, cy, floorZ] },
    { id: 'arrival', kind: 'arrival', caption: 'Arrival', seconds: 10,
      path: eyePath([toward(lobby, station, -18), lobby,
        toward(lobby, station, 10)]),
      lookAt: [station[0], station[1], eye] },
    { id: 'station', kind: 'station', caption: 'The station', seconds: 10,
      path: eyePath([toward(station, lobby, 16), toward(station, lobby, 9)]),
      lookAt: [station[0], station[1], eye] },
    { id: 'room', kind: 'room', caption: 'A room door', seconds: 10,
      path: eyePath([toward(roomDoor, station, 14),
        toward(roomDoor, station, 7)]),
      lookAt: [roomDoor[0], roomDoor[1], eye] },
    { id: 'corridor', kind: 'corridor', caption: 'The corridor at shift change',
      seconds: 12, path: eyePath(corrPts),
      lookPath: eyePath(corrPts.slice(1).concat([corrPts[corrPts.length - 1]])),
      clockHour: 18.8 },
    { id: 'follow', kind: 'follow', caption: 'Following a person',
      seconds: 12, path: eyePath([lobby, station]),
      lookAt: [station[0], station[1], eye], followRole: cfg.followRole },
    { id: 'plan-heat', kind: 'plan-heat', caption: 'The plan and its numbers',
      seconds: 11, projection: 'parallel', heat: 'focus',
      path: [[cx, cy - diag * 0.2, floorZ + diag], [cx, cy, floorZ + diag]],
      lookAt: [cx, cy, floorZ] },
  ];
  const shots = raw.map((shot, i) => tourShot(walked(shot), i, cfg)).filter(Boolean);
  return { enabled: cfg.enabled, config: cfg, shots,
    totalSeconds: shots.reduce((s, x) => s + x.seconds, 0),
    droppedShots: cfg.droppedShots, source: 'generic' };
}

// Play a built tour. step(dt, env) moves time; sample(t, env) reads one
// instant with no state change. env.follow is { pos, heading } of the
// person a follow shot tracks, in feet and radians; the camera then
// rides behind that person at eye height. The heading turn of an
// eye-level shot is capped, so the horizon stays level and calm.
export function createTourPlayer(tour) {
  const shots = tour && Array.isArray(tour.shots) ? tour.shots : [];
  const cfg = (tour && tour.config) || tourConfig(null);
  const total = shots.reduce((s, x) => s + x.seconds, 0);
  let time = 0, frozen = false, heading = null, lastShot = -1;
  const locate = t => {
    let at = Math.min(Math.max(0, t), Math.max(0, total - 1e-9));
    for (let i = 0; i < shots.length; i++) {
      if (at < shots[i].seconds || i === shots.length - 1) {
        return { shot: shots[i], index: i, local: Math.min(at, shots[i].seconds) };
      }
      at -= shots[i].seconds;
    }
    return { shot: null, index: -1, local: 0 };
  };
  function sample(t, env) {
    const { shot, index, local } = locate(t);
    if (!shot) return { done: true, time: t, totalSeconds: total, shotIndex: -1 };
    const u = tourEase(shot.seconds ? local / shot.seconds : 1);
    let pos = catmullRomPoint(shot.path, u);
    let look = catmullRomPoint(shot.look, u);
    const follow = env && tourIsObject(env.follow) ? env.follow : null;
    if (shot.followRole && follow && Array.isArray(follow.pos)) {
      const h = Number.isFinite(follow.heading) ? follow.heading : 0;
      const eye = cfg.floorZ + cfg.eyeHeightFt;
      pos = [follow.pos[0] - Math.cos(h) * 7, follow.pos[1] - Math.sin(h) * 7, eye];
      look = [follow.pos[0] + Math.cos(h) * 6, follow.pos[1] + Math.sin(h) * 6, eye];
    }
    if (shot.eyeLevel) { // level horizon: look at eye height
      pos = [pos[0], pos[1], cfg.floorZ + cfg.eyeHeightFt];
      look = [look[0], look[1], cfg.floorZ + cfg.eyeHeightFt];
    }
    const fadeIn = cfg.fadeSec > 0 ? Math.min(1, local / cfg.fadeSec) : 1;
    const fadeOut = cfg.fadeSec > 0
      ? Math.min(1, (shot.seconds - local) / cfg.fadeSec) : 1;
    return { done: t >= total, time: t, totalSeconds: total,
      shotIndex: index, shotId: shot.id, kind: shot.kind,
      caption: shot.caption, local, seconds: shot.seconds,
      fade: 1 - Math.min(fadeIn, fadeOut),
      clockHour: shot.clockHour, heat: shot.heat,
      followRole: shot.followRole, eyeLevel: shot.eyeLevel,
      camera: { pos, target: look, projection: shot.projection,
        fov: cfg.lensDeg } };
  }
  const player = {
    totalSeconds: total,
    sample,
    get() {
      const now = sample(time);
      return { enabled: !!(tour && tour.enabled && shots.length),
        playing: !frozen && time < total, frozen, time,
        totalSeconds: total, shotIndex: now.shotIndex,
        shotId: now.shotId || null, caption: now.caption || null,
        done: time >= total, source: tour ? tour.source : null,
        droppedShots: tour ? tour.droppedShots || 0 : 0 };
    },
    step(dt, env) {
      if (!frozen && Number.isFinite(dt) && dt > 0) {
        time = Math.min(total, time + dt);
      }
      const now = sample(time, env);
      // Cap the heading turn between steps on eye-level shots.
      if (now.camera && now.eyeLevel) {
        const dx = now.camera.target[0] - now.camera.pos[0];
        const dy = now.camera.target[1] - now.camera.pos[1];
        const dist = Math.max(1, Math.hypot(dx, dy));
        const want = Math.atan2(dy, dx);
        if (heading === null || now.shotIndex !== lastShot
          || !Number.isFinite(dt) || dt <= 0) {
          heading = want;
        } else {
          const cap = cfg.turnRateDegSec * DEG * dt;
          let delta = want - heading;
          delta = Math.atan2(Math.sin(delta), Math.cos(delta));
          heading += Math.max(-cap, Math.min(cap, delta));
        }
        now.camera.target = [now.camera.pos[0] + Math.cos(heading) * dist,
          now.camera.pos[1] + Math.sin(heading) * dist, now.camera.pos[2]];
        now.heading = heading;
      }
      lastShot = now.shotIndex;
      return now;
    },
    seek(t, env) {
      time = Math.min(total, Math.max(0, Number.isFinite(t) ? t : 0));
      heading = null; lastShot = -1;
      return player.step(0, env);
    },
    freeze(on) { frozen = !!on; return player.get(); },
    reset() { time = 0; heading = null; lastShot = -1; return player.get(); },
  };
  return player;
}

// The record format: H.264 MP4 where the browser supports it, else
// WebM. isSupported is MediaRecorder.isTypeSupported in the page.
export function recordMimeType(isSupported) {
  const types = ['video/mp4;codecs=avc1.640028', 'video/mp4;codecs=avc1',
    'video/mp4', 'video/webm;codecs=vp9', 'video/webm'];
  if (typeof isSupported !== 'function') return null;
  return types.find(t => { try { return !!isSupported(t); } catch { return false; } })
    || null;
}

// A record canvas size at least 1080 px tall, even numbers, same shape.
export function recordSize(width, height, minHeight) {
  const w = Math.max(2, width || 2), h = Math.max(2, height || 2);
  const min = Number.isFinite(minHeight) ? minHeight : TOUR.recordMinHeightPx;
  const scale = Math.max(1, min / h);
  const even = v => Math.max(2, Math.round(v / 2) * 2);
  return { width: even(w * scale), height: even(h * scale), scale };
}

// ---- Stills and slide export (issue #324) ----
// Fixed views for a deck: plan, axon and eye level. The page renders
// each one to PNG with the stats card and the legend drawn under it,
// and packs the same pages into one PDF. No new library: the PDF
// writer below embeds the page JPEGs and writes the text as text.
export const STILLS = {
  width: 1920, height: 1080, views: ['plan', 'axon', 'eye'],
};

// The view state of one still. bounds is { min, max } in feet. opts:
// { floorZ, at, lookAt, eyeHeightFt, lensDeg, aspect }.
export function stillView(name, bounds, opts) {
  const o = tourIsObject(opts) ? opts : {};
  const state = createViewState();
  state.aspect = tourNum(o.aspect, STILLS.width / STILLS.height, 0.2, 5);
  state.fov = tourNum(o.lensDeg, TOUR.lensDeg, 20, 90);
  const b = tourIsObject(bounds) && Array.isArray(bounds.min)
    ? bounds : { min: [0, 0, 0], max: [100, 60, 12] };
  if (name === 'plan') {
    setNamedView(state, 'top', b);
  } else if (name === 'axon') {
    state.azimuth = NAMED_VIEWS.perspective.azimuth;
    state.elevation = NAMED_VIEWS.perspective.elevation;
    state.projection = 'parallel';
    setScene(state, b);
    fitBounds(state, b);
  } else if (name === 'eye') {
    const floorZ = tourNum(o.floorZ, b.min[2], -1e5, 1e5);
    const eye = floorZ + tourNum(o.eyeHeightFt, TOUR.eyeHeightFt, 3, 8);
    const cx = (b.min[0] + b.max[0]) / 2, cy = (b.min[1] + b.max[1]) / 2;
    const at = tourPoint(o.at, eye) || [cx, b.min[1] + 5, eye];
    const look = tourPoint(o.lookAt, eye) || [cx, cy, eye];
    const dx = look[0] - at[0], dy = look[1] - at[1];
    state.projection = 'perspective';
    state.target = [look[0], look[1], eye];
    state.distance = Math.max(5, Math.hypot(dx, dy));
    state.azimuth = Math.atan2(-dy, -dx); // target toward camera
    state.elevation = 0;
    setScene(state, b);
  } else {
    throw new Error('Unknown still view: ' + name);
  }
  return state;
}

// Stats card lines as [label, value] text pairs. Hospital fields read
// as on the page card; a generic card keeps the fields it has. No card
// gives no lines, never invented numbers.
export function statsCardLines(card) {
  if (!tourIsObject(card)) return [];
  const num = (v, d) => (Number.isFinite(v) ? v.toFixed(d) : null);
  const rows = [];
  const add = (label, value) => { if (value !== null && value !== undefined) rows.push([label, String(value)]); };
  add('plan', simText(card.label));
  add('clock', simText(card.clock));
  if (Number.isFinite(card.nurseMiles12h)) {
    add('nurse miles / 12 h', num(card.nurseMiles12h, 2)
      + (Array.isArray(card.benchmarkMiles12h)
        ? ' (benchmark ' + card.benchmarkMiles12h.join('-') + ')' : ''));
  }
  add('RN room visits / shift', num(card.visitsPerShift, 0));
  add('rooms / RN', num(card.roomsPerRN, 1));
  if (Number.isFinite(card.callWaitAvgMin) || Number.isFinite(card.callWaitP90Min)) {
    add('call wait avg / p90', (num(card.callWaitAvgMin, 1) || '--') + ' / '
      + (num(card.callWaitP90Min, 1) || '--') + ' min');
  }
  if (Number.isFinite(card.callsMade)) {
    add('calls made / answered / waiting', card.callsMade + ' / '
      + (card.callsAnswered || 0) + ' / ' + (card.callsWaiting || 0));
  }
  if (Number.isFinite(card.dischargesPerHour)) {
    add('discharges / hour', num(card.dischargesPerHour, 2));
  }
  if (Number.isFinite(card.peopleOnFloor)) {
    add('people on floor / visible', card.peopleOnFloor + ' / '
      + (card.peopleVisible || 0));
  }
  if (card.heat && Number.isFinite(card.heat.lobbyAvg)) {
    add('heat lobby / corridor', num(card.heat.lobbyAvg, 0) + ' / '
      + num(card.heat.corridorAvg, 0) + ' s per cell');
  }
  if (tourIsObject(card.byRole)) {
    for (const [role, count] of Object.entries(card.byRole)) {
      if (Number.isFinite(count)) add(role, count);
    }
  }
  return rows;
}

// Legend lines: one per role with its colour, plus the heat scale.
export function legendLines(roles, opts) {
  const o = tourIsObject(opts) ? opts : {};
  const lines = (roles || []).filter(r => simText(r))
    .map(role => ({ label: role, color: roleColor(role) }));
  if (o.heat !== false) {
    lines.push({ label: 'heat: time per cell, 98th percentile scale',
      color: null });
  }
  return lines;
}

// The slide pages: one per still, each with the stats lines and the
// legend, so a page stands alone in a deck.
export function slidePages(input) {
  const o = tourIsObject(input) ? input : {};
  const stills = Array.isArray(o.stills) ? o.stills : [];
  const stats = statsCardLines(o.card);
  const legend = legendLines(o.roles, { heat: o.heat });
  return stills.map((still, i) => ({
    index: i,
    view: simText(still && still.view) || STILLS.views[i] || 'still',
    title: simText(still && still.title) || simText(o.title) || 'Model',
    caption: simText(still && still.caption)
      || (simText(still && still.view) || 'still'),
    stats, legend,
  }));
}

const pdfText = s => String(s === undefined || s === null ? '' : s)
  .replace(/[^\x20-\x7e]/g, '?')
  .replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)');

// One PDF from slide pages. Each page: { jpeg, width, height, title,
// lines } with jpeg a Uint8Array of JPEG bytes. The image fills the
// top of a 960 x 540 pt page; title and lines write as real text
// under it. Throws on a page with no JPEG: a silent empty slide is
// worse than a loud error.
export function buildPdf(pages) {
  const list = Array.isArray(pages) ? pages : [];
  if (!list.length) throw new Error('buildPdf needs at least one page.');
  const enc = new TextEncoder();
  const chunks = [];
  let length = 0;
  const offsets = [];
  const push = bytes => { chunks.push(bytes); length += bytes.length; };
  const pushText = s => push(enc.encode(s));
  pushText('%PDF-1.4\n');
  let nextId = 1;
  // Ids are reserved first so pages can name each other: 1 catalog,
  // 2 pages, 3 font, then image, content and page per slide.
  nextId = 4;
  const pageIds = [];
  const bodies = [];
  list.forEach((page, i) => {
    const jpeg = page && page.jpeg;
    if (!(jpeg instanceof Uint8Array) || jpeg.length < 4
      || jpeg[0] !== 0xff || jpeg[1] !== 0xd8) {
      throw new Error('Slide page ' + (i + 1) + ' has no JPEG image.');
    }
    const w = Math.max(1, Math.floor(page.width) || STILLS.width);
    const h = Math.max(1, Math.floor(page.height) || STILLS.height);
    const imageId = nextId++, contentId = nextId++, pageId = nextId++;
    pageIds.push(pageId);
    const lines = [pdfText(page.title || 'Model')]
      .concat((page.lines || []).map(line => pdfText(
        Array.isArray(line) ? line.join(': ') : line)));
    let text = 'BT /F1 20 Tf 36 92 Td (' + lines[0] + ') Tj ET\n';
    // All lines fit under the image: four columns, smaller type when the
    // list is long or a line is wide.
    const rest = lines.slice(1);
    const rows = Math.max(1, Math.ceil(rest.length / 4));
    const leading = Math.min(13, 78 / rows);
    const widest = Math.max(1, ...rest.map(line => line.length));
    const size = Number(Math.min(11, leading - 1, 232 / (widest * 0.55)).toFixed(2));
    rest.forEach((line, j) => {
      text += 'BT /F1 ' + size + ' Tf ' + (36 + Math.floor(j / rows) * 232) + ' '
        + Number((80 - (j % rows) * leading).toFixed(2)) + ' Td (' + line + ') Tj ET\n';
    });
    // Fit the image into the 960 x 432 box above the text. Keep its shape.
    const scale = Math.min(960 / w, 432 / h);
    const pt = v => Number(v.toFixed(2));
    const content = 'q ' + pt(w * scale) + ' 0 0 ' + pt(h * scale) + ' '
      + pt((960 - w * scale) / 2) + ' ' + pt(108 + (432 - h * scale) / 2)
      + ' cm /Im' + i + ' Do Q\n' + text;
    bodies.push([imageId, ['<< /Type /XObject /Subtype /Image /Width ' + w
      + ' /Height ' + h + ' /ColorSpace /DeviceRGB /BitsPerComponent 8'
      + ' /Filter /DCTDecode /Length ' + jpeg.length + ' >>\nstream\n',
      jpeg, '\nendstream']]);
    bodies.push([contentId, '<< /Length ' + enc.encode(content).length
      + ' >>\nstream\n' + content + 'endstream']);
    bodies.push([pageId, '<< /Type /Page /Parent 2 0 R'
      + ' /MediaBox [0 0 960 540] /Resources << /XObject << /Im' + i + ' '
      + imageId + ' 0 R >> /Font << /F1 3 0 R >> >> /Contents '
      + contentId + ' 0 R >>']);
  });
  const writeObject = (id, body) => {
    offsets[id] = length;
    pushText(id + ' 0 obj\n');
    if (typeof body === 'string') pushText(body);
    else for (const part of body) {
      if (typeof part === 'string') pushText(part); else push(part);
    }
    pushText('\nendobj\n');
  };
  writeObject(1, '<< /Type /Catalog /Pages 2 0 R >>');
  writeObject(2, '<< /Type /Pages /Kids ['
    + pageIds.map(id => id + ' 0 R').join(' ') + '] /Count '
    + pageIds.length + ' >>');
  writeObject(3, '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>');
  for (const [id, body] of bodies) writeObject(id, body);
  const xrefAt = length;
  const count = nextId;
  let xref = 'xref\n0 ' + count + '\n0000000000 65535 f \n';
  for (let id = 1; id < count; id++) {
    xref += String(offsets[id]).padStart(10, '0') + ' 00000 n \n';
  }
  pushText(xref + 'trailer\n<< /Size ' + count + ' /Root 1 0 R >>\n'
    + 'startxref\n' + xrefAt + '\n%%EOF\n');
  const out = new Uint8Array(length);
  let at = 0;
  for (const chunk of chunks) { out.set(chunk, at); at += chunk.length; }
  return out;
}

// A safe download file name from a title and an extension.
export function downloadName(title, ext) {
  const base = String(title || 'model').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'model';
  return base + '.' + String(ext || 'bin').replace(/[^a-z0-9]/gi, '');
}

// ---- Plan config panel, named plans and comparison (issue #324) ----
// The client team edits the operating plan in a side panel: staffing,
// stations and call rates. Edits apply to a copy of the plan, clamp to
// sane bounds, and rebuild the simulation, so the efficiency card and
// the heat map update at once. A plan saves under a name in browser
// storage. Two saved plans run headless for the same simulated time
// and compare side by side, card and heat. The pure logic is here;
// the page draws the panel. See references/plan-config.md.
export const PLAN_FIELDS = [
  { key: 'label', label: 'plan name', kind: 'text' },
  { key: 'preset', label: 'preset', kind: 'preset' },
  { key: 'staffing.roomsPerNurseDay', label: 'rooms per staff, day',
    kind: 'number', min: 0.5, max: 60, step: 0.5 },
  { key: 'staffing.roomsPerNurseNight', label: 'rooms per staff, night',
    kind: 'number', min: 0.5, max: 120, step: 0.5 },
  { key: 'staffing.patientsPerDoctor', label: 'patients per doctor',
    kind: 'number', min: 1, max: 100, step: 1, hospitalOnly: true },
  { key: 'occupancy', label: 'occupancy (0-1)', kind: 'number',
    min: 0, max: 1, step: 0.01 },
  { key: 'calls.perPatientDay', label: 'calls per room-day',
    kind: 'number', min: 0, max: 50, step: 0.1 },
  { key: 'stationRoomsPerTeam', label: 'rooms per team (auto stations)',
    kind: 'number', min: 1, max: 200, step: 1 },
  { key: 'startHour', label: 'start hour', kind: 'number',
    min: 0, max: 23.75, step: 0.25 },
  { key: 'stations', label: 'stations, one "x, y" per line (empty: model or auto)',
    kind: 'stations' },
];

const planGet = (obj, key) => key.split('.')
  .reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), obj);
function planSet(obj, key, value) {
  const parts = key.split('.');
  let at = obj;
  for (const part of parts.slice(0, -1)) {
    if (!at[part] || typeof at[part] !== 'object') at[part] = {};
    at = at[part];
  }
  at[parts[parts.length - 1]] = value;
}

// Station points as panel text: one "x, y" per line. Bad lines drop
// and count; they never throw and never silently move a station.
export function parseStationsText(text) {
  const points = [];
  let dropped = 0;
  for (const line of String(text || '').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const parts = trimmed.split(/[,\s]+/).filter(Boolean).map(Number);
    if (parts.length >= 2 && parts.slice(0, 2).every(Number.isFinite)) {
      points.push([parts[0], parts[1]]);
    } else dropped++;
  }
  return { points, dropped };
}
export function formatStationsText(stations) {
  if (!Array.isArray(stations)) return '';
  return stations.filter(p => Array.isArray(p) && p.length >= 2)
    .map(p => p[0] + ', ' + p[1]).join('\n');
}

// One panel edit in, a new validated plan out. The input plan is not
// changed. An unknown field or a bad number keeps the old value and
// says so in "error"; the panel shows it, never hides it.
export function applyPlanEdit(config, key, value) {
  const field = PLAN_FIELDS.find(f => f.key === key);
  const cfg = footTrafficConfig(null, config);
  if (!field) return { config: cfg, error: 'unknown plan field: ' + key };
  if (field.kind === 'text') {
    const text = simText(value);
    if (!text) return { config: cfg, error: 'plan name must not be empty' };
    cfg.label = text;
  } else if (field.kind === 'preset') {
    if (!FOOT_TRAFFIC_PRESETS[value]) {
      return { config: cfg, error: 'unknown preset: ' + value };
    }
    // A preset switch starts from that preset default plan. The name
    // the user typed stays.
    const next = footTrafficConfig(null, { preset: value, label: cfg.label });
    return { config: next, error: null };
  } else if (field.kind === 'stations') {
    const parsed = parseStationsText(value);
    cfg.stations = parsed.points.length ? parsed.points : null;
    return { config: footTrafficConfig(null, cfg),
      error: parsed.dropped
        ? parsed.dropped + ' station line(s) dropped as unreadable' : null,
      dropped: parsed.dropped };
  } else {
    const num = Number(value);
    if (!Number.isFinite(num)) {
      return { config: cfg, error: field.label + ' must be a number' };
    }
    planSet(cfg, key, Math.min(field.max, Math.max(field.min, num)));
  }
  return { config: footTrafficConfig(null, cfg), error: null };
}
export function planFieldValue(config, key) {
  const cfg = footTrafficConfig(null, config);
  if (key === 'stations') return formatStationsText(cfg.stations);
  const value = planGet(cfg, key);
  return value === undefined ? '' : value;
}

// Named plans in injected storage (localStorage in the page, a plain
// object in tests). One key holds all plans as JSON. A corrupt store
// reads as empty and says so; it never throws into the page.
export const PLAN_STORE_KEY = 'am-model-viewer.plans/1';
export function createPlanStore(storage) {
  const read = () => {
    try {
      const raw = storage && storage.getItem
        ? storage.getItem(PLAN_STORE_KEY) : null;
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
        ? parsed : {};
    } catch { return {}; }
  };
  const write = plans => {
    if (storage && storage.setItem) {
      storage.setItem(PLAN_STORE_KEY, JSON.stringify(plans));
    }
  };
  return {
    list() { return Object.keys(read()).sort(); },
    get(name) {
      const plans = read();
      return plans[name] ? footTrafficConfig(null, plans[name]) : null;
    },
    save(name, config) {
      const clean = simText(name);
      if (!clean) return { error: 'a saved plan needs a name' };
      const plans = read();
      plans[clean] = footTrafficConfig(null, config);
      write(plans);
      return { error: null, name: clean, plans: Object.keys(plans).sort() };
    },
    remove(name) {
      const plans = read();
      delete plans[name];
      write(plans);
      return Object.keys(plans).sort();
    },
  };
}

// Two cards side by side: [label, a, b, delta] rows as text. Missing
// numbers read as --, never as zero.
export function comparePlanCards(cardA, cardB) {
  const rows = [];
  const num = (v, d) => (Number.isFinite(v) ? v.toFixed(d) : '--');
  const add = (label, a, b, digits) => {
    const delta = Number.isFinite(a) && Number.isFinite(b)
      ? num(b - a, digits) : '--';
    rows.push([label, num(a, digits), num(b, digits), delta]);
  };
  const a = cardA || {}, b = cardB || {};
  add('people on floor', a.peopleOnFloor, b.peopleOnFloor, 0);
  add('staff miles / 12 h', a.staffMiles12h ?? a.nurseMiles12h,
    b.staffMiles12h ?? b.nurseMiles12h, 2);
  add('room visits / shift', a.visitsPerShift, b.visitsPerShift, 0);
  add('rooms per staff', a.roomsPerRN, b.roomsPerRN, 1);
  add('call wait avg, min', a.callWaitAvgMin, b.callWaitAvgMin, 1);
  add('call wait p90, min', a.callWaitP90Min, b.callWaitP90Min, 1);
  add('calls waiting', a.callsWaiting, b.callsWaiting, 0);
  add('heat lobby, s per cell', a.heat && a.heat.lobbyAvg,
    b.heat && b.heat.lobbyAvg, 0);
  add('heat corridor, s per cell', a.heat && a.heat.corridorAvg,
    b.heat && b.heat.corridorAvg, 0);
  return rows;
}

// Run two plans headless for the same simulated time and compare.
// opts: { seconds (real step seconds, default 120), seed, hour }.
// Each side returns its card and heat data, so the page can show the
// two cards and swap the heat map between the plans.
export function runPlanComparison(data, configA, configB, opts) {
  const o = ftIsObject(opts) ? opts : {};
  const seconds = Number.isFinite(o.seconds)
    ? Math.min(3600, Math.max(1, o.seconds)) : 120;
  const run = config => {
    const sim = createFootTrafficSim({ data, config,
      seed: o.seed === undefined ? 7 : o.seed });
    if (!sim.enabled) return { enabled: false, card: null, heat: null,
      label: footTrafficConfig(data, config).label };
    if (Number.isFinite(o.hour)) sim.jumpTo(o.hour);
    let left = seconds;
    while (left > 0) {
      const dt = Math.min(5, left);
      sim.advance(dt);
      left -= dt;
    }
    return { enabled: true, label: sim.config.label,
      preset: sim.config.preset, card: sim.card(), heat: sim.heatData(),
      stations: sim.get().stations };
  };
  const a = run(configA), b = run(configB);
  return { a, b, rows: comparePlanCards(a.card, b.card), seconds };
}
