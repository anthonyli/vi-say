// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {drawPixel, validatePixel} from '../effects/promo-pixel.mjs';

// Capture Canvas2D commands without a native canvas dependency.
class Gradient {
  stops = [];
  addColorStop(...args) { this.stops.push(args); }
}
function render(spec, seconds, width = 1920, height = 1080, images = {}) {
  validatePixel(spec);
  const stack = [], calls = [];
  const ctx = {
    canvas: {width, height}, globalAlpha: .75,
    save() { stack.push(this.globalAlpha); },
    restore() { this.globalAlpha = stack.pop(); },
    drawImage(src, ...args) {
      assert.equal(src, spec.image ? images[spec.image] : this.canvas);
      calls.push(['image', ...args]);
    },
    fillRect(...args) { calls.push(['rect', ...args, this.fillStyle, this.globalAlpha]); },
    arc(...args) { calls.push(['ring', ...args, this.strokeStyle, this.globalAlpha]); },
    createLinearGradient() { return new Gradient(); },
    createRadialGradient(...args) { calls.push(['glow', ...args]); return new Gradient(); },
    fill() {}, stroke() {}, beginPath() {}, closePath() {},
  };
  for (const op of ['scale', 'translate', 'rotate', 'lineTo', 'rect', 'clip']) {
    ctx[op] = (...args) => calls.push([op === 'rect' ? 'mask' : op, ...args]);
  }
  drawPixel(ctx, spec, seconds, width, height, images);
  assert.equal(stack.length, 0);
  assert.equal(ctx.globalAlpha, .75);
  return op => calls.filter(([name]) => op ? name === op : name !== 'scale');
}

test('six effects seek deterministically in both orientations without relying on prior frames', () => {
  for (const [type, t] of Object.entries({coin: .4, 'pixel-cursor': 1.1, fireworks: 1, sparkles: .9, 'pixel-swipe': .3, glitch: .2})) {
    for (const [w, h] of [[1280, 720], [720, 1280]]) {
      const sample = time => render({type}, time, w, h)();
      const frame = sample(t);
      assert.ok(frame.length, type);
      assert.notDeepEqual(frame, sample(t + 1 / 30), type);
      assert.deepEqual(frame, sample(t), type);
      assert.deepEqual(sample(-1), []);
    }
  }
});

test('the coin spins, contracts, then bursts at the exact point of the cursor press', () => {
  const params = {at: 2, x: .25, y: .75, color: '#aabbcc'};
  const coin = t => render({type: 'coin', ...params}, t, 1080, 1920);
  const hand = t => render({type: 'pixel-cursor', ...params, fromX: .5, fromY: 1, scale: 1}, t, 1080, 1920);
  const face = coin(.9);
  assert.equal(face('lineTo').length, 42 * 16);
  assert.notDeepEqual(face('lineTo'), coin(1)('lineTo'));
  assert.ok(face('scale').at(-2)[1] > coin(1.95)('scale').at(-2)[1]);
  assert.deepEqual(hand(1.4)('translate'), [['translate', 540, 1920]]);
  for (const frame of [coin(2), hand(2)]) {
    assert.deepEqual(frame('translate'), [['translate', 270, 1440]]);
    assert.equal(frame('ring')[0].at(-2), params.color);
  }
  assert.equal(coin(2)('lineTo').length, 0);
  assert.equal(coin(2)('rect').length, 18 * 3);
  assert.ok(coin(2.2)('ring')[0][3] > coin(2)('ring')[0][3]);
  assert.deepEqual(hand(2)('scale').at(-1), ['scale', .8, .8]);
  assert.equal(hand(2)('ring').length, 2);
  assert.deepEqual(hand(2 + 19 / 30)(), []);
  assert.deepEqual(coin(2 + 20 / 30)(), []);
});

