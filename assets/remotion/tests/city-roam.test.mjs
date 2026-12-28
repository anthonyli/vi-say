// SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runtimeLocation } from '../runtime.mjs';
import {
  aerialWeight,
  cameraAt,
  eyeOf,
  focusOffset,
  flyBetween,
  verticalFov,
  locate,
  overviewPose,
  registeredPose,
  streetWeight,
  travel,
  subjectFraming,
} from '../../city-story/roam-camera.mjs';
import { sampleIndices, shotTrack } from '../../city-story/cycles.mjs';
import { streetSky } from '../../city-story/street-occlusion.mjs';
import { compareSound } from '../../city-story/verify-sound.mjs';
import { checkStreams, verifyMotion } from '../../city-story/verify-motion.mjs';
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

test('detail zoom keeps a picked point at the cursor or moving pinch midpoint', () => {
  const pose = [80, 11, -42, 0.8, 0.37, 29];
  const [, , , yaw, pitch, distance] = pose;
  const right = [Math.cos(yaw), 0, -Math.sin(yaw)];
  const up = [-Math.sin(yaw) * Math.sin(pitch), Math.cos(pitch), -Math.cos(yaw) * Math.sin(pitch)];
  const original = eyeOf(pose);
  const front = original.map((v, i) => (pose[i] - v) / distance);
  const tan = Math.tan((verticalFov * Math.PI) / 360);
  const start = [0.44, 0.31],
    end = [-0.05, 0.21];
  for (const depth of [11, 29, 35])
    for (const ratio of [0.64, 1, 1.35]) {
      const hit = original.map(
        (v, i) => v + depth * (front[i] + tan * ((right[i] * start[0] * 16) / 9 + up[i] * start[1])),
      );
      const delta = focusOffset(pose, depth, ratio, start, end);
      const target = delta.map((v, i) => v + pose[i]);
      const eye = eyeOf([...target, yaw, pitch, distance * ratio]);
      const project = (axis) => axis.reduce((n, v, i) => n + v * (hit[i] - eye[i]), 0);
      assert.ok(Math.abs((project(right) * 9) / 16 / project(front) / tan - end[0]) < 1e-9);
      assert.ok(Math.abs(project(up) / project(front) / tan - end[1]) < 1e-9);
    }
});

test('street exposure follows the opposing wall and real height without dimming open sides', () => {
  const probe = (distance, height, metres = 1, ground = 0) => {
    const ring = [
      [-64, distance],
      [64, distance],
      [64, distance + 1],
      [-64, distance + 1],
    ];
    return streetSky([[height, ring.map((pt) => pt.map((x) => x / metres))]], metres, () => ground / metres);
  };
  const heights = [0, 3, 12, 16];
  const close = probe(3, 12)(0, 0, 0, 1, heights);
  const wide = probe(16, 12)(0, 0, 0, 1, heights);
  assert.ok(close[0] < 0.38 && close[0] < close[1] && close[1] < wide[1] && wide[1] < 1);
  assert.deepEqual(close.slice(2), [1, 1]);
  assert.deepEqual(probe(3, 12)(0, 0, 0, -1, heights), [1, 1, 1, 1]);
  assert.deepEqual(probe(0, 12)(0, 0, 0, -1, heights), [1, 1, 1, 1]);
  assert.deepEqual(probe(35, 90)(0, 0, 0, 1, heights), [1, 1, 1, 1]);
  const scaled = probe(3, 9, 10, 3)(
    0,
    0,
    0,
    1,
    heights.map((h) => h / 10),
  );
  assert.ok(scaled.every((v, j) => Math.abs(v - close[j]) < 1e-6));
});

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

