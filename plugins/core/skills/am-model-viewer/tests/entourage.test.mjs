// Entourage figures (issue #323): the vertex-shader rig, clothing by
// role, neutral procedural figures, the external GLB check, the
// override-pass rule and the level of detail. The fixture is the
// procedural figure itself plus a synthetic GLB. No client data.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { core } from './load-core.mjs';
import { buildViewerHtml, validateData } from '../../../../../mods/am-model-viewer/viewer/build.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../../../../..');
const TEMPLATE = readFileSync(resolve(root, 'mods/am-model-viewer/viewer/template.html'), 'utf8');
const {
  ENTOURAGE, ROLE_PALETTES, INTERFACE_ACCENT, FIGURE_SHADER_HEAD, FIGURE_BUDGET,
  roleColor, rolePalette, hexHue, hueDistance, figureLook, figureLookByIndex,
  figureVariantKey, figureForPerson, connectedPieces, segmentFigure,
  rigFigureMesh, figureColors, gaitPhase, gaitAmplitude, gaitPose,
  deformFigureVertex, figuresConfig, assignFigureLod, createOverrideGuard,
  parseGlbJson, inspectFigureAsset, decodeGlbFigure, buildProceduralFigure,
  buildSimpleFigure, buildFigureDot, minimapLayout, minimapDrawList,
} = core;
const DEG = Math.PI / 180;
const standing = buildProceduralFigure('standing-a');
const seg = segmentFigure(standing);
const rigged = rigFigureMesh(standing, seg);
const labelVerts = label => seg.labels
  .map((l, v) => (l === label ? v : -1)).filter(v => v >= 0);

test('joints are measured at the pilot shares of height', () => {
  const { joints } = seg;
  assert.ok(Math.abs(joints.heightFt - ENTOURAGE.heightFt) < 0.1);
  assert.ok(Math.abs(joints.crotchZ / joints.heightFt - 0.47) < 0.01);
  assert.ok(Math.abs(joints.hipZ / joints.heightFt - 0.50) < 0.01);
  assert.ok(Math.abs(joints.kneeZ / joints.heightFt - 0.28) < 0.01);
  assert.ok(Math.abs(joints.armpitZ / joints.heightFt - 0.72) < 0.01);
  assert.equal(joints.armsFound, true, 'arms separate below the armpit');
  for (const side of ['left', 'right']) {
    assert.ok(joints.shoulder[side][2] > joints.armpitZ, side + ' shoulder above armpit');
    assert.ok(joints.elbow[side][2] < joints.shoulder[side][2], side + ' elbow below shoulder');
    assert.ok(Math.abs(joints.elbow[side][2] / joints.heightFt - 0.61) < 0.04);
  }
  assert.ok(joints.shoulder.left[1] > 0 && joints.shoulder.right[1] < 0);
});

test('segmentation reads head, hair, torso, arms, hands, legs and shoes', () => {
  for (const label of ['hair', 'head', 'neck', 'torso', 'arm', 'hand', 'hips', 'leg', 'shoe']) {
    assert.ok(labelVerts(label).length > 0, label + ' present');
  }
  const b = segmentFigure(buildProceduralFigure('standing-b'));
  assert.equal(b.joints.armsFound, true, 'second figure also rigs its arms');
  const chair = segmentFigure(buildProceduralFigure('wheelchair'));
  for (const label of ['seat', 'back', 'frame', 'wheel', 'caster', 'head', 'torso', 'leg']) {
    assert.ok(chair.labels.includes(label), 'wheelchair ' + label + ' present');
  }
});