test('rockets climb before the cue, then burst with five samples per trail', () => {
  const sample = t => render({type: 'fireworks', bursts: [{at: 1, x: .25, y: .5, color: '#ff88ab'}]}, t);
  assert.deepEqual(sample(.5)(), []);
  const launch = sample(.6)('rect');
  assert.equal(launch.length, 24);
  assert.ok(launch[0][2] > sample(.9)('rect')[0][2]);
  assert.ok(launch[0].at(-1) > launch.at(-1).at(-1));
  assert.deepEqual(sample(1)('glow')[0].slice(1, 3), [480, 540]);
  assert.equal(sample(1)('rect').length, 1 + 104);
  const trails = sample(1.4)('rect');
  assert.equal(trails.length, 1 + 104 * 5);
  assert.ok(trails.some(row => row.at(-2) === '#ff88ab'));
  assert.deepEqual(sample(2.31)(), []);
});

test('the swipe crosses left to right and the glitch slices the current physical canvas only within its window', () => {
  const swipe = t => render({type: 'pixel-swipe'}, t)('rect');
  assert.equal(swipe(.3).length, 18 * 4);
  assert.ok(swipe(.25)[0][1] < swipe(.35)[0][1]);
  assert.deepEqual(swipe(.3 + 8 / 30), []);
  const glitch = t => render({type: 'glitch', at: 1}, t, 540, 960);
  assert.deepEqual(glitch(1 - 5 / 30)(), []);
  const images = glitch(1)('image');
  assert.equal(images.length, 24);
  assert.ok(images.some(([, , , , , dx]) => dx !== 0));
  for (const [, sx, sy, sw, sh, , dy, dw, dh] of images) {
    assert.deepEqual([sx, sw, dw, dy, dh], [0, 540, 540, sy, sh]);
    assert.ok(sy >= 0 && sy + sh <= 960);
  }
  assert.deepEqual(glitch(1 + 5 / 30)(), []);
});

test('bad parameters, nested fields and unbounded particle counts fail validation', () => {
  for (const spec of [
    {type: 'pixel-reveal'}, {type: 'pixel-reveal', image: ' '}, {type: 'pixel-reveal', image: 1},
    {type: 'coin', x: -1}, {type: 'coin', radius: 0}, {type: 'pixel-cursor', scale: Infinity},
    {type: 'pixel-cursor', fromY: 2}, {type: 'pixel-swipe', at: NaN}, {type: 'glitch', accent: 'red'},
    {type: 'sparkles', count: 1.5}, {type: 'sparkles', count: 513}, {type: 'glitch', radius: .3},
    ...[[], [null], [{at: -1}], [{colour: '#abcdef'}], [{start: 0}], Array(33).fill({})].map(bursts => ({type: 'fireworks', bursts})),
  ]) assert.throws(() => validatePixel(spec));
  validatePixel({type: 'sparkles', start: 1, duration: 1, speed: 2, count: 1, color: '#ABCDef'});
});

test('pixel reveal masks a centered cover image with 36 staggered rows and clears the edge at frame 18', () => {
  const layer = {type: 'pixel-reveal', image: 'dawn', color: '#abcd12'};
  for (const [w, h] of [[1280, 720], [720, 1280]]) {
    const sample = frame => render(layer, frame / 30, w, h, {dawn: {width: 800, height: 800}});
    assert.deepEqual(sample(0)(), []);
    const mid = sample(9), rows = mid('mask');
    assert.equal(rows.length, 36);
    assert.equal(mid('clip').length, 1);
    assert.ok(rows[0][3] < rows.at(-1)[3]);
    let bottom = 0;
    for (const [, , y, , height] of rows) {
      assert.equal(y, bottom);
      bottom += height;
    }
    assert.equal(bottom, h);
    assert.equal(mid('rect')[0].at(-2), layer.color);
    const full = [['image', (w - 1280) / 2, (h - 1280) / 2, 1280, 1280]];
    assert.deepEqual(mid('image'), full);
    assert.deepEqual(sample(18)(), full);
    assert.deepEqual(sample(20)(), full);
    assert.deepEqual(sample(9)(), mid());
  }
});

test('explicit cues and individual bursts must fall inside the speed-adjusted local clip', () => {
  const clip = {start: 5, duration: 1, speed: 2};
  for (const layer of [
    at => ({...clip, type: 'coin', at}),
    at => ({...clip, type: 'fireworks', bursts: [{at: .5}, {at}]}),
  ]) {
    for (const at of [-.1, NaN, Infinity, 2, 2.1]) assert.throws(() => validatePixel(layer(at)), /\.at/);
    validatePixel(layer(0));
    validatePixel(layer(1.9));
  }
});
