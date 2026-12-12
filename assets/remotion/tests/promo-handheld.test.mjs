// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {test} from 'node:test';
import {pathToFileURL} from 'node:url';
import {createHandheld, validateHandheld} from '../effects/promo-handheld.mjs';
import {runtimeLocation} from '../runtime.mjs';

const layer = {type: 'handheld', screen: 'one', alternate: 'two', shell: '#39AABB', accent: '#dd1857'};

test('handheld requires two image references and only accepts six-digit shell and accent colors', () => {
  validateHandheld(layer);
  validateHandheld({type: 'handheld', screen: 'x', alternate: 'y'});
  for (const invalid of [{type: 'other'}, {screen: ' '}, {alternate: 2}, {shell: 'red'}, {accent: null}, {logo: 'x'}]) {
    assert.throws(() => validateHandheld({...layer, ...invalid}), /handheld/);
  }
  assert.throws(() => createHandheld(null, layer, 1280, 720, {one: {width: 0, height: 1}}), /unloaded.*one/);
});

test('handheld reframes the actual Three meshes on seek and releases one renderer per device', async t => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const T = await import(pathToFileURL(path.join(dir, 'node_modules/three/build/three.module.js')).href);
  // Exercise the installed geometry and camera code without a browser or GPU.
  const context = {fillRect() {}, fillText() {}, scale() {}, createRadialGradient: () => ({addColorStop() {}})};
  const previous = globalThis.document;
  t.after(() => {
    if (previous === undefined) delete globalThis.document;
    else globalThis.document = previous;
  });
  globalThis.document = {createElement: () => ({getContext: () => context})};
  const one = {naturalWidth: 1920, naturalHeight: 1080}, two = {width: 512, height: 512};
  for (const [width, height] of [[1280,720], [720,1280]]) {
    let current, created = 0, disposed = 0, lost = 0, releasedTextures = 0, copies = 0;
    const bounds = new T.Box3();
    class WebGLRenderer {
      capabilities = {getMaxAnisotropy: () => 8};
      domElement = {};
      constructor() { created++; }
      setSize(w, h) { assert.deepEqual([w,h], [width,height]); }
      render(scene, camera) {
        scene.updateMatrixWorld();
        camera.updateMatrixWorld();
        const gear = scene.children.find(node => node.isGroup);
        const panel = gear.children.find(part => part.material.uniforms?.firstImage);
        const u = panel.material.uniforms;
        if (!current) {
          for (const part of gear.children) {
            part.geometry.computeBoundingBox();
            bounds.union(part.geometry.boundingBox.clone().applyMatrix4(part.matrix));
          }
          assert.equal(u.firstImage.value.image, one);
          assert.equal(u.secondImage.value.image, two);
          assert.deepEqual(u.firstCrop.value.toArray(), [1,1]);
          assert.deepEqual(u.secondCrop.value.toArray(), [1,9/16]);
          for (const image of [u.firstImage, u.secondImage]) {
            image.value.addEventListener('dispose', () => releasedTextures++);
          }
        }
        const clip = new T.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).multiply(gear.matrixWorld);
        current = {
          progress: u.progress.value, sweep: u.sweep.value, rotation: gear.rotation.toArray(),
          lcd: panel.geometry.boundingBox.max.clone().applyMatrix4(panel.matrixWorld).project(camera),
          body: bounds.clone().applyMatrix4(clip),
        };
      }
      dispose() { disposed++; }
      forceContextLoss() { lost++; }
    }
    const ctx = {drawImage(_canvas, ...args) { copies++; assert.deepEqual(args, [0, 0, width, height]); }};
    const device = createHandheld({...T, WebGLRenderer}, layer, width, height, {one, two});
    const seek = frame => { device.draw(ctx, frame/30); return current; };
    const start = seek(0), mid = seek(38), end = seek(104);
    assert.deepEqual(start.lcd, end.lcd);
    assert.ok(Math.abs(start.lcd.y - 1) < 1e-6 && start.lcd.x >= 1 - 1e-6);
    assert.ok(mid.body.max.x > .6);
    assert.notEqual(mid.rotation[1], 0);
    assert.equal(start.sweep, 0);
    assert.equal(end.sweep, 0);
    assert.equal(seek(16).progress, 0);
    assert.equal(seek(21.5).progress, .5);
    assert.equal(seek(27).progress, 1);
    assert.deepEqual(seek(38), mid);
    assert.deepEqual(seek(151), end);
    assert.equal(copies, 8);
    for (let frame = 16; frame <= 84; frame++) {
      const {min, max} = seek(frame).body;
      assert.ok(min.x > -1 && min.y > -1 && max.x < 1 && max.y < 1, `${width}x${height} frame ${frame}`);
    }
    device.dispose();
    device.dispose();
    assert.deepEqual([created, disposed, lost, releasedTextures], [1, 1, 1, 2]);
    assert.throws(() => seek(38), /disposed/);
  }
});
