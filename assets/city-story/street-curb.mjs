// SPDX-License-Identifier: Apache-2.0
// Optional illustrative paving and stationary vehicles near the narrated
// streets. Placements belong to the drawing, never to the source map.
import { pavementSurface } from './street-surfaces.mjs';

const paint = [0xe2e1de, 0x535d68, 0x384353, 0xb1aea7, 0xefebe3, 0x39393e, 0x964235, 0xc7cfd4];
const sphere = (a, b, r) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 < r * r;

function segmentDistance([x, z], [a, b], [c, d]) {
  const dx = c - a,
    dz = d - b;
  const k = Math.min(1, Math.max(0, ((x - a) * dx + (z - b) * dz) / (dx * dx + dz * dz || 1)));
  return Math.hypot(x - a - dx * k, z - b - dz * k);
}

function bounds(ring) {
  let left = Infinity,
    top = Infinity,
    right = -Infinity,
    bottom = -Infinity;
  for (const [x, z] of ring) {
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, z);
    bottom = Math.max(bottom, z);
  }
  return { left, right, top, bottom };
}

function crossesWater([x, z], { ring, box: { left, right, top, bottom } }, r) {
  if (x < left - r || x > right + r || z < top - r || z > bottom + r) return false;
  let inside = false;
  for (let k = 0, l = ring.length - 1; k < ring.length; l = k++) {
    const [a, b] = ring[k],
      [u, v] = ring[l];
    if (segmentDistance([x, z], ring[k], ring[l]) < r) return true;
    if (b > z !== v > z && x < a + ((z - b) * (u - a)) / (v - b)) inside = !inside;
  }
  return inside;
}

// The strip stays just below the road mesh. At crossings the road always
// wins, without a row of raised kerbstones through the crossing street.
export function kerbLayout(data, network, stops, widthOf) {
  const m = 1 / data.metresPerUnit;
  const range = (a, b) =>
    stops.reduce((n, { x, z }) => Math.min(n, segmentDistance([x, z], a, b)), Infinity) / m;
  const lines = [];
  for (const { path, cls, brunnel } of network.roads) {
    const width = widthOf(cls);
    if (!width || brunnel || /^(motorway|trunk|path)$/.test(cls)) continue;
    for (let i = 1; i < path.length; i++) {
      const a = path[i - 1],
        b = path[i];
      const proximity = range(a, b);
      if (proximity > 310) continue;
      const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (d < 0.01 * m) continue;
      const dx = (b[0] - a[0]) / d,
        dz = (b[1] - a[1]) / d;
      lines.push({ a, b, dx, dz, width, cls, d: d / m, proximity });
    }
  }
  const lots = data.buildings.map(([, outline]) => bounds(outline));
  const water = (network.water || []).map((ring) => ({ ring, box: bounds(ring) }));
  const posts = [...data.trees, ...(data.streetLights || [])];
  const cars = [],
    tiles = [];
  // Reserve the geometry budget for the nearest streets across all stops.
  for (const line of lines.sort((a, b) => a.proximity - b.proximity)) {
    const { a, dx, dz, width, cls, d } = line;
    let seed = Math.imul(Math.round(a[0] / m), 73856093) ^ Math.imul(Math.round(a[1] / m), 19349663);
    const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    for (const side of [-1, 1]) {
      const point = (t, s) => [a[0] + m * (dx * t - dz * s * side), a[1] + m * (dz * t + dx * s * side)];
      const edge = width * 0.5;
      for (let t = 0; t < d; t += 9) {
        const end = Math.min(d, t + 9);
        const centre = point((t + end) / 2, edge + 1.5);
        if (range(centre, centre) > 291 || water.some((w) => crossesWater(centre, w, 1.52 * m))) continue;
        tiles.push([
          point(t, edge - 0.12),
          point(end, edge - 0.12),
          point(end, edge + 3.05),
          point(t, edge + 3.05),
          (end - t) / 6,
        ]);
      }
      // Leave the footway free at short bends, junctions and main roads.
      if (!['minor', 'service', 'tertiary'].includes(cls) || d < 18) continue;
      for (let t = 7 + random() * 11; t < d - 7; t += 10 + random() * 23) {
        const place = point(t, edge + 1.43),
          [x, z] = place;
        const scale = 0.92 + random() * 0.12,
          colour = paint[Math.floor(random() * paint.length)],
          estate = random() < 0.4;
        if (range(place, place) > 222 || cars.length >= 256) continue;
        if (stops.some((s) => s.clearance_m > 0 && sphere(place, [s.x, s.z], (s.clearance_m + 2.6) * m)))
          continue;
        if (cars.some((c) => sphere(c.place, place, 5.7 * m)) || posts.some((p) => sphere(p, place, 2.6 * m)))
          continue;
        if (
          lots.some(
            (q) =>
              x >= q.left - 2.6 * m &&
              x <= q.right + 2.6 * m &&
              z >= q.top - 2.6 * m &&
              z <= q.bottom + 2.6 * m,
          )
        )
          continue;
        if (water.some((w) => crossesWater(place, w, 3.2 * m))) continue;
        if (
          lines.some(
            (other) =>
              other !== line && segmentDistance(place, other.a, other.b) < (other.width * 0.5 + 2.8) * m,
          )
        )
          continue;
        cars.push({ place, dx: dx * side, dz: dz * side, scale, colour, estate });
      }
    }
  }
  return { tiles, cars };
}

