// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { cameraAt, eyeOf, locate, travel, subjectFraming } from '../../city-story/roam-camera.mjs';
import { compareSound } from '../../city-story/verify-sound.mjs';
import { checkStreams } from '../../city-story/verify-motion.mjs';
import { isFlash, pictureJobs } from '../../city-story/render-city.mjs';

const doc = {
  fps: 24,
  roam: { width: 500, height: 750, origin: [-220, -950] },
  routeStops: [
    { first: 12, last: 67, frames: 48, path: [[50, -570, 9]], range: 160, azimuth: 0.2, pitch: 0.6 },
    {
      first: 67,
      last: 211,
      frames: 96,
      path: [
        [50, -570, 9],
        [50, -550, 7],
        [155, -550, 6],
      ],
      range: 100,
      azimuth: -0.1,
      pitch: 0.75,
    },
  ],
};
const scene = (i) => ({ first: doc.routeStops[i].first, last: doc.routeStops[i].last, station: i });

test('a kilometre of flat water does not shrink an architectural detail', () => {
  const water = { min: [-500, 0, -100], max: [500, 0, 600] };
  const building = { min: [10, 0, -12], max: [62, 38, 10] };
  const fit = subjectFraming({ min: water.min, max: [500, 38, 600] }, [water, building]);
  assert.deepEqual(fit.center, [36, 19, -1]);
  assert.ok(fit.span >= 38 && fit.span < 72);
  assert.ok(subjectFraming(water, [water]).span >= 680);
});

test('distance along a bent road, including elevation, survives uneven samples', () => {
  const path = [
    [0, 0, 1],
    [0, 1, 2],
    [0, 1, 2],
    [9, 1, 20],
  ];
  assert.deepEqual(locate(path, 0.5).point, [4, 1, 10]);
  assert.deepEqual(locate(path, 0).point, path[0]);
  assert.deepEqual(locate(path, 1).point, path.at(-1));
  assert.equal(travel(0.5), 0.5);
  for (let n = 0; n < 100; n++) {
    assert.ok(travel(n / 100) < travel((n + 1) / 100));
    assert.ok(Math.abs(travel(n / 100) + travel(1 - n / 100) - 1) < 1e-12);
  }
});

test('Y is elevation in glTF, not the map northing, even at a negative model origin', () => {
  const [a, b] = doc.routeStops;
  const start = cameraAt(doc, scene(0), a.first);
  assert.equal(start.mode, 0);
  assert.equal(start.pose[0], 30);
  assert.equal(start.pose[2], -575);
  const arrival = cameraAt(doc, scene(0), a.first + a.frames - 1);
  assert.deepEqual(
    arrival.pose.slice(0, 3).map((x) => Math.round(x * 10)),
    [500, 146, -5700],
  );
  const enter = cameraAt(doc, scene(1), b.first);
  assert.ok(enter.pose.every((x, i) => Math.abs(x - arrival.pose[i]) < 1e-9));
  const last = cameraAt(doc, scene(1), b.first + b.frames - 1);
  assert.equal(last.progress, 1);
  assert.equal(last.mode, 1);
  assert.deepEqual(last.point, [155, -550, 6]);
  assert.ok(Math.abs(last.pose[2] + 550) < 1e-9);
  assert.ok(eyeOf(last.pose)[1] > 6);
  const detail = cameraAt(doc, scene(1), b.last - 1, 2);
  assert.equal(detail.mode, 2);
  assert.ok(detail.pose[5] < last.pose[5]);
  for (let f = a.first + a.frames; f < a.last; f++)
    assert.ok(Math.abs(cameraAt(doc, scene(0), f).pose[3] - a.azimuth) < 0.01);
});

test('detail, station, and whole-city views can be revisited in any frame order', () => {
  const shot = {
    model: 'a.glb',
    first: 100,
    last: 145,
    poses: [
      [0, 0, 0, 0.1, 0.4, 5],
      [1, 2, 3, 0.3, 0.6, 7],
    ],
  };
  const middle = cameraAt(doc, shot, 122);
  assert.equal(middle.mode, 2);
  assert.deepEqual(middle.pose, [0.5, 1, 1.5, 0.2, 0.5, 6]);
  const closeup = [2, 3, -1, -0.24, 0.6, 4];
  const tracked = { ...shot, moves: [{ frame: 115, pose: closeup }] };
  assert.ok(cameraAt(doc, tracked, 115).pose.every((x, i) => Math.abs(x - closeup[i]) < 1e-9));
  assert.deepEqual(cameraAt(doc, tracked, 100).pose, shot.poses[0]);
  const a = cameraAt(doc, scene(1), 111);
  assert.notDeepEqual(cameraAt(doc, scene(1), 111, 0).pose, a.pose);
  assert.deepEqual(cameraAt(doc, scene(1), 111), a);
});

test('long jobs have bounded, contiguous, silent frame ranges including the last partial frame', () => {
  for (const duration of [1 / 24, 30, 30.01, 76, 301, 394.005]) {
    const jobs = pictureJobs({ duration, fps: 24 }, '/tmp');
    let next = 0;
    for (const {
      frameRange: [a, b],
      muted,
    } of jobs) {
      assert.ok(muted && a === next && b >= a && b - a < 720);
      next = b + 1;
    }
    assert.equal(next, Math.ceil(duration * 24));
  }
});

test('mux QA catches a missing onset, a silent patch, drift, an absent tail, and wrong gain', () => {
  const input = Int16Array.from(
    { length: 24000 },
    (_, i) => 4000 * Math.sin(i * 0.1) + 2800 * Math.sin(i * 0.337),
  );
  const props = {
    duration: 2,
    fps: 24,
    roam: {},
    captions: [
      { start: 0, end: 0.9 },
      { start: 1, end: 2 },
    ],
  };
  const check = (buffer) => compareSound(input, buffer, props);
  assert.equal(check(input).windows, 8);
  for (const altered of [
    input.slice().fill(0, 0, 2600),
    input.slice().fill(0, 9500, 13500),
    input.slice().copyWithin(12, 0),
    input.slice(0, 20000),
    input.map((x) => x * 0.4),
  ])
    assert.throws(() => check(altered));
  assert.throws(() => compareSound(new Int16Array(24000), new Int16Array(24000), props));
});

test('moving terrain is different from a single pulse or a one-frame jump back', () => {
  const field = (k) =>
    Buffer.from(Array.from({ length: 112 * 64 }, (_, i) => [36, 165, 99, 55, 85][(i + k) % 5]));
  assert.equal(isFlash(field(0), field(1), field(2), true), false);
  assert.equal(isFlash(field(0), field(1), field(0), true), true);
  assert.equal(
    isFlash(
      field(0),
      field(0).map((n) => n + 48),
      field(0),
      true,
    ),
    true,
  );
});

test('container start times are verified independently of decoded waveform', () => {
  const film = { fps: 24, duration: 16 };
  const picture = {
    codec_type: 'video',
    width: 1920,
    height: 1080,
    r_frame_rate: '24/1',
    duration: '16',
    start_time: '0',
  };
  const mix = { codec_type: 'audio', start_time: '0' };
  assert.equal(checkStreams([mix, picture], film).lag, 0);
  assert.throws(() => checkStreams([picture, { ...mix, start_time: '.40' }], film), /起点/);
  assert.throws(() => checkStreams([picture], film), /终混/);
  assert.throws(() => checkStreams([mix, { ...picture, width: 640 }], film), /分辨率/);
});