test('arms that touch the body below the armpit stay still, and say so', () => {
  // Bridge the left arm to the torso with two triangles below the
  // armpit: connectivity can no longer separate that arm.
  const armVertex = seg.labels.findIndex((l, v) => l === 'arm' && seg.armSide[v] === 1);
  const torsoVertex = seg.labels.findIndex((l, v) => l === 'torso'
    && standing.positions[v * 3 + 2] < seg.joints.armpitZ
    && Math.abs(standing.positions[v * 3 + 1]) < 0.2);
  const indices = Uint32Array.from([...standing.indices,
    armVertex, torsoVertex, torsoVertex, armVertex, armVertex, torsoVertex]);
  const merged = segmentFigure({ ...standing, indices });
  assert.equal(merged.joints.shoulder.left, undefined, 'left arm not separated');
  assert.ok(merged.joints.shoulder.right, 'right arm still separated');
});

test('rig weights fade over the hips and hold the torso still', () => {
  const at = (label, pick) => labelVerts(label)
    .sort((a, b) => standing.positions[a * 3 + 2] - standing.positions[b * 3 + 2])[pick];
  const ankle = at('leg', 0), thigh = at('leg', -1) || labelVerts('leg').at(-1);
  assert.ok(rigged.rig[ankle * 4] > 0.9, 'leg weight full at the ankle');
  assert.ok(rigged.rig[ankle * 4 + 2] > 0.9, 'shin weight full below the knee');
  assert.ok(Math.abs(rigged.rig[ankle * 4 + 1]) === 1, 'side is plus or minus one');
  for (const v of labelVerts('torso')) assert.equal(rigged.rig[v * 4], 0);
  for (const v of labelVerts('head')) assert.equal(rigged.rig[v * 4], 0);
  const hand = labelVerts('hand')[0];
  assert.ok(rigged.rig[hand * 4 + 3] > 0.9, 'arm weight full at the hand');
  assert.ok(rigged.rig2[hand * 4 + 1] > 0.9, 'elbow weight full below the elbow');
  assert.ok(thigh >= 0);
  const chair = buildProceduralFigure('wheelchair');
  const chairRig = rigFigureMesh(chair);
  assert.ok(chairRig.rig.every(w => w === 0), 'wheelchair figure holds still');
  // Modelled normals stay: the rig never recomputes them.
  for (let v = 0; v < standing.positions.length / 3; v++) {
    const n = Math.hypot(standing.normals[v * 3], standing.normals[v * 3 + 1],
      standing.normals[v * 3 + 2]);
    assert.ok(Math.abs(n - 1) < 0.01, 'smooth unit normal at ' + v);
  }
});

test('role colours are the accepted set, apart by hue, accent reserved', () => {
  assert.equal(ROLE_PALETTES.nurse.primary, '#1b3a6b', 'nurse navy');
  assert.equal(ROLE_PALETTES.doctor.primary, '#f2f2ee', 'doctor white');
  assert.equal(ROLE_PALETTES.patient.primary, '#d98a9e', 'patient rose');
  assert.equal(ROLE_PALETTES.visitor.primary, '#e07b24', 'visitor orange');
  assert.equal(ROLE_PALETTES.support.primary, '#2e7d4f', 'support green');
  assert.equal(ROLE_PALETTES.wheelchair.primary, '#c9a227', 'wheelchair gold');
  const roles = ['nurse', 'patient', 'visitor', 'support', 'wheelchair'];
  for (const a of roles) {
    assert.equal(roleColor(a), ROLE_PALETTES[a].primary, 'minimap dot matches figure: ' + a);
    assert.ok(hueDistance(ROLE_PALETTES[a].primary, INTERFACE_ACCENT) > 40,
      a + ' clear of the interface accent');
    for (const b of roles) {
      if (a < b) assert.ok(hueDistance(ROLE_PALETTES[a].primary, ROLE_PALETTES[b].primary) > 15,
        a + ' and ' + b + ' read apart');
    }
  }
  assert.equal(hexHue(ROLE_PALETTES.doctor.primary), null, 'doctor white is a gray');
  for (let look = 0; look < 3; look++) {
    const top = figureLookByIndex('visitor', look).top;
    assert.ok(hueDistance(top, ROLE_PALETTES.nurse.primary) > 60, 'visitor top clear of navy');
    assert.ok(hueDistance(top, INTERFACE_ACCENT) > 60, 'visitor top clear of accent');
  }
});