test('the city entry frames the urban cluster and preserves a custom aerial camera', () => {
  const route = {
    roam: { origin: [-220, -950], width: 3500, height: 1200, metresPerUnit: 5 },
    routeStops: [
      { mapPoint: [50, -570], range: 100, y: 9 },
      { mapPoint: [150, -540], range: 120, y: 12 },
      { mapPoint: [2500, -230], range: 100, y: 11 },
    ],
  };
  const shot = { role: 'overview', model: 'street.glb', first: 17, last: 42 };
  const from = cameraAt(route, shot, shot.first);
  const to = cameraAt(route, shot, shot.last - 1);
  assert.equal(from.mode, 0);
  assert.deepEqual(from.pose, overviewPose({ ...route, routeStops: route.routeStops.slice(0, 2) }));
  assert.deepEqual(from.pose.slice(0, 3), [100, 9, -555]);
  assert.ok(to.pose[5] > 0 && to.pose[5] < from.pose[5]);
  assert.deepEqual(to.pose, overviewPose(route, 1));

  const poses = [[5, 3, 8, 0, 0.5, 400], [10, 4, 9, 0.25, 0.75, 200]];
  const pose = [6, 3, 9, 0.125, 0.5, 300];
  const custom = { ...shot, model: 'core.glb', poses, moves: [{ frame: 29, pose }] };
  assert.deepEqual(cameraAt(route, custom, 29), { pose, mode: 0, progress: 0.5 });
  assert.deepEqual(cameraAt(route, custom, 41).pose, poses[1]);
  assert.deepEqual(cameraAt(route, custom, 17).pose, poses[0]);
});

