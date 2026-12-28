// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { runtimeLocation } from '../runtime.mjs';
import { armAt, pedestrian, strideAt } from '../../city-story/pedestrian.mjs';
import { seekAnimation } from '../../city-story/roam-camera.mjs';
import { streetClearances } from '../../city-story/street-clearance.mjs';

const distance = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
const near = (a, b, eps = 1e-8) => assert.ok(Math.abs(a - b) < eps, a + ' vs ' + b);

test('an unsampled crossing, diagonal corner and rotated cart are measured in metres', () => {
  const r = { name: 'R', x: 0, z: -1, speed: 1 };
  const fixtures = [{ name: 'Cart', x: 1.5, z: 0, width: 1, depth: 2, yaw: Math.PI / 2 }];
  const [crossing, cart, far] = streetClearances({
    people: [r, { name: 'L', x: 0, z: 1.017, speed: 1, yaw: Math.PI }],
    fixtures,
    duration: 2,
  });
  near(crossing.metres, 0);
  near(crossing.seconds, 1.0085);
  assert.equal(crossing.kind, 'person');
  for (const row of [cart, far]) {
    assert.equal(row.other, 'Cart');
    near(row.metres, 0.5);
  }
  const [corner] = streetClearances({
    people: [{ name: 'Turn', x: -2, z: 1, speed: Math.SQRT2, yaw: Math.PI / 4 }],
    fixtures: [{ name: 'Bench', x: 0, z: 0, width: 2, depth: 2 }],
    duration: 3,
  });
  near(corner.metres, Math.SQRT1_2);
  near(corner.seconds, 0.5);
  const [inside] = streetClearances({ people: [r], fixtures: [{ ...fixtures[0], x: 0 }], duration: 2 });
  near(inside.metres, 0);
  near(inside.seconds, 0.5);
  const [pair] = streetClearances({ people: [r, { name: 'Standing', x: 0, z: 1 }], duration: 0 });
  near(pair.metres, 2);
  near(pair.seconds, 0);
  for (const p of [r, { ...r, name: '', x: 1 }, { ...r, name: 'S', speed: NaN }])
    assert.throws(() => streetClearances({ people: [r, p], duration: 1 }));
  assert.throws(() =>
    streetClearances({ people: [r], fixtures: [{ ...fixtures[0], width: 0 }], duration: 1 }),
  );
  assert.throws(() => streetClearances({ people: [r], duration: -1 }));
});

test('feet stay planted through the support phase and both legs keep their length', () => {
  for (const step of [0.2, 0.47, 0.59])
    for (const period of [0.7, 1.13, 2]) {
      const gait = { step, period, phase: 0.217 };
      let previous;
      for (let k = -12; k <= 240; k++) {
        const state = strideAt(k / 60, gait);
        for (const [i, leg] of state.legs.entries()) {
          near(distance(leg.hip, leg.knee), 0.432);
          near(distance(leg.ankle, leg.knee), 0.43);
          assert.ok(leg.ankle[1] >= 0.086);
          const prior = previous?.legs[i];
          if (leg.grounded) {
            near(leg.ankle[1], 0.086);
            near(leg.toe, 0);
            if (prior?.grounded) {
              near(leg.ankle[0], prior.ankle[0]);
              near(leg.ankle[2] + state.advance, prior.ankle[2] + previous.advance);
            }
          }
        }
        previous = state;
      }
      const a = strideAt(0.16, gait),
        b = strideAt(0.16 + period, gait);
      near(b.advance - a.advance, 2 * step);
      near(distance(a.legs[0].ankle, b.legs[0].ankle), 0);
    }
});

test('reject unplayable gaits, duplicate-prone names and oversized tracks before meshing', () => {
  for (const gait of [{ period: 0 }, { step: 0.75 }, { phase: NaN }, { period: Infinity }])
    assert.throws(() => strideAt(0, gait));
  for (const options of [
    { name: '' },
    { name: 'A.1' },
    { name: 'A', seed: -2 },
    { name: 'A', role: 'bogus' },
    { name: 'A', fps: -1 },
    { name: 'A', duration: 1000 },
  ])
    assert.throws(() => pedestrian(null, options), /模型名|步行动画/);
});