test('clothing colours dress the segments; looks vary skin and hair', () => {
  const nurse = figureColors(seg, 'nurse', 0);
  const doctor = figureColors(seg, 'doctor', 0);
  const torso = labelVerts('torso')[0], leg = labelVerts('leg')[0];
  const rgb = (colors, v) => [...colors.slice(v * 3, v * 3 + 3)];
  assert.ok(rgb(nurse.colors, torso)[2] > rgb(nurse.colors, torso)[0], 'nurse torso is navy');
  assert.ok(rgb(doctor.colors, torso)[0] > 0.85, 'doctor torso is white');
  assert.ok(rgb(doctor.colors, leg)[0] < 0.1, 'doctor trousers are dark');
  const skins = new Set([0, 1, 2].map(look =>
    figureColors(seg, 'nurse', look).look.skin));
  assert.ok(skins.size >= 2, 'seeded looks vary skin');
  assert.equal(figureLook('nurse', 'n1', 3).look, figureLook('nurse', 'n1', 3).look);
  assert.equal(figureVariantKey('standing-a', 'nurse', 1), 'standing-a|nurse|1');
  // Any figure can take any role; the wheelchair is equipment.
  assert.ok(['standing-a', 'standing-b'].includes(figureForPerson({ id: 'x', role: 'nurse' })));
  assert.equal(figureForPerson({ id: 'x', role: 'wheelchair' }), 'wheelchair');
  assert.equal(figureForPerson({ id: 'x', role: 'nurse', figure: 'standing-b' }), 'standing-b');
});

test('gait phase comes from ground covered and amplitude from speed', () => {
  assert.ok(Math.abs(gaitPhase(ENTOURAGE.strideFt) - Math.PI * 2) < 1e-9);
  assert.equal(gaitAmplitude(0), 0, 'standing still');
  assert.equal(gaitAmplitude(0.1), 0);
  assert.ok(gaitAmplitude(2.2) > 0.3 && gaitAmplitude(2.2) < 0.7);
  assert.equal(gaitAmplitude(ENTOURAGE.fullSpeedFtS), 1);
  assert.equal(gaitAmplitude(99), 1, 'amplitude caps');
});

test('gait pose holds the accepted ranges at four phases', () => {
  const poses = [0, Math.PI / 2, Math.PI, 3 * Math.PI / 2].map(p => gaitPose(p, 1));
  assert.ok(Math.abs(poses[1].thighLeft - 23 * DEG) < 1e-9, 'thigh +23 deg');
  assert.ok(Math.abs(poses[3].thighLeft + 23 * DEG) < 1e-9, 'thigh -23 deg');
  assert.ok(Math.abs(poses[0].kneeLeft - 60 * DEG) < 1e-9, 'knee peak 60 in the swing');
  assert.ok(Math.abs(poses[2].kneeLeft - 6 * DEG) < 1e-9, 'knee 6 at stance');
  assert.ok(poses[0].ankleLeft > 0 && poses[2].ankleLeft === 0, 'toe lifts in swing only');
  assert.ok(poses[1].armLeft < 0 && poses[1].thighLeft > 0, 'arm swings against the leg');
  assert.ok(poses[3].elbowLeft > poses[1].elbowLeft, 'more elbow bend on forward swing');
  assert.ok(poses[0].rise > poses[1].rise && poses[2].rise > poses[1].rise,
    'body rises at mid-stance, twice a cycle');
  const still = gaitPose(1.2, 0);
  assert.ok(Object.values(still).every(v => v === 0), 'amplitude 0 is the standing pose');
});