test('only an adjacent, registered descent blends the aerial model into the street', () => {
  const joint = [100, 9, -555, 0.35, 0.74, 270];
  const city = { role: 'overview', last: 100, poses: [[20, 8, -530, 0.15, 0.5, 500], joint] };
  const street = { first: 100, last: 220, poses: [joint.slice(), [80, 8, -550, 0.5, 0.6, 98]] };
  const weight = (frame) => aerialWeight(24, city, street, frame);
  assert.equal(weight(99), 0);
  assert.ok(weight(100) > 0.95 && weight(100) < 1);
  for (let frame = 101; frame <= 122; frame++) assert.ok(weight(frame) < weight(frame - 1));
  assert.equal(weight(122), 0);
  assert.equal(aerialWeight(24, city, { ...street, last: 115 }, 104), 0);
  for (const prev of [null, { ...city, role: 'match' }, { ...city, last: 99 }, { ...city, poses: [] }])
    assert.equal(aerialWeight(24, prev, street, 100), 0);
  for (const next of [{ ...street, model: 'tower.glb' }, { ...street, poses: [] }])
    assert.equal(aerialWeight(24, city, next, 100), 0);
  for (const i of joint.keys()) {
    const mismatch = joint.slice();
    mismatch[i] += 0.01;
    assert.equal(aerialWeight(24, city, { ...street, poses: [mismatch, street.poses[1]] }, 100), 0);
  }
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

test('local camera moves ease between their own keyframes without retiming the road marker', () => {
  const poses = [
    [0, 1, 2, 0, 0.5, 12],
    [8, 7, 3, 1, 0.25, 8],
  ];
  const moves = [
    { frame: 112, pose: [2, 5, 0, -1, 0.25, 4] },
    { frame: 144, pose: [6, 3, 4, 0, 0.75, 6] },
  ];
  const shot = { first: 100, last: 161, station: 1, poses, moves };
  const model = { ...shot, model: 'detail.glb' };
  // Seek out of order. The quarter point of the 32-frame segment is eased independently.
  for (const [frame, expected] of [
    [160, poses[1]],
    [112, moves[0].pose],
    [144, moves[1].pose],
    [100, poses[0]],
    [120, [2.625, 4.6875, 0.625, -0.84375, 0.328125, 4.3125]],
    [152, [7, 5, 3.5, 0.5, 0.5, 7]],
  ]) {
    const detail = cameraAt(doc, model, frame);
    assert.deepEqual(detail.pose, expected);
    assert.equal(detail.progress, (frame - 100) / 60);
    const road = cameraAt(doc, scene(1), frame);
    assert.deepEqual(cameraAt(doc, shot, frame), { ...road, pose: expected });
    assert.deepEqual(cameraAt(doc, shot, frame, 0), cameraAt(doc, scene(1), frame, 0));
  }
});

test('inter-town travel climbs above the bend and lands at street range on both ends', () => {
  const a = { ...doc.routeStops[0], path: [[0, 0, 2]], range: 60 };
  const leg = (length) => ({
    ...doc.routeStops[1],
    range: 60,
    pitch: a.pitch,
    frames: 101,
    path: [
      [0, 0, 2],
      [0, length, 4],
      [length, length, 6],
    ],
  });
  const tour = { ...doc, roam: { width: 1600, height: 1200 }, routeStops: [a, leg(1000)] };
  const local = { ...tour, routeStops: [a, leg(20)] };
  const shot = scene(1);
  const at = (f, city = tour) => cameraAt(city, shot, shot.first + f);
  const peak = at(50);
  assert.deepEqual(peak.point, [0, 1000, 4]);
  assert.equal(peak.progress, 0.5);
  assert.ok(peak.pose[0] > 0 && peak.pose[2] < 1000); // Only the aim cuts the corner.
  assert.ok(peak.pose[4] > at(50, local).pose[4] + 0.4);
  assert.ok(eyeOf(peak.pose)[1] > 3 * eyeOf(at(50, local).pose)[1]);
  assert.ok(peak.pose[5] < tour.roam.height * 0.4);
  for (const f of [0, 100, 110]) {
    assert.ok(Math.abs(at(f).pose[5] - a.range) < 1e-9);
    assert.equal(at(f).pose[4], a.pitch);
  }
  for (let f = 1; f <= 50; f++) {
    assert.ok(at(f).pose[5] > at(f - 1).pose[5]);
    assert.ok(at(100 - f).pose[5] > at(101 - f).pose[5]);
  }
});

test('Blender and interactive poses share every frame and every turn in the camera path', () => {
  const shot = {
    first: 272,
    last: 309,
    model: 'hall.glb',
    poses: [
      [2, 3, -4, 0.08, 0.1, 24],
      [3, 5, -4, 0.3, 0.2, 20],
    ],
    moves: [{ frame: 286, pose: [2, 5, -4, 0.19, 0.25, 21] }],
  };
  const track = shotTrack(doc, shot);
  assert.equal(track.length, 37);
  for (const [i, key] of track.entries()) {
    const { pose } = cameraAt(doc, shot, i + shot.first);
    assert.deepEqual(key, [eyeOf(pose), pose.slice(0, 3)]);
  }
  assert.deepEqual(track[14][1], [2, 5, -4]);
  assert.deepEqual(sampleIndices(shot), [0, 14, 18, 36]);
  assert.deepEqual(sampleIndices({ first: 12, last: 13 }), [0]);
  const poles = {
    ...shot,
    poses: [
      [1, 0, 0, 0, -2, 12],
      [0, 0, 0, 0, 2, 8],
    ],
    moves: [],
  };
  const clipped = shotTrack(doc, poles);
  assert.deepEqual(clipped[0][0], eyeOf([1, 0, 0, 0, -1.48, 12]));
  assert.deepEqual(clipped.at(-1)[0], eyeOf([0, 0, 0, 0, 1.53, 8]));
  for (const opts of [{ poses: [] }, { role: 'match' }, { region: true }, { model: null }])
    assert.throws(() => shotTrack(doc, { ...shot, ...opts }), /Cycles/);
});

test('a joined facade keeps translating and rotating through the lighting transition', () => {
  const local = [3, 7, -28, 0.13, 0.41, 54];
  const street = [211, 4, -35, Math.PI / 2 + 0.13, 0.41, 5.4];
  const close = (a, b) => a.forEach((x, i) => assert.ok(Math.abs(x - b[i]) < 1e-10));
  close(registeredPose(street, local, local), street);
  const moved = [4, 8, -26, 0.26, -0.03, 30];
  const projected = registeredPose(street, local, moved);
  close(projected, [211.2, 4.1, -35.1, Math.PI / 2 + 0.26, -0.03, 3]);
  const [x, y, z] = eyeOf(moved);
  close(eyeOf(projected), [211 + 0.1 * (z + 28), 4 + 0.1 * (y - 7), -35 - 0.1 * (x - 3)]);
  const shot = { first: 63, last: 120 };
  const weights = Array.from({ length: 12 }, (_, i) => streetWeight(24, shot, 63 + i));
  assert.ok(weights[0] > 0.94 && weights[0] < 1);
  assert.equal(weights.at(-1), 0);
  assert.ok(weights.slice(1).every((value, i) => value >= 0 && value <= weights[i]));
  assert.equal(streetWeight(24, { first: 2, last: 5 }, 2), 0);
});

test('the reflection pass mirrors the lens and restores the scene even on an interrupted draw', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const { outputFiles } = await require('esbuild').build({
    stdin: {
      contents: "export { PerspectiveCamera, Vector3 } from 'three'; export * from './water-pass.mjs';",
      resolveDir: fileURLToPath(new URL('../../city-story/', import.meta.url)),
    },
    nodePaths: require.resolve.paths('three'),
    bundle: true,
    write: false,
    format: 'esm',
    minify: true,
  });
  const src = Buffer.from(outputFiles[0].contents).toString('base64');
  const { PerspectiveCamera, Vector3, reflectedCamera, waterPass } = await import(
    'data:text/javascript;base64,' + src
  );
  const lens = new PerspectiveCamera(37, 16 / 9, 0.025, 125);
  lens.position.set(-4, 7, 2);
  lens.lookAt(3, 1, 4);
  const mirror = reflectedCamera(lens, 1.5);
  assert.deepEqual(mirror.position.toArray(), [-4, -4, 2]);
  assert.equal(mirror.fov, 37);
  const aim = lens.getWorldDirection(new Vector3());
  aim.y *= -1;
  assert.ok(aim.distanceTo(mirror.getWorldDirection(new Vector3())) < 1e-7);
  const surface = { visible: true },
    hidden = { visible: false };
  const water = waterPass(true);
  water.install(surface, {});
  water.install(hidden, {});
  const previous = {},
    planes = [{}];
  let target = previous,
    calls = 0;
  const device = {
    getRenderTarget: () => target,
    setRenderTarget: (value) => {
      target = value;
    },
    clippingPlanes: planes,
    render(scene, camera) {
      calls++;
      assert.equal(surface.visible, false);
      assert.equal(hidden.visible, false);
      assert.equal(this.clippingPlanes[0].constant, -1.5);
      assert.notEqual(target, previous);
      assert.equal(camera.position.y, -4);
      if (calls === 1) throw Error('interrupted');
    },
  };
  assert.throws(() => water.render(device, {}, lens, 1.5), /interrupted/);
  assert.equal(device.clippingPlanes, planes);
  assert.equal(target, previous);
  assert.equal(surface.visible, true);
  assert.equal(hidden.visible, false);
  water.render(device, {}, lens, 1.5);
  water.render(device, {}, lens, 8);
  water.render(device, {}, lens, undefined);
  assert.equal(calls, 2);
  water.dispose();
});

test('illustrative kerbs respect metric scale, intersections, water, trees and walls', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const { outputFiles } = await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('../../city-story/street-curb.mjs', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    bundle: true,
    write: false,
    format: 'esm',
    minify: true,
  });
  const src = Buffer.from(outputFiles[0].contents).toString('base64');
  const { kerbLayout, pavingMargins } = await import('data:text/javascript;base64,' + src);
  const square = [
    [0, 0],
    [0, 5],
    [10, 5],
    [10, 0],
  ];
  const margin = (water = [], clearance_m = 0, ring = square) =>
    pavingMargins({ buildings: [[8, ring]], metresPerUnit: 1 }, { water }, [{ x: 2, z: 1, clearance_m }]);
  assert.equal(margin().length, 4);
  assert.deepEqual(margin([], 0, [...square, square[0]]), margin());
  assert.equal(margin([square]).length, 0);
  assert.equal(margin([], 3).length, 0);
  assert.ok(
    margin().every(([a, b, c, d]) => [c, d].every(([x, z]) => (x < 0 || x > 10) && (z < 0 || z > 5))),
  );
  const road = {
    cls: 'minor',
    path: [
      [0, 0],
      [140, 0],
    ],
  };
  const draw = (params = {}, roads = [road], water = []) =>
    kerbLayout(
      { metresPerUnit: 1, trees: [], buildings: [], ...params },
      { roads, water },
      [{ x: 70, z: 0 }],
      () => 8,
    );
  const original = draw();
  assert.ok(original.tiles.length && original.cars.length);
  const reserved = kerbLayout(
    { metresPerUnit: 1, trees: [], buildings: [] },
    { roads: [road] },
    [{ x: 70, z: 0, clearance_m: 90 }],
    () => 8,
  );
  assert.equal(reserved.cars.length, 0);
  assert.deepEqual(reserved.tiles, original.tiles);
  assert.deepEqual(original, draw());
  for (const item of original.cars) assert.equal(Math.abs(item.place[1]), 5.43);
  const blocked = [
    [-20, -11],
    [160, -11],
    [160, 11],
    [-20, 11],
  ];
  assert.equal(draw({ buildings: [[6, blocked]] }).cars.length, 0);
  assert.equal(draw({}, [road], [blocked]).cars.length, 0);
  assert.equal(draw({ trees: original.cars.map((c) => c.place) }).cars.length, 0);
  const [x] = original.cars[0].place;
  assert.ok(
    draw({}, [
      road,
      {
        ...road,
        path: [
          [x, -20],
          [x, 20],
        ],
      },
    ]).cars.every((c) => Math.abs(c.place[0] - x) > 6.7 || Math.abs(c.place[1]) > 6.7),
  );
  for (const props of [{ brunnel: 'bridge' }, { cls: 'path' }, { cls: 'motorway' }])
    assert.deepEqual(draw({}, [{ ...road, ...props }]), { tiles: [], cars: [] });
});

