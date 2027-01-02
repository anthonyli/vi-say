// SPDX-License-Identifier: Apache-2.0
// Positions are east, up, south in the registered terrain's GLB coordinate system.
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (t) => Math.max(0, Math.min(t, 1));
const smooth = (t) => clamp(t) ** 2 * (3 - 2 * clamp(t));
const lengths = new WeakMap();
export const verticalFov = 37;

// Reserve useful depth precision for the fine layers of a tabletop prop.
// The survey and building cameras retain their independent metre-based limits.
export function nearPlane(distance, shot, metresPerUnit) {
  if (shot.model && !shot.outdoor && !shot.cycles && !shot.region)
    return Math.max(0.0001, distance / 110);
  const base = Math.max(0.0001, distance / 2000);
  if (shot.model && !shot.outdoor && !shot.cycles) return base;
  return Math.max(base, Math.min(distance / 50, 0.15 / (shot.model ? 1 : metresPerUnit || 5)));
}

// Blender imports the GLB's time zero at scene frame 0. Our first camera
// key and first Cycles still use scene frame 1. Scrub both tracks together
// when a viewer moves between a rendered shot and the interactive model.
export function seekAnimation(T, mixer, actions, shot, frame, fps) {
  const baked = !!shot.cycles;
  for (const action of actions) {
    // A cached GLB can be shared between baked and looping WebGL scenes.
    // Reset also unpauses a clamped action when seeking backwards.
    action.reset().setLoop(baked ? T.LoopOnce : T.LoopRepeat, baked ? 1 : Infinity);
    action.clampWhenFinished = baked;
  }
  const rate = shot.sourceFrames ? shot.sourceFrames/(shot.last-shot.first) : 1;
  mixer.setTime(((frame - shot.first)*rate + (baked ? 1 : 0)) / fps);
}

// Move the eye and orbit target together so the selected point on the
// building tracks the pinch midpoint. Coordinates here are in NDC.
export function focusOffset(pose, depth, ratio, start, end) {
  const [, , , yaw, pitch, distance] = pose;
  const half = depth * Math.tan((verticalFov * Math.PI) / 360);
  const right = half * (16 / 9) * (start[0] - ratio * end[0]);
  const up = half * (start[1] - ratio * end[1]);
  const back = (distance - depth) * (1 - ratio);
  const radial = back * Math.cos(pitch) - up * Math.sin(pitch);
  return [
    Math.cos(yaw) * right + Math.sin(yaw) * radial,
    Math.sin(pitch) * back + Math.cos(pitch) * up,
    -Math.sin(yaw) * right + Math.cos(yaw) * radial,
  ];
}

// The matched cut already determines a similarity transform. Carry the
// incoming camera forward in both spaces so the outgoing street remains
// in motion while indirect lighting and background detail take over.
export function registeredPose(street, local, current) {
  const yaw = street[3] - local[3];
  const scale = street[5] / local[5];
  const dx = (current[0] - local[0]) * scale,
    dz = (current[2] - local[2]) * scale;
  return [
    street[0] + dx * Math.cos(yaw) + dz * Math.sin(yaw),
    street[1] + (current[1] - local[1]) * scale,
    street[2] - dx * Math.sin(yaw) + dz * Math.cos(yaw),
    street[3] + (current[3] - local[3]),
    current[4],
    current[5] * scale,
  ];
}

export function streetWeight(fps, shot, frame) {
  const frames = Math.min(Math.ceil(0.36 * fps), Math.floor((shot.last - shot.first) / 3));
  if (frames < 2 || frame < shot.first || frame >= shot.first + frames) return 0;
  return 1 - smooth((frame - shot.first + 1) / frames);
}

// Crossfade levels of detail only when the two scenes share the same
// projection and their boundary poses coincide in world coordinates.
export function aerialWeight(fps, previous, shot, frame) {
  if (previous?.role !== 'overview' || previous.last !== shot.first || shot.model ||
      !previous.poses?.[1] || !shot.poses?.[0] ||
      !previous.poses[1].every((n, i) => Math.abs(shot.poses[0][i] - n) < 1e-5)) return 0;
  const n = Math.min(Math.round(fps * .94), Math.floor((shot.last - shot.first) / 3));
  return n > 1 && frame >= shot.first ? 1 - smooth((frame - shot.first + 1) / n) : 0;
}