// Model-space X points along the road. Join profile loops into bevelled
// sills, shoulders, glass and roof instead of stacking rectangular blocks.
function parkedCar(mesh, { place: [x, z], dx, dz, colour, scale, estate }, alt, m) {
  const k = m * scale;
  const point = (u, h, v, c, l = 1) => {
    const a = x + (dx * u - dz * v) * k,
      b = z + (dz * u + dx * v) * k;
    return mesh.vertex(a, alt(a, b) + m * 0.075 + h * k, b, c, l);
  };
  const layers = [
    [0.185, -1.98, 2.07, 0.78, 0x353638, 0.72],
    [0.31, -2.13, 2.22, 0.896, colour, 0.68],
    [0.715, -2.14, 2.25, 0.904, colour, 0.96],
    [0.81, -2.06, 2.12, 0.838, colour, 1.13],
    [0.862, estate ? -1.93 : -1.58, 1.26, 0.841, colour, 0.86],
    [estate ? 1.48 : 1.314, estate ? -1.61 : -0.964, 0.487, 0.715, 0x314351, 0.97],
    [estate ? 1.56 : 1.394, estate ? -1.504 : -0.855, 0.388, 0.663, colour, 1.16],
  ];
  const loop = ([h, rear, front, w], c, l) =>
    [
      [rear, -w * 0.8],
      [rear + 0.19, -w],
      [front - 0.27, -w],
      [front, -w * 0.74],
      [front, w * 0.74],
      [front - 0.27, w],
      [rear + 0.19, w],
      [rear, w * 0.8],
    ].map(([u, v]) => point(u, h, v, c, l));
  let top;
  for (let i = 1; i < layers.length; i++) {
    const [, , , , color, l] = layers[i];
    const bottom = loop(layers[i - 1], color, l * 0.77);
    top = loop(layers[i], color, l);
    for (let j = 0; j < 8; j++) mesh.quad(bottom[j], top[j], top[(j + 1) % 8], bottom[(j + 1) % 8]);
  }
  for (let j = 1; j < 7; j++) mesh.indices.push(top[0], top[j], top[j + 1]);
  for (const side of [-1, 1]) {
    const glass = 0x24272e;
    mesh.quad(
      ...[
        [-0.24, 0.85, 0.856],
        [-0.15, estate ? 1.476 : 1.309, 0.728],
        [-0.03, estate ? 1.476 : 1.309, 0.728],
        [-0.115, 0.85, 0.856],
      ].map(([u, h, v]) => point(u, h, v * side, glass)),
    );
    for (const u of [-1.38, 1.37]) {
      const centre = point(u, 0.327, 0.967 * side, 0x999999);
      const ring = (r, v, color) =>
        Array.from({ length: 10 }, (_, i) => {
          const a = i * Math.PI * 0.2;
          return point(u + Math.sin(a) * r, 0.327 + Math.cos(a) * r, v * side, color);
        });
      const a = ring(0.332, 0.667, 0x232224),
        b = ring(0.332, 0.958, 0x1c1b1b);
      const c = ring(0.191, 0.964, 0x34363c),
        d = ring(0.18, 0.968, 0xb2b1ad);
      for (let i = 0; i < 10; i++) {
        const j = (i + 1) % 10;
        mesh.quad(a[i], a[j], b[j], b[i]);
        mesh.quad(b[i], b[j], c[j], c[i]);
        mesh.indices.push(centre, d[i], d[j]);
      }
    }
    for (const end of [-1, 1]) {
      const u = end < 0 ? -2.15 : 2.26;
      mesh.quad(
        ...[
          [0.5, 0.363],
          [0.695, 0.355],
          [0.72, 0.68],
          [0.53, 0.677],
        ].map(([h, v]) => point(u, h, v * side, end < 0 ? 0x9b2523 : 0xf6ead5)),
      );
    }
  }
}