test('street batches preserve courtyard openings, metric heights, terrain contact and material names', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  // Resolve Three from the same shared installation as build-route, entirely in memory.
  const require = createRequire(path.join(dir, 'package.json'));
  const { outputFiles } = await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('../../city-story/street-mesh.mjs', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    bundle: true,
    write: false,
    format: 'esm',
    minify: true,
  });
  const source = Buffer.from(outputFiles[0].contents).toString('base64');
  const { buildStreets, ridgeOf, addSites } = await import('data:text/javascript;base64,' + source);
  const outline = [
    [0, 0],
    [0, 4],
    [6, 4],
    [6, 0],
  ];
  const hole = [
    [2, 1],
    [4, 1],
    [4, 2],
    [2, 2],
  ];
  assert.equal(ridgeOf(outline).length, 6);
  assert.equal(
    ridgeOf([
      [0, 0],
      [0, 4],
      [3, 4],
      [6, 0],
    ]),
    null,
  );
  const terrain = {
    metresPerUnit: 10,
    streetscape: true,
    buildings: [
      [12, [...outline, outline[0]], [hole]],
      [0, outline],
      [
        3,
        [
          [0, 0],
          [1, 1],
          [0, 0],
        ],
      ],
    ],
    trees: [[7, 3]],
    streetLights: [[8, 4]],
  };
  const alt = (_x, z) => 8 - z / 4;
  const materials = {};
  const build = () => {
    const meshes = {};
    const parent = {
      add(mesh) {
        materials[mesh.material.name] = mesh.material;
        meshes[mesh.material.name] = mesh.geometry;
      },
    };
    buildStreets(parent, terrain, alt, [{ x: 7, z: 3 }]);
    return meshes;
  };
  const meshes = build(),
    replay = build();
  for (const name of [
    'Building walls',
    'Roof tiles',
    'Street trim',
    'Tree canopy',
    'Leaf clusters',
    'Street lamps',
  ]) {
    const { attributes, index } = meshes[name];
    assert.ok(index.count > 0 && index.array.every((i) => i < attributes.position.count));
    assert.ok(attributes.position.array.every(Number.isFinite));
    if (attributes.uv) assert.ok(attributes.uv.array.every(Number.isFinite));
    assert.deepEqual(attributes.position.array, replay[name].attributes.position.array);
    assert.deepEqual(attributes.color.array, replay[name].attributes.color.array);
  }
  const facade = materials['Building walls'];
  const access = meshes['Building walls'].attributes.uv1;
  assert.equal(facade.aoMap.channel, 1);
  assert.equal(access.count, meshes['Building walls'].attributes.position.count);
  assert.deepEqual(access.array, replay['Building walls'].attributes.uv1.array);
  assert.ok(access.array.every((v) => v >= 0 && v <= 1));
  assert.ok(access.array.some((v, i) => i % 2 === 0 && v < 0.6));
  assert.ok(access.array.some((v, i) => i % 2 === 0 && v > 0.99));
  assert.equal(facade.roughnessMap, facade.metalnessMap);
  assert.equal(facade.normalMap.image.width, facade.map.image.width);
  assert.equal(facade.emissiveMap.image.width, facade.map.image.width);
  const lit = facade.emissiveMap.image.data;
  assert.ok(lit.some((n, i) => i % 4 === 0 && n > 160));
  assert.ok(lit.some((n, i) => i % 4 === 0 && n === 0));
  const leaf = materials['Leaf clusters'];
  assert.ok(leaf.alphaTest > 0);
  assert.ok(leaf.map.image.data.some((n, i) => i % 4 === 3 && n === 0));
  assert.ok(leaf.map.image.data.some((n, i) => i % 4 === 3 && n === 255));
  const roof = meshes['Roof tiles'];
  roof.computeBoundingBox();
  assert.ok(Math.abs(roof.boundingBox.max.y - 9.2) < 1e-5);
  const p = roof.attributes.position;
  let area = 0;
  for (let i = 0; i < roof.index.count; i += 3) {
    const [a, b, c] = roof.index.array.subarray(i, i + 3);
    area +=
      Math.abs(
        (p.getX(b) - p.getX(a)) * (p.getZ(c) - p.getZ(a)) - (p.getZ(b) - p.getZ(a)) * (p.getX(c) - p.getX(a)),
      ) / 2;
  }
  assert.equal(area, 6 * 4 - 2 * 1);
  const walls = meshes['Building walls'].attributes.position;
  const grounded = new Set();
  for (let i = 0; i < walls.count; i++) {
    const x = walls.getX(i),
      z = walls.getZ(i);
    if (walls.getY(i) <= alt(x, z)) grounded.add([x, z].join(','));
  }
  for (const corner of [...outline, ...hole]) assert.ok(grounded.has(corner.join(',')));
  const street = new Map();
  buildStreets(
    { add: (mesh) => street.set(mesh.name, mesh) },
    {
      metresPerUnit: 2,
      trees: [],
      buildings: Array.from({ length: 8 }, (_, i) => [6, outline.map(([x, z]) => [x + i * 8, z])]),
    },
    () => 0,
    [{ x: 0, z: 0 }],
  );
  const gables = street.get('Brick gables');
  assert.ok(gables.geometry.index.count >= 6);
  assert.equal(gables.geometry.index.count % 6, 0);
  assert.equal(gables.material.map.image.width, gables.material.normalMap.image.width);
  assert.equal(gables.material.emissiveMap, null);
  assert.ok(gables.geometry.attributes.uv.array.every(Number.isFinite));
  assert.ok(gables.geometry.attributes.uv.array.some((n) => n < 0));

  // Load a minimal embedded glTF scene to check landmark placement without a WebGL context.
  const bytes = Buffer.from(JSON.stringify({ asset: { version: '2.0' }, scenes: [{}] })).toString('base64');
  const sites = [];
  await addSites(
    { add: (site) => sites.push(site) },
    [{ label: 'gate', xz: [7, -4], scale: 0.1, yaw: -0.5, bytes }],
    alt,
  );
  const [gate] = sites;
  assert.equal(gate.name, 'gate');
  assert.deepEqual(gate.position.toArray(), [7, 9, -4]);
  assert.deepEqual(gate.scale.toArray(), [0.1, 0.1, 0.1]);
  assert.equal(gate.rotation.y, -0.5);
});

