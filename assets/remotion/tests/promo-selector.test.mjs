// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {drawSelector, validateSelector} from '../effects/promo-selector.mjs';

// Keep the tests runnable without native Canvas or Remotion dependencies.
function render(spec, seconds, width = 1920, height = 1080, images = {}) {
  validateSelector(spec);
  const commands = [];
  let depth = 0;
  const ctx = {
    save() { depth++; },
    restore() { assert.ok(--depth >= 0); },
    getTransform() { return {a: 1, b: 0}; },
    createLinearGradient() { return {addColorStop() {}}; },
    measureText() { return {actualBoundingBoxAscent: 10, actualBoundingBoxDescent: 10}; },
    beginPath() {}, closePath() {}, fill() {}, stroke() {},
  };
  for (const op of ['scale', 'translate', 'rotate', 'roundRect', 'fillRect', 'arc', 'ellipse', 'moveTo', 'lineTo', 'fillText', 'drawImage', 'clip']) {
    ctx[op] = (...args) => commands.push([op, ...args]);
  }
  try {
    drawSelector(ctx, spec, seconds, width, height, images);
  } finally {
    assert.equal(depth, 0);
  }
  return op => op ? commands.filter(([name]) => name === op) : commands;
}

test('selector uses the 30 fps press, hold and rebound with a synchronized pointer', () => {
  const frame = f => render({type: 'selector'}, f / 30);
  const lastY = f => frame(f)('fillText').at(-1)[3];
  assert.equal(lastY(58), -46);
  assert.ok(lastY(60) > -46 && lastY(60) < -7);
  assert.equal(lastY(63), -7);
  assert.equal(lastY(66), -7);
  assert.equal(lastY(73), -46);
  assert.deepEqual(frame(33)('translate').at(-1), ['translate', 627, 440]);
  assert.deepEqual(frame(60)('translate').at(-1), ['translate', 279, 144]);
  assert.equal(frame(63)('scale').at(-1)[1], 1.3 * .8);
  assert.equal(frame(72)('scale').at(-1)[1], 1.3);
});

test('ticker alternates four rows, clips the supplied images and replaces the number and unit at each cue', () => {
  const images = {a: {width: 100, height: 100}, b: {width: 400, height: 200}};
  const values = [{at: 0, count: 12, unit: 'A'}, {at: 1.45, count: 3, unit: 'B'}];
  const spec = {type: 'ticker', images: ['a', 'b'], values};
  for (const [w, h] of [[1920, 1080], [1080, 1920]]) {
    const sample = t => render(spec, t, w, h, images);
    const rows = t => new Map(sample(t)('translate').slice(1, -1).map(([, x, y]) => [y, x]));
    const before = rows(1), after = rows(1.01);
    assert.deepEqual([...before].map(([y, x]) => Math.sign(after.get(y) - x)), [-1, 1, -1, 1]);
    const frame = sample(1.45);
    assert.equal(frame('drawImage').length, frame('clip').length);
    assert.deepEqual(new Set(frame('drawImage').map(row => row[1])), new Set(Object.values(images)));
    assert.deepEqual(frame('fillText').map(row => row[1]), ['3', 'B']);
    assert.deepEqual(sample(1.44)('fillText').map(row => row[1]), ['12', 'A']);
    assert.ok(frame('scale').at(-1)[1] < sample(2)('scale').at(-1)[1]);
    assert.deepEqual(sample(1.45)(), frame());
  }
  assert.throws(() => render(spec, 0), /Missing ticker image/);
  for (const change of [{images: []}, {images: [1]}, {values: []}, {values: [values[0], values[0]]},
    {values: [{at: 0, unit: 'A'}]}, {values: [{at: 0, count: 1}]}, {values: [{...values[0], at: 3}]}]) {
    assert.throws(() => validateSelector({...spec, ...change}));
  }
});