// Travel via a high point for distant landmarks. Settle horizontally before
// descending, so the foreground is never swept sideways across the lens.
export function flyBetween(from, to, t) {
  if (t <= 0) return from.slice();
  if (t >= 1) return to.slice();
  const reach = Math.hypot(from[0]-to[0], from[2]-to[2]);
  const high = Math.max(reach * .82, from[5], to[5]);
  const climb = Math.log(high/from[5]), descent = Math.log(high/to[5]);
  const u = smooth(t), turn = climb/(climb+descent || 1);
  const d = u < turn ? from[5]*Math.exp(climb*smooth(u/turn))
    : to[5]*Math.exp(descent*smooth((1-u)/(1-turn)));
  const side = smooth((u-.46*turn)/.54);
  const pose = from.map((v,i) => mix(v,to[i],side));
  const yaw = to[3]-from[3];
  pose[3] = from[3]+Math.atan2(Math.sin(yaw),Math.cos(yaw))*u;
  pose[4] = mix(from[4],to[4],u)+.16*Math.sin(u*Math.PI);
  pose[5] = d;
  return pose;
}
// A GLB can include a long quay, table or river underneath a much smaller object.
// In automatic detail views, fit the elevated subject while keeping its base in frame.
export function subjectFraming(bounds, parts) {
  const { min, max } = bounds;
  const height = max[1] - min[1];
  const top = parts.filter((p) => p.max[1] >= min[1] + height * 0.28);
  const low = min.slice(),
    high = max.slice();
  for (const i of [0, 2]) {
    let a = Infinity,
      b = -Infinity;
    for (const p of top) {
      a = Math.min(a, p.min[i]);
      b = Math.max(b, p.max[i]);
    }
    if (b > a && b - a < (max[i] - min[i]) * 0.68) {
      low[i] = a;
      high[i] = b;
    }
  }
  const [width, , depth] = high.map((x, i) => x - low[i]);
  const center = high.map((x, i) => (x + low[i]) * 0.5);
  // Include depth at the default three-quarter viewing angle and leave breath for captions.
  const span = Math.max(width * 0.68 + depth * 0.22, height * 1.1 + depth * 0.41, depth * 0.76);
  return { center, span };
}
export function locate(path, t) {
  if (path.length === 1) return { point: path[0], edge: 0 };
  let d = lengths.get(path);
  if (!d) {
    d = [0];
    for (let i = 1; i < path.length; i++)
      d.push(d[i - 1] + Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]));
    lengths.set(path, d);
  }
  const x = clamp(t) * d.at(-1);
  let a = 0,
    b = d.length - 1;
  while (b > a + 1) {
    const m = (a + b) >> 1;
    if (d[m] <= x) a = m;
    else b = m;
  }
  const u = (x - d[a]) / (d[b] - d[a] || 1);
  return { point: path[a].map((v, i) => mix(v, path[b][i], u)), edge: a };
}

// A short ease-in/out preserves a constant pace across most of a road.
export function travel(t) {
  const edge = 0.19,
    x = clamp(t);
  const ramp = (u) => (edge * u ** 3 * (1 - u * 0.5)) / (1 - edge);
  return x < edge ? ramp(x / edge) : x > 1 - edge ? 1 - ramp((1 - x) / edge) : (x - 0.5 * edge) / (1 - edge);
}
// Smooth the camera target around bends, never the visible route dot.
function focus(path, t, radius) {
  if (path.length === 1) return path[0];
  const width = Math.min(t, 1 - t, 0.18, (radius * 0.099) / lengths.get(path).at(-1));
  const aim = [0, 0, 0];
  let sum = 0;
  for (let i = -7; i <= 7; i++) {
    const weight = (1 + Math.cos((Math.PI * i) / 8)) * 0.5;
    const { point } = locate(path, t + (width * i) / 7);
    for (let j = 0; j < 3; j++) aim[j] += weight * (point[j] || 0);
    sum += weight;
  }
  return aim.map((v) => v / sum);
}

// Large inter-town moves need a higher, steeper camera than a street turn.
// Track the marker on the real road, while softening bends in the view only.
function shotPose(shot, frame) {
  let a = shot.first,
    pose = shot.poses[0];
  for (const next of [...(shot.moves || []), { frame: shot.last - 1, pose: shot.poses[1] }]) {
    if (frame <= next.frame) {
      const offset = smooth((frame - a) / Math.max(1, next.frame - a));
      return pose.map((x, i) => mix(x, next.pose[i], offset));
    }
    a = next.frame;
    pose = next.pose;
  }
  return pose;
}