test('the offline GLB decoder respects base64 chunk boundaries and padding', async (t) => {
  const dir = await runtimeLocation();
  if (!existsSync(path.join(dir, '.ready.json'))) return t.skip('No local Remotion installation');
  const require = createRequire(path.join(dir, 'package.json'));
  const { outputFiles } = await require('esbuild').build({
    entryPoints: [fileURLToPath(new URL('../../city-story/packed-glb.mjs', import.meta.url))],
    nodePaths: require.resolve.paths('three'),
    bundle: true,
    write: false,
    format: 'esm',
    minify: true,
  });
  const src = Buffer.from(outputFiles[0].contents).toString('base64');
  const { unpackGLB, retainModel } = await import('data:text/javascript;base64,' + src);
  const released = [];
  const disposable = (id) => ({ dispose: () => released.push(id) });
  const bitmap = { close: () => released.push('bitmap') };
  const material = {
    ...disposable('material'),
    envMap: { ...disposable('shared'), isTexture: true },
    map: { ...disposable('texture'), isTexture: true, image: bitmap },
    normalMap: { ...disposable('normal'), isTexture: true, image: bitmap },
  };
  const geometry = disposable('geometry');
  const value = {
    object: {
      traverse(fn) {
        for (let i = 0; i < 2; i++) fn({ isMesh: true, geometry, material });
      },
    },
    sun: { shadow: disposable('shadow') },
    reflections: disposable('reflection'),
    mixer: {
      stopAllAction() {},
      uncacheRoot(root) {
        assert.equal(root, value.object);
      },
    },
  };
  const cache = new Map(
    ['street.glb', 'tower', 'bridge', 'food', 'hall'].map((k) => [k, Promise.resolve(value)]),
  );
  await retainModel(cache, 'tower');
  assert.deepEqual([...cache.keys()], ['street.glb', 'food', 'hall', 'tower']);
  assert.deepEqual(released.sort(), [
    'bitmap',
    'geometry',
    'material',
    'normal',
    'reflection',
    'shadow',
    'texture',
  ]);
  const fast = Object.getOwnPropertyDescriptor(Uint8Array, 'fromBase64');
  try {
    if (fast) Object.defineProperty(Uint8Array, 'fromBase64', { ...fast, value: undefined });
    for (const n of [49151, 49152, 49153, 100001, 100002, 100003]) {
      const data = Buffer.from(Array.from({ length: n }, (_, i) => (i * 117) % 256));
      assert.deepEqual(Buffer.from(unpackGLB(data.toString('base64'))), data);
    }
  } finally {
    if (fast) Object.defineProperty(Uint8Array, 'fromBase64', fast);
  }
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

test('mux QA compares the last caption to the end of the matching speech window', () => {
  const props = { duration: 2, fps: 24, roam: {}, captions: [{ start: 0, end: 2 }] };
  const voice = new Int16Array(24000).fill(2000, 0, 18000);
  assert.equal(compareSound(voice, voice, props).windows, 6);
  assert.throws(() => compareSound(voice, voice.slice().fill(0, 15000), props), /不同步或缺音/);
  const early = voice.slice().fill(0, 15000);
  assert.throws(() => compareSound(early, early, props), /缺少有效信号/);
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

test('motion QA checks every output frame against its retimed source, resetting at each cut', async () => {
  const shots = [
    { roam: true, file: 'slow.mp4', first: 1, last: 6, sourceFrames: 3 },
    { roam: true, file: 'native.mp4', first: 6, last: 8 },
    { roam: true, file: 'fast.mp4', first: 8, last: 11, sourceFrames: 5 },
  ].map((s) => ({ ...s, start: s.first / 24, end: s.last / 24 }));
  const props = { fps: 24, duration: 11 / 24, roam: {}, shots };
  const streams = [
    { codec_type: 'video', width: 1920, height: 1080, r_frame_rate: '24/1', duration: props.duration, start_time: 0 },
    { codec_type: 'audio', start_time: 0 },
  ];
  const levels = {
    'slow.mp4': [20, 40, 60],
    'native.mp4': [80, 100],
    'fast.mp4': [120, 140, 160, 180, 200],
    'film.mp4': [0, 20, 20, 40, 40, 60, 80, 100, 120, 140, 180],
  };
  const renderer = {
    RenderInternals: {
      callFf({ bin, args }) {
        if (bin === 'ffprobe') return { stdout: JSON.stringify({ streams }) };
        const name = path.basename(args[args.indexOf('-i') + 1]);
        return { stdout: levels[name].map((v) => Buffer.alloc(112 * 64, v)) };
      },
    },
  };
  const verify = () => verifyMotion('film.mp4', props, renderer, '/preview');
  const report = await verify();
  assert.equal(report.compared, 10);
  assert.equal(report.worst, 0);
  levels['film.mp4'][4] = 60;
  await assert.rejects(verify, /不符，帧 4/);
  levels['film.mp4'][4] = 40;
  levels['fast.mp4'].pop();
  await assert.rejects(verify, /帧数不匹配 fast\.mp4/);
  shots[0].sourceFrames = 0;
  await assert.rejects(verify, /帧数无效 slow\.mp4/);
});

test('aerial presets lift above long crossings and land on the authored pose', () => {
  const a = [1,2,3,3.05,.47,13], b = [141,4,80,-3,.58,14];
  const halfway = flyBetween(a,b,.5);
  assert.ok(halfway[5] > 100);
  assert.ok(Math.abs(halfway[3]) > 3);
  assert.deepEqual(flyBetween(a,b,0),a);
  assert.deepEqual(flyBetween(a,b,1),b);
  for (let i=0; i<21; i++) {
    assert.ok(flyBetween(a,b,i/20).every(Number.isFinite));
    assert.ok(flyBetween(a,a,i/20).every(Number.isFinite));
  }
});

test('hipped street wings follow exterior edges and leave inner courtyards open', async () => {
  const {roofWings,hipTiles} = await import('../../city-story/street-roofs.mjs');
  const rings = [[[0,0],[56,0],[56,32],[28,32],[28,42],[0,42]],[[6,6],[6,26],[48,26],[48,6]]];
  const wings = roofWings(rings,1);
  assert.ok(wings.length > 3);
  assert.deepEqual(roofWings(rings,1),wings);
  for (const {corners, peaks, rise} of wings) {
    assert.ok(rise>0);
    for (const [x,z] of [...corners,...peaks]) {
      assert.ok(x>0 && x<56 && z>0 && z<42);
      assert.ok(x<=28 || z<=32);
      assert.ok(x<=6 || x>=48 || z<=6 || z>=26);
    }
  }
  const points=[];
  const tiles={indices:[],vertex:(...p)=>points.push(p)-1};
  hipTiles(tiles,wings,123,10,1);
  assert.equal(tiles.indices.length,wings.length*18);
  for(let i=0;i<tiles.indices.length;i+=3){
    const [[x,,z],[a,,b],[u,,v]]=tiles.indices.slice(i,i+3).map(n=>points[n]);
    assert.ok((a-x)*(v-z)-(b-z)*(u-x)<0);
  }
  assert.ok(points.flat().every(Number.isFinite));
});