test('deformation swings the leg, bends the knee forward, lifts the toe', () => {
  const { joints } = seg;
  const foot = [0.3, 0.46, 0.1], footRig = [1, 1, 1, 0], footRig2 = [0, 0, 1, 0];
  const still = deformFigureVertex(foot, footRig, footRig2, joints, gaitPose(0.7, 0));
  assert.deepEqual(still, foot, 'standing figure does not deform');
  const forward = deformFigureVertex(foot, footRig, footRig2, joints, gaitPose(Math.PI / 2, 1));
  assert.ok(forward[0] > foot[0] + 0.5, 'left foot swings forward: ' + forward[0]);
  const back = deformFigureVertex(foot, footRig, footRig2, joints, gaitPose(3 * Math.PI / 2, 1));
  assert.ok(back[0] < foot[0] - 0.5, 'left foot swings back');
  // Knee bend in the swing pulls the foot back and up, never forward
  // through the shin (the baked-pose backward knee).
  const swing = deformFigureVertex(foot, footRig, footRig2, joints, gaitPose(0, 1));
  assert.ok(swing[2] > foot[2] + 0.3, 'foot lifts in the swing: ' + swing[2]);
  const hand = [0.06, 1.03, 2.36], handRig = [0, 1, 0, 1], handRig2 = [1, 1, 0, 0];
  const armForward = deformFigureVertex(hand, handRig, handRig2, joints,
    gaitPose(3 * Math.PI / 2, 1));
  assert.ok(armForward[0] > hand[0] + 0.2, 'left hand forward when left leg is back');
});