test('either hand follows the handle without stretching the arm', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const T = await import(pathToFileURL(path.join(dir, 'node_modules/three/build/three.module.js')));
  const { root } = pedestrian(T, { name: 'Vendor', role: 'serve', seed: 3 });
  for (const side of [-1, 1]) {
    const index = side < 0 ? 0 : 1;
    const upper = root.getObjectByName('Vendor_upper' + index);
    const lower = root.getObjectByName('Vendor_lower' + index);
    const anchor = upper.position.clone();
    const gripAt = (t) =>
      new T.Vector3(
        side * (0.17 + 0.1 * Math.sin(t)),
        1.28 + 0.043 * Math.sin(t * 3),
        0.44 + 0.06 * Math.cos(t),
      );
    for (const target of [
      anchor.clone().add(new T.Vector3(0.765 * side, -1.55, 0).normalize().multiplyScalar(0.4)),
      ...Array.from({ length: 121 }, (_, i) => gripAt(i / 18)),
    ]) {
      const goal = target.clone();
      const result = armAt(T, upper.position, target, side);
      upper.quaternion.copy(result.upper);
      lower.position.copy(result.elbow);
      lower.quaternion.copy(result.lower);
      near(upper.localToWorld(new T.Vector3(0, -0.295, 0)).distanceTo(result.elbow), 0);
      near(lower.localToWorld(new T.Vector3(0, -0.301, 0)).distanceTo(goal), 0);
      near(result.elbow.distanceTo(goal), 0.301);
      assert.deepEqual(anchor, upper.position);
      assert.deepEqual(goal, target);
    }
    for (const bad of [anchor, new T.Vector3(2, 1, 0.21), new T.Vector3(NaN, 0, 0), null])
      assert.throws(() => armAt(T, anchor, bad, side));
    assert.throws(() => armAt(T, anchor, gripAt(0), 0));
  }
});

test('real mesh and keyframes support out-of-order seeking, all poses and both shoes', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const T = await import(pathToFileURL(path.join(dir, 'node_modules/three/build/three.module.js')));
  for (const role of ['serve', 'look', 'wait', 'dine']) {
    const { root, tracks } = pedestrian(T, { name: 'Visitor', role, seed: 7 });
    assert.equal(tracks.length, 0);
    const box = new T.Box3().setFromObject(root, true);
    near(box.min.y, 0, 1e-5);
    assert.ok(box.max.y < (role === 'dine' ? 1.4 : 1.85));
    assert.ok(box.max.y > (role === 'dine' ? 1.2 : 1.63));
  }
  const gait = { step: 0.547, phase: 0.128 };
  const { root, tracks } = pedestrian(T, {
    name: 'Walker',
    seed: 32,
    role: 'walk',
    duration: 2.41,
    fps: 24,
    gait,
  });
  const mixer = new T.AnimationMixer(root);
  const clip = new T.AnimationClip('Crossing', -1, tracks);
  assert.ok(clip.validate());
  mixer.clipAction(clip).play();
  assert.equal(new Set(tracks.map((t) => t.name)).size, tracks.length);
  assert.equal(new Set(root.children.map((m) => m.name)).size, root.children.length);
  for (const mesh of root.children) {
    assert.ok(mesh.isMesh && mesh.material.vertexColors);
    const a = mesh.geometry.attributes;
    assert.ok(a.position.count && a.position.count === a.normal.count && a.normal.count === a.color.count);
    for (const attr of Object.values(a)) assert.ok(attr.array.every(Number.isFinite));
  }
  for (const f of [13, 51, 0, 32, 13, 57]) {
    mixer.setTime(f / 24);
    const { advance, legs } = strideAt(f / 24, gait);
    for (const [k, leg] of legs.entries()) {
      const shoe = root.getObjectByName('Walker_shoe' + k);
      const expected = [...leg.ankle];
      expected[2] += advance;
      near(distance(shoe.getWorldPosition(new T.Vector3()).toArray(), expected), 0, 1e-5);
    }
  }
  // Reuse the very same GLB for baked, looping, and backward-seeking shots.
  const first = 350;
  for (const [baked, offset, seconds] of [
    [true, 0, 1 / 24],
    [true, 4, 5 / 24],
    [true, 62, 2.41],
    [true, 3, 4 / 24],
    [false, 0, 0],
    [false, 62, 62 / 24 - 2.41],
    [true, 20, 21 / 24],
  ]) {
    seekAnimation(T, mixer, [mixer.clipAction(clip)], { first, cycles: baked }, first + offset, 24);
    near(root.position.z, strideAt(seconds, gait).advance, 1e-5);
  }
});