// Focus on the connected urban core. A single outlying stop should not
// reduce a town to a few pixels in the corner of a regional map.
export function overviewPose({ roam, routeStops }, u = 0) {
  const [ox, oz] = roam.origin || [0, 0];
  const reach = 5200 / (roam.metresPerUnit || 5);
  const points = routeStops.map((s) => s.mapPoint || s.path?.[0]).filter((p) =>
    Number.isFinite(p?.[0]) && Number.isFinite(p?.[1]));
  let cluster = [];
  for (const [x, z] of points) {
    const near = points.filter(([i, j]) => Math.hypot(x - i, z - j) <= reach);
    if (near.length > cluster.length) cluster = near;
  }
  const bound = (a, n) => {
    const coords = cluster.map((p) => p[n]);
    const mid = (Math.min(...coords) + Math.max(...coords)) / 2;
    return [Number.isFinite(mid) ? mid : a, Math.max(0, Math.max(...coords) - Math.min(...coords))];
  };
  const [x, w] = bound(ox + roam.width / 2, 0);
  const [z, d] = bound(oz + roam.height / 2, 1);
  const radius = Math.min(Math.max(roam.width, roam.height) * 1.25,
    Math.max(w * 1.35, d * 1.53, Math.min(reach * .77, Math.max(1, ...routeStops.map((s) => s.range || 1)) * 6)));
  return [x, routeStops[0]?.y || 0, z, -.2 + .25 * u, .73 - .06 * u, radius * (1.08 - .23 * u)];
}

export function cameraAt(doc, shot, frame, view = null) {
  const u = clamp((frame - shot.first) / Math.max(1, shot.last - shot.first - 1));
  if (shot.role === 'overview') {
    const pose = shot.poses?.length ? shotPose(shot, frame) : overviewPose(doc, u);
    return { pose, progress: u, mode: 0 };
  }
  if (shot.model) {
    if (shot.moves?.length) return { pose: shotPose(shot, frame), progress: u, mode: 2 };
    const poses = shot.poses.length
      ? shot.poses
      : shot.autoMatch
        ? [
            [0, 0.06, 0, -0.1, 0.17, 2.35],
            [0, 0.06, 0, 0.1, 0.17, 2.16],
          ]
        : [
            [0, 0, 0, -0.34, 0.32, 3.5],
            [0, 0, 0, 0.34, 0.38, 3.22],
          ];
    return { pose: poses[0].map((n, i) => mix(n, poses[1][i], smooth(u))), progress: u, mode: 2 };
  }
  const { routeStops: stops, roam } = doc,
    i = shot.station,
    stop = stops[i],
    prev = stops[i - 1] || stop;
  const p = clamp((frame - stop.first) / (stop.frames - 1));
  const progress = i ? travel(p) : 0;
  const {
    point: [x, z, h],
    edge,
  } = locate(stop.path, progress);
  const [ox, oz] = roam.origin || [0, 0];
  const wide = Math.max(roam.width * 0.89, roam.height * 1.28);
  const mode = view ?? (!i && p < 0.36 && !roam.region ? 0 : 1);
  const area = view != null ? (view === 0 ? 1 : 0) : i ? 0 : 1 - smooth((p - 0.16) / 0.84);
  const range = mix(prev.range, stop.range, progress);
  const road = lengths.get(stop.path)?.at(-1) || 0;
  const sweep = smooth(road / Math.max(1, range * 10));
  const lift = Math.sin(Math.PI * p) ** 2;
  const climb = Math.min(road * 0.2, Math.min(roam.width, roam.height) * 0.28) * sweep;
  const distanceOnRoad = range * (1 + (i ? 0.36 : 0) * lift) + lift * climb;
  const restFrames = Math.max(0, stop.last - stop.first - stop.frames);
  const hold = clamp((frame - stop.first - stop.frames + 1) / Math.max(1, restFrames));
  // Map paths are [east, south, elevation]. Three and glTF are Y-up.
  const [cx, cz, cy] = focus(stop.path, progress, distanceOnRoad);
  const az = mix(prev.azimuth, stop.azimuth, progress);
  // A brief landing must never compress an entire orbit into a few frames.
  const orbit = 0.28 * smooth(restFrames / (doc.fps * 6));
  const yaw = az + 0.058 * Math.sin(progress * Math.PI * 2) + orbit * Math.sin(Math.PI * hold) ** 2;
  const pitch = mix(prev.pitch, stop.pitch, progress) + (0.08 + sweep * 0.53) * lift;
  const distance = mode === 2 ? range * 0.63 : Math.exp(mix(Math.log(distanceOnRoad), Math.log(wide), area));
  const pose = [
    mix(cx, ox + roam.width / 2, area),
    cy + distance * 0.035,
    mix(cz, oz + roam.height / 2, area),
    mix(yaw, -0.08, area),
    mode === 2 ? 0.48 : mix(pitch, 1.17, area),
    distance,
  ];
  if (shot.poses?.length && view == null) pose.splice(0, 6, ...shotPose(shot, frame));
  return { pose, progress, edge, mode, point: [x, z, h] };
}

// Match the viewer and the offline camera near the vertical viewing limit.
export const clampPitch = (pitch) => Math.max(-1.48, Math.min(1.53, pitch));

export function eyeOf([x, y, z, yaw, pitch, d]) {
  return [
    x + Math.sin(yaw) * Math.cos(pitch) * d,
    y + Math.sin(pitch) * d,
    z + Math.cos(yaw) * Math.cos(pitch) * d,
  ];
}