test('each action targets one key and updates the counter without accumulating state on seek', () => {
  const actions = [.8, 1.43, 2.1].map((at, key) => ({at, key, count: 8 - 4 * key}));
  const spec = {type: 'selector', labels: ['First', 'Second', 'Third'], unit: 'TOTAL', count: 12, actions};
  for (const {at, key, count} of actions) {
    const frame = render(spec, at);
    const labels = frame('fillText').slice(-3);
    assert.deepEqual(labels.map(row => row[1]), spec.labels);
    assert.deepEqual(labels.map(row => row[3]), spec.labels.map((_, i) => i === key ? -7 : -46));
    assert.equal(frame('translate').at(-1)[1], [-287, -30, 279][key]);
    const settled = render(spec, at + .4)('fillText');
    assert.deepEqual(settled.slice(0, 2).map(row => row[1]), [String(count).padStart(2, '0'), 'TOTAL']);
    assert.deepEqual(render(spec, at)(), frame());
  }
  assert.equal(render({...spec, actions: []}, 2.1)('fillText')[0][1], '12');
});

test('orbit takes images in order, preserves aspect and supports two-line headings', () => {
  const spec = {type: 'orbit', icons: ['x', 'y'], badge: '01', title: 'Top\nBottom', subtitle: 'Next'};
  const images = {x: {width: 100, height: 50}, y: {width: 50, height: 100}};
  const frame = render(spec, 1, 1080, 1920, images);
  assert.deepEqual(frame('drawImage'), [
    ['drawImage', images.x, -112, -56, 224, 112],
    ['drawImage', images.y, -56, -112, 112, 224],
  ]);
  assert.deepEqual(frame('fillText').map(row => row[1]), ['01', 'Top', 'Bottom', 'Next']);
  assert.throws(() => render(spec, 1), /Missing selector image/);
});

test('both compositions seek identically in wide, tall and square frames, including speed-adjusted exits', () => {
  for (const type of ['selector', 'orbit']) {
    for (const [w, h] of [[1280, 720], [720, 1280], [1080, 1080]]) {
      const sample = (seconds, duration = 3, speed = 1) => render({type, duration, speed}, seconds, w, h)();
      assert.deepEqual(sample(-1), []);
      const frame = sample(2.8);
      assert.notDeepEqual(frame, sample(2.7));
      assert.notDeepEqual(frame, sample(2.8, 6));
      assert.deepEqual(frame, sample(2.8, 1.5, 2));
      assert.deepEqual(frame, sample(2.8));
    }
  }
});

test('slash and iris cover every corner at the cut and leave the canvas untouched outside the transition', () => {
  const images = {a: {width: 64, height: 64}};
  for (const [w, h] of [[1920, 1080], [1080, 1920], [1080, 1080]]) {
    for (const [type, cut, end] of [['slash', 9, 18], ['iris', 6, 14]]) {
      const sample = f => render({type, icon: 'a', color: '#00aabb'}, f / 30, w, h, images);
      const frame = sample(cut);
      assert.equal(frame('drawImage')[0][1], images.a);
      assert.deepEqual(frame('translate').at(-1).slice(1).map(Math.round), [w / 2, h / 2]);
      if (type === 'slash') {
        const angle = frame('rotate').at(-1)[1];
        const [, , , width, height] = frame('fillRect')[0];
        assert.ok(width >= w * Math.cos(angle) + h * Math.sin(angle));
        assert.ok(height >= h * Math.cos(angle) + w * Math.sin(angle));
      } else {
        assert.ok(frame('arc')[0][3] >= Math.hypot(w, h) / 2);
        assert.equal(frame('scale').at(-1)[1], 1);
      }
      for (const f of [0, end]) assert.deepEqual(sample(f)('drawImage'), []);
    }
  }
});

test('validation rejects wrong fields, invalid labels, missing keys and out-of-order or out-of-clip cues', () => {
  const action = {at: 1, key: 2};
  for (const spec of [
    {type: 'orbit', title: 'A\nB\nC'}, {type: 'orbit', icons: ['ok', '']}, {type: 'orbit', icons: []},
    {type: 'slash', color: 'red'}, {type: 'iris', icons: ['a']}, {type: 'iris', icon: 2},
    {type: 'selector', count: -1}, {type: 'selector', labels: ['A', 'B']}, {type: 'selector', label: 'A'},
    ...[[null], [{at: 1}], [action, action], [{...action, key: 3}], [{...action, count: .5}],
      [{...action, at: NaN}], [{...action, at: 3}], [{...action, value: 4}]]
      .map(actions => ({type: 'selector', actions})),
  ]) assert.throws(() => validateSelector(spec));
  validateSelector({type: 'selector', duration: .6, speed: 2, actions: [action]});
  assert.throws(() => validateSelector({type: 'selector', duration: .6, speed: 1, actions: [action]}));
});