test('shader chunk deforms shin, then leg, arms against legs, with rise', () => {
  for (const token of ['attribute vec4 aRig;', 'attribute vec2 aGait;',
    'amFigureDeform', 'uFigureJoints', 'uShoulderLeft', 'uElbowRight']) {
    assert.ok(FIGURE_SHADER_HEAD.includes(token), token);
  }
  const kneeAt = FIGURE_SHADER_HEAD.indexOf('amSwing(p, kneePivot, -knee');
  const hipAt = FIGURE_SHADER_HEAD.indexOf('amSwing(p, hipPivot, thigh');
  assert.ok(kneeAt > 0 && hipAt > kneeAt, 'shin about the knee, then leg about the hip');
  assert.ok(FIGURE_SHADER_HEAD.includes('0.40143'), 'thigh 23 deg in the shader');
  assert.ok(FIGURE_SHADER_HEAD.includes('pow(max(swing, 0.0), 1.5)'), 'knee peak in swing');
  assert.ok(FIGURE_SHADER_HEAD.includes('cos(2.0 * phase)'), 'rise at mid-stance');
  assert.ok(!FIGURE_SHADER_HEAD.includes('SkinnedMesh'));
  // The page patches colour and depth materials with the same chunk,
  // instances the variants, and never mirrors a gait.
  assert.ok(TEMPLATE.includes('FIGURE_SHADER_HEAD'));
  assert.ok(TEMPLATE.includes('customDepthMaterial'), 'shadow depth shares the deformation');
  assert.ok(TEMPLATE.includes('new THREE.InstancedMesh'), 'instanced, not SkinnedMesh');
  assert.ok(!TEMPLATE.includes('SkinnedMesh'));
  assert.ok(!/scale\.set\(-/.test(TEMPLATE), 'no negative-scale mirror gait');
  assert.ok(TEMPLATE.includes("geometry.setAttribute('position', base.position)"),
    'variants share the position buffer');
  assert.ok(TEMPLATE.includes("geometry.setAttribute('aRig', base.rig)"),
    'variants share the rig buffer');
  assert.ok(TEMPLATE.includes('figures: {'), 'test hook block present');
});

test('level of detail caps full figures at the 100-figure budget', () => {
  const people = Array.from({ length: 150 }, (_, i) => ({
    id: 'p' + i, role: 'nurse', pos: [i, 0, 0], heading: 0 }));
  const lod = assignFigureLod(people, [0, 0, 5], figuresConfig(null, null));
  const counts = { full: 0, simple: 0, dot: 0 };
  lod.forEach(level => counts[level]++);
  assert.equal(counts.full, 100, 'at most 100 full figures');
  assert.equal(counts.simple, 50);
  const far = assignFigureLod([{ id: 'a', pos: [900, 0, 0] }], [0, 0, 5], null);
  assert.equal(far.get('a'), 'dot', 'far away is a dot');
  const hidden = assignFigureLod([{ id: 'a', pos: [1, 0, 0], hidden: true }], [0, 0, 5], null);
  assert.equal(hidden.size, 0, 'hidden people are not drawn');
  const tris = standing.indices.length / 3;
  assert.ok(tris <= FIGURE_BUDGET.trianglesPerFigure, 'figure triangles ' + tris);
  assert.ok(100 * tris <= FIGURE_BUDGET.trianglesAtBudget);
  assert.ok(buildSimpleFigure().indices.length / 3 < tris / 4, 'simple figure is simple');
  assert.ok(buildFigureDot().indices.length / 3 < 60, 'dot is a dot');
  assert.deepEqual(figuresConfig({ simulation: { figures: { maxFull: 5 } } }).maxFull, 5);
  assert.equal(figuresConfig({ simulation: { figures: { maxFull: 'x' } } }).maxFull, 100);
  assert.ok(validateData({ elements: [], simulation: { figures: 3 } })
    .some(p => p.includes('simulation.figures')), 'build check rejects a bad figures value');
  assert.deepEqual(validateData({ elements: [], simulation: { figures: {} } }), []);
});

test('override guard hides rigged meshes for one pass and restores them', () => {
  const guard = createOverrideGuard();
  const a = guard.add({ visible: true }), b = guard.add({ visible: true });
  const hidden = guard.add({ visible: false });
  assert.equal(guard.countVisible(), 2);
  const during = guard.hideForOverride(() => guard.countVisible());
  assert.equal(during, 0, '0 figure meshes in the override pass');
  assert.equal(guard.countVisible(), 2, 'restored after the pass');
  assert.equal(hidden.visible, false, 'a hidden mesh stays hidden');
  assert.throws(() => guard.hideForOverride(() => { throw new Error('pass failed'); }));
  assert.equal(guard.countVisible(), 2, 'restored even when the pass throws');
  // A GTAO-style pass wrapped once: its renderOverride sees no figures.
  const seen = [];
  const pass = { renderOverride() { seen.push(guard.countVisible()); } };
  guard.wrapPass(pass);
  pass.renderOverride();
  assert.deepEqual(seen, [0]);
  assert.equal(a.visible && b.visible, true);
  // The pass counter: 10 frames, deterministic counts.
  const scene = {};
  const counts = guard.installPassCounter(scene);
  for (let i = 0; i < 10; i++) scene.onBeforeRender();
  assert.equal(counts.passes, 10);
  assert.deepEqual(counts.history, Array(10).fill(2));
  guard.hideForOverride(() => scene.onBeforeRender());
  assert.equal(counts.lastVisible, 0, 'counter reads 0 inside the override pass');
});

function syntheticGlb({ skins = 0, animations = 0, normals = true } = {}) {
  // One tetrahedron-ish figure in glTF Y-up: forward is -Z.
  const positions = new Float32Array([
    0, 1.7, 0, -0.4, 0, 0.2, 0.4, 0, 0.2, 0, 0, -0.5]);
  const normalData = new Float32Array([0, 1, 0, -1, 0, 0, 1, 0, 0, 0, 0, -1]);
  const indices = new Uint16Array([0, 1, 2, 0, 3, 1, 0, 2, 3, 1, 3, 2]);
  const bin = Buffer.concat([Buffer.from(positions.buffer),
    Buffer.from(normalData.buffer), Buffer.from(indices.buffer)]);
  const json = {
    asset: { version: '2.0' },
    meshes: [{ primitives: [{ attributes: normals
      ? { POSITION: 0, NORMAL: 1 } : { POSITION: 0 }, indices: 2 }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 4, type: 'VEC3' },
      { bufferView: 1, componentType: 5126, count: 4, type: 'VEC3' },
      { bufferView: 2, componentType: 5123, count: 12, type: 'SCALAR' },
    ],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: 48 },
      { buffer: 0, byteOffset: 48, byteLength: 48 },
      { buffer: 0, byteOffset: 96, byteLength: 24 },
    ],
    buffers: [{ byteLength: bin.length }],
    skins: Array.from({ length: skins }, () => ({})),
    animations: Array.from({ length: animations }, () => ({})),
  };
  const jsonText = JSON.stringify(json).padEnd(Math.ceil(JSON.stringify(json).length / 4) * 4, ' ');
  const total = 12 + 8 + jsonText.length + 8 + bin.length;
  const out = Buffer.alloc(total);
  out.writeUInt32LE(0x46546c67, 0); out.writeUInt32LE(2, 4); out.writeUInt32LE(total, 8);
  out.writeUInt32LE(jsonText.length, 12); out.writeUInt32LE(0x4e4f534a, 16);
  out.write(jsonText, 20);
  out.writeUInt32LE(bin.length, 20 + jsonText.length);
  out.writeUInt32LE(0x004e4942, 24 + jsonText.length);
  bin.copy(out, 28 + jsonText.length);
  return new Uint8Array(out);
}

