// SPDX-License-Identifier: Apache-2.0
// Positions are east, up, south in the registered terrain's GLB coordinate system.
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (t) => Math.max(0, Math.min(t, 1));
const smooth = (t) => clamp(t) ** 2 * (3 - 2 * clamp(t));
const lengths = new WeakMap();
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

export function cameraAt(doc, shot, frame, view = null) {
  const u = clamp((frame - shot.first) / Math.max(1, shot.last - shot.first - 1));
  if (shot.model) {
    if (shot.moves?.length) {
      let a = shot.first,
        pose = shot.poses[0];
      for (const next of [...shot.moves, { frame: shot.last - 1, pose: shot.poses[1] }]) {
        if (frame <= next.frame) {
          const offset = smooth((frame - a) / (next.frame - a));
          return { pose: pose.map((x, i) => mix(x, next.pose[i], offset)), progress: u, mode: 2 };
        }
        a = next.frame;
        pose = next.pose;
      }
    }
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
  const distanceOnRoad = range * (1 + (i ? 0.45 : 0) * Math.sin(Math.PI * progress) ** 2);
  const restFrames = Math.max(0, stop.last - stop.first - stop.frames);
  const hold = clamp((frame - stop.first - stop.frames + 1) / Math.max(1, restFrames));
  // Map paths are [east, south, elevation]. Three and glTF are Y-up.
  const [cx, cz, cy] = focus(stop.path, progress, range);
  const az = mix(prev.azimuth, stop.azimuth, progress);
  // A brief landing must never compress an entire orbit into a few frames.
  const orbit = 0.28 * smooth(restFrames / (doc.fps * 6));
  const yaw = az + 0.058 * Math.sin(progress * Math.PI * 2) + orbit * Math.sin(Math.PI * hold) ** 2;
  const pitch = mix(prev.pitch, stop.pitch, progress) + 0.08 * Math.sin(Math.PI * progress);
  const distance = mode === 2 ? range * 0.63 : Math.exp(mix(Math.log(distanceOnRoad), Math.log(wide), area));
  const pose = [
    mix(cx, ox + roam.width / 2, area),
    cy + distance * 0.035,
    mix(cz, oz + roam.height / 2, area),
    mix(yaw, -0.08, area),
    mode === 2 ? 0.48 : mix(pitch, 1.17, area),
    distance,
  ];
  if (shot.poses?.length && view == null)
    pose.splice(0, 6, ...shot.poses[0].map((x, j) => mix(x, shot.poses[1][j], smooth(u))));
  return { pose, progress, edge, mode, point: [x, z, h] };
}

export function eyeOf([x, y, z, yaw, pitch, d]) {
  return [
    x + Math.sin(yaw) * Math.cos(pitch) * d,
    y + Math.sin(pitch) * d,
    z + Math.cos(yaw) * Math.cos(pitch) * d,
  ];
}
