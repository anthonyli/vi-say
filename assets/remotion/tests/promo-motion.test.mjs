// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {catalog} from '../effects/catalog.mjs';
import {preparePromo} from '../promo.mjs';
import {createPromoPainter, PROMO_EFFECTS, validatePromo} from '../effects/promo-motion.mjs';

const demo = fileURLToPath(new URL('../../production/promo/demo.json', import.meta.url));
const clip = {width: 720, height: 1280, fps: 30, duration: 2};
const bg = {type: 'backdrop', start: 0, duration: 2, color: '#abcdef'};

test('the catalog exposes working promo layers separately from cartoon scenes', async () => {
  const data = catalog();
  assert.deepEqual(data.promo.effects, PROMO_EFFECTS);
  assert.ok(!data.effects.some(({type}) => type === 'handheld'));
  const {timeline, assets} = await preparePromo(demo);
  assert.equal(assets.size, 0);
  assert.deepEqual(new Set(timeline.layers.map(layer => layer.type)), new Set(PROMO_EFFECTS));
  assert.ok(Object.values(timeline.images).every(url => url.startsWith('data:image/')));
  validatePromo({...timeline, width: 720, height: 1280});
});

test('timeline rejects unbound images, bad time ranges and unknown options before any bundling', () => {
  for (const patch of [{speed: 0}, {duration: 2.01}, {start: -1}, {type: 'never'}, {x: 1},
    {color: '#0000'}, {image: 'absent'}, {type: 'pixel-reveal', image: 'absent'}]) {
    assert.throws(() => validatePromo({...clip, layers: [{...bg, ...patch}]}), /layers\[0\]/);
  }
  assert.throws(() => validatePromo({...clip, layers: [bg], fps: 0}));
  assert.throws(() => validatePromo({...clip, layers: []}));
  assert.throws(() => validatePromo({...clip, layers: [bg], width: 101}));
  assert.throws(() => validatePromo({...clip, layers: [{type: 'ticker', start: 0, duration: 1, images: ['missing'], values: [{at: 0, count: 7, unit: 'items'}]}]}), /Missing image/);
});

test('only referenced media is staged, with local paths relative to the JSON', async t => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'promo-test-'));
  t.after(() => fs.rm(dir, {recursive: true, force: true}));
  const file = path.join(dir, 'motion.json');
  const spec = {...clip, images: {a: 'a.svg', b: 'a.svg', unused: 'unrelated.png'},
    layers: [{type: 'handheld', start: 0, duration: 2, screen: 'a', alternate: 'b'}]};
  await fs.writeFile(file, JSON.stringify(spec));
  await assert.rejects(preparePromo(file), /ENOENT/);
  const src = path.join(dir, 'a.svg');
  await fs.writeFile(src, '<svg xmlns="http://www.w3.org/2000/svg">' + ' '.repeat(140000) + '</svg>');
  const {timeline, assets} = await preparePromo(file);
  assert.deepEqual([...assets], [[src, 'texture-0.svg']]);
  assert.deepEqual(timeline.images, {a:'media/texture-0.svg', b:'media/texture-0.svg'});
});

test('drawing uses the clip clock, original layer order and half-open frame boundaries', () => {
  const calls = [];
  let saves = 0;
  const ctx = {
    clearRect() { calls.length = 0; }, save() { saves++; }, restore() { saves--; },
    fillRect() { calls.push(this.fillStyle); },
    strokeText() {}, fillText(ch, x, y) { calls.push([ch, x, y]); },
  };
  const caption = {type:'pop-text', start:.5, duration:1, speed:2, text:'AB'};
  function paint(spec, at) {
    const doc = {...clip, layers:[bg, spec]};
    validatePromo(doc);
    const painter = createPromoPainter(ctx, doc, {});
    painter.draw(at);
    assert.equal(saves, 0);
    return [...calls];
  }
  assert.deepEqual(paint(caption, .4), ['#abcdef']);
  assert.deepEqual(paint(caption, .6), paint({...caption, speed:1}, .7));
  assert.equal(calls.length, 3);
  assert.deepEqual(paint(caption, 1.5), ['#abcdef']);
  assert.deepEqual(paint(caption, 2), []);
});