test('external GLB loader checks skins and animations before assuming a rig', () => {
  const bytes = syntheticGlb();
  const json = parseGlbJson(bytes);
  const report = inspectFigureAsset(json);
  assert.deepEqual([report.skins, report.animations, report.rigged], [0, 0, false]);
  assert.ok(report.warning.includes('no skins and no animations'));
  const mesh = decodeGlbFigure(bytes, { heightFt: 5.7 });
  assert.equal(mesh.report.skins, 0);
  const zs = [...mesh.positions].filter((_, i) => i % 3 === 2);
  assert.ok(Math.abs(Math.max(...zs) - 5.7) < 0.01, 'scaled to figure height, feet at 0');
  assert.ok(Math.abs(Math.min(...zs)) < 0.01);
  // glTF forward (-Z) becomes viewer forward (+X): the toe vertex at
  // glTF z -0.5 lands at the largest viewer x.
  const xs = [...mesh.positions].filter((_, i) => i % 3 === 0);
  assert.equal(xs.indexOf(Math.max(...xs)), 3);
  assert.throws(() => decodeGlbFigure(syntheticGlb({ normals: false })),
    /no normals/, 'a figure with no modelled normals is refused');
  const riggedReport = inspectFigureAsset(parseGlbJson(syntheticGlb({ skins: 1, animations: 2 })));
  assert.deepEqual([riggedReport.rigged, riggedReport.animated], [true, true]);
  assert.throws(() => parseGlbJson(new Uint8Array([1, 2, 3])), /not a GLB/);
});

test('minimap dots match figure colours; the white doctor dot gets a ring', () => {
  const model = { available: true, surfaces: [], walls: [], doors: [] };
  const layout = minimapLayout({ min: [0, 0], max: [100, 60] }, 300, 200, 16);
  const list = minimapDrawList(model, [
    { id: 'd1', role: 'doctor', pos: [10, 10, 0] },
    { id: 'n1', role: 'nurse', pos: [20, 10, 0] },
  ], [], null, layout, 0);
  assert.equal(list.people[0].color, '#f2f2ee');
  assert.equal(list.people[0].stroke, '#3a3a38', 'dark ring on the light plan fill');
  assert.equal(list.people[1].color, roleColor('nurse'));
  assert.equal(list.people[1].stroke, null);
});

test('built page carries the figures hook and role colours', () => {
  const html = buildViewerHtml({
    template: TEMPLATE,
    core: readFileSync(resolve(root, 'mods/am-model-viewer/viewer/viewer-core.mjs'), 'utf8'),
    data: { schema: 'am-model-viewer/1', units: 'ft', elements: [],
      simulation: { figures: {} } },
    title: 'Synthetic',
  });
  assert.ok(html.includes('amFigureDeform'), 'rig shader in the page');
  assert.ok(html.includes('#1b3a6b'), 'nurse navy in the page');
  assert.ok(html.includes('overrideCheck'), 'override check hook in the page');
  assert.ok(rolePalette('nurse').torso === '#1b3a6b');
});