// Narrow, paved margins soften the transition between the full-size wall
// and the regional terrain texture. Preserve all courtyards and leave
// difficult outlines, site-specific geometry and waterside plots alone.
export function pavingMargins(data, network, stops) {
  const m = 1 / data.metresPerUnit;
  const water = (network.water || []).map((ring) => ({ ring, box: bounds(ring) }));
  const margins = [];
  for (const [height, outline] of data.buildings) {
    if (!(height > 0) || outline.length < 4 || outline.length > 5) continue;
    const ring = outline.slice(0, 4);
    if (outline.length === 5 && !sphere(ring[0], outline[4], 1e-5 * m)) continue;
    if (!stops.some((s) => sphere(ring[0], [s.x, s.z], 188 * m))) continue;
    const area = ring.reduce((a, [x, z], i) => a + x * ring[(i + 1) % 4][1] - z * ring[(i + 1) % 4][0], 0);
    if (Math.abs(area) < 32 * m * m) continue;
    if (area < 0) ring.reverse();
    const centre = ring.reduce(([a, b], [x, z]) => [a + x / 4, b + z / 4], [0, 0]);
    const radius = Math.max(...ring.map(([x, z]) => Math.hypot(x - centre[0], z - centre[1]))) + 3 * m;
    if (
      radius > 55 * m ||
      water.some((w) => crossesWater(centre, w, radius)) ||
      stops.some((s) => s.clearance_m > 0 && sphere(centre, [s.x, s.z], radius + s.clearance_m * m))
    )
      continue;
    const normals = ring.map(([x, z], j) => {
      const [u, v] = ring[(j + 1) % 4],
        length = Math.hypot(x - u, z - v);
      return length >= 2.1 * m ? [(v - z) / length, (x - u) / length] : null;
    });
    if (normals.includes(null)) continue;
    const width = m * Math.min(1.94, Math.max(1.08, height * 0.144));
    const edge = ring.map(([x, z], i) => {
      const a = normals[(i + 3) % 4],
        b = normals[i],
        dot = a[0] * b[0] + a[1] * b[1];
      if (Math.abs(dot) > 0.27 || a[0] * b[1] - a[1] * b[0] <= 0) return null;
      const k = width / (1 + dot);
      return [x + (a[0] + b[0]) * k, z + (a[1] + b[1]) * k];
    });
    if (edge.includes(null)) continue;
    for (let i = 0, j = 3; i < 4; j = i++) margins.push([ring[j], ring[i], edge[i], edge[j]]);
  }
  return margins;
}

export function addKerbs(parent, data, network, stops, alt, widthOf, batch) {
  const m = 1 / data.metresPerUnit;
  const margins = pavingMargins(data, network, stops);
  if (margins.length) {
    const strip = batch('Building paving', pavementSurface(false));
    const point = ([x, z], light) =>
      strip.vertex(x, alt(x, z) + m * 0.035, z, 0xd4d2cc, light, x / (3 * m), z / (6 * m));
    for (const [a, b, c, d] of margins) strip.quad(point(a, 0.43), point(b, 0.43), point(c, 1), point(d, 1));
    strip.finish(parent);
  }
  const { tiles, cars } = kerbLayout(data, network, stops, widthOf);
  if (!tiles.length) return;
  const stone = batch('Street paving', pavementSurface());
  for (const [a, b, c, d, length] of tiles) {
    const corner = ([x, z], u, v) => stone.vertex(x, alt(x, z) + m * 0.075, z, 0xe5e1d9, 1, u, v);
    stone.quad(corner(a, 0, 0), corner(b, 0, length), corner(c, 1, length), corner(d, 1, 0));
  }
  stone.finish(parent);
  const paint = batch('Parked vehicles');
  for (const item of cars) parkedCar(paint, item, alt, m);
  paint.finish(parent);
}
