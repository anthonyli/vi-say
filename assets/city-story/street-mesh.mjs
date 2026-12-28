// SPDX-License-Identifier: Apache-2.0
// Compact indexed geometry for street-level tours. All distances here are
// measured in metres, then converted to the coordinate space of the DEM.
import * as T from 'three';
import { embeddedTextures, unpackGLB } from './packed-glb.mjs';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

import { streetSurfaces, shopSurface, leafSurface } from './street-surfaces.mjs';
import { addKerbs } from './street-curb.mjs';
import { streetSky } from './street-occlusion.mjs';
import { roofWings, hipTiles } from './street-roofs.mjs';

const slate = [0x526063, 0x626c71, 0x566571, 0x85847c, 0x677680, 0x79615a, 0x706b63];
const flats = [0xa4aaa4, 0x9b9990, 0xbfb3a0, 0xbdb3a5, 0x9ca6a9, 0x9e9587];
const walls = [0xbfa88e, 0xdbcbb0, 0xc2bcb0, 0x9d836d, 0xb4977c, 0xbdb39d, 0xadb2ad];
const masonry = [0xbcb7ab, 0x9f9b91, 0xae8d76, 0xc6baab, 0xaca698, 0xb69d8e, 0x898883];
const leaves = [0x4d6a49, 0x6b8053, 0x4e6c53, 0x718045, 0x4d693b, 0x48694e, 0x637744, 0x777848, 0x526749];
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const tint = new T.Color();
function batch(name, surface) {
  const positions = [],
    colors = [],
    uvs = [],
    indices = [];
  const indirect = surface?.aoMap ? [] : null;
  const vertex = (x, y, z, c, light = 1, u = 0, v = 0, visibility = 1) => {
    if (surface) uvs.push(u, v);
    if (indirect) indirect.push((visibility * 255 + 0.5) / 256, 0.5);
    positions.push(x, y, z);
    tint.setHex(c).multiplyScalar(light);
    for (const v of [tint.r, tint.g, tint.b]) colors.push(Math.round(255 * Math.min(1, v)));
    return positions.length / 3 - 1;
  };
  function quad(a, b, c, d) {
    indices.push(a, b, c, a, c, d);
  }
  function finish(parent) {
    if (!indices.length) return;
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.Float32BufferAttribute(positions, 3));
    g.setAttribute('color', new T.Uint8BufferAttribute(colors, 3, true));
    g.setIndex(indices);
    if (surface) g.setAttribute('uv', new T.Float32BufferAttribute(uvs, 2));
    if (indirect) g.setAttribute('uv1', new T.Float32BufferAttribute(indirect, 2));
    if (name === 'Tree canopy' || surface?.flatShading === false) g.computeVertexNormals();
    const material = new T.MeshStandardMaterial({
      name,
      vertexColors: true,
      roughness: 0.86,
      side: T.DoubleSide,
      flatShading: name !== 'Tree canopy',
      ...surface,
    });
    const mesh = new T.Mesh(g, material);
    mesh.name = name;
    parent.add(mesh);
  }
  return { vertex, quad, indices, finish };
}

// Rectangular, low-rise buildings can carry a ridge. Keep complex perimeters
// and holes intact, including courtyards. No footprint is rescaled to fit.
export function ridgeOf(points) {
  if (points.length !== 4) return null;
  const p = points.slice();
  if (distance(p[0], p[1]) < distance(p[1], p[2])) p.push(p.shift());
  const [a, b, c, d] = p;
  const length = distance(a, b),
    depth = distance(b, c);
  if (
    !depth ||
    !length ||
    Math.abs((b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])) > 0.17 * depth * length ||
    Math.hypot(a[0] + c[0] - b[0] - d[0], a[1] + c[1] - b[1] - d[1]) > 0.18 * depth
  )
    return null;
  const mid = (a, b) => a.map((x, j) => (x + b[j]) / 2);
  return { p, depth, length, left: mid(a, d), right: mid(b, c) };
}

// Basis of a vertical face. Distances accepted by box() are in metres.
// One shared trim mesh keeps thousands of sills and reveals in a single draw.
function edgeTrim(part, a, b, y, m) {
  const d = distance(a, b);
  const dx = ((b[0] - a[0]) * m) / d,
    dz = ((b[1] - a[1]) * m) / d;
  function box(x, h, out, w, height, depth, color, light = 1) {
    const rim = (i, j, k) =>
      part.vertex(
        a[0] + dx * (x + i * w) + dz * (out + k * depth),
        y + m * (h + j * height),
        a[1] + dz * (x + i * w) - dx * (out + k * depth),
        color,
        light * (j > 0 ? 1 : 0.68),
      );
    const layer = (k) => [rim(-0.5, -0.5, k), rim(-0.5, 0.5, k), rim(0.5, 0.5, k), rim(0.5, -0.5, k)];
    const front = layer(0.5),
      back = layer(-0.5);
    part.quad(...front);
    part.quad(...back.slice().reverse());
    for (let i = 0, j = 3; i < 4; j = i++) part.quad(front[j], back[j], back[i], front[i]);
  }
  return box;
}

// The coping follows the real slope, including non-square footprints.
function verge(mesh, a, peak, base, rise, nx, nz, m, color) {
  const end = (p, y) => {
    const corner = (d, h, light) =>
      mesh.vertex(p[0] + nx * d * m, y + h * m, p[1] + nz * d * m, color, light);
    return [
      corner(-0.09, -0.095, 0.59),
      corner(0.17, -0.095, 0.67),
      corner(0.17, 0.092, 0.92),
      corner(-0.09, 0.092, 1.13),
    ];
  };
  const bottom = end(a, base),
    top = end(peak, base + rise);
  for (let i = 0, j = 3; i < 4; j = i++) mesh.quad(bottom[j], bottom[i], top[i], top[j]);
  mesh.quad(...bottom.slice().reverse());
  mesh.quad(...top);
}

function faceDetails(box, length, height, levels, count, color, near, shop, random, glazed, balcony) {
  const step = length / count,
    rise = height / levels;
  const stone = 0xb8b3a3;
  box(length * 0.5, 0.32, 0.015, length, 0.64, 0.15, 0x645f54);
  box(length * 0.5, height - 0.14, 0.09, length, 0.22, 0.32, stone);
  if (!near || step < 1.7 || rise < 2 || count * levels > 160) return;
  // A downpipe terminates above the pavement. Keep it off narrow returns.
  if (length > 5 && height > 3.9) {
    const dx = length - 0.22;
    box(dx, height * 0.5, 0.16, 0.115, height - 0.38, 0.12, 0x746f66);
    for (let j = 1; j < levels; j++) box(dx, j * rise, 0.16, 0.17, 0.084, 0.21, 0x504c43);
  }
  const entrance = Math.floor(count / 2);
  const muntin = 0x675948;
  for (let row = 0; row < levels; row++) {
    const base = row * rise;
    if (row) box(length * 0.5, base, -0.01, length, 0.125, 0.23, stone);
    for (let i = 0; i < count; i++) {
      const x = (i + 0.5) * step;
      if (!row && (i === entrance || shop)) {
        const opening = Math.min(rise * 0.79, 3.22);
        const width = i === entrance && !shop ? Math.min(step * 0.75, 2.1) : step * 0.95;
        box(x, opening / 2, 0.089, width, opening, 0.085, 0x203240);
        box(x, 0.095, 0.33, width + 0.22, 0.19, 0.8, 0x958a79);
        for (let k = -1; k <= 1; k++)
          box(x + width * 0.48 * k, opening * 0.5, 0.17, k ? 0.106 : 0.055, opening, 0.15, muntin);
        box(x, opening * 0.84, 0.175, width, 0.073, 0.13, muntin);
        box(x, opening + 0.08, 0.38, width + 0.2, 0.16, 0.88, shop ? color : stone);
        if (shop) box(x, opening + 0.34, 0.26, step * 0.97, 0.39, 0.46, color, 0.68);
        continue;
      }
      // Opening, recessed glass plane, lining, lintel and projecting sill.
      const mid = base + (glazed ? 0.5 : 0.52) * rise,
        w = (glazed ? 0.91 : 0.6) * step,
        h = (glazed ? 0.76 : 0.54) * rise;
      const trim = step < 2.6 ? 0.072 : 0.102;
      for (const k of [-1, 1]) box(x + k * 0.5 * w, mid, 0.071, trim, h, 0.174, stone);
      box(x, mid + h * 0.5, 0.064, w + trim, trim, 0.17, stone);
      box(x, mid - h * 0.5, 0.118, w + 0.17, 0.105, 0.29, 0xc8bfae);
      if (balcony && row && i % 2 === 0 && step > 2.4) {
        // Shallow projecting balconies with an open balustrade.
        const width = step * 0.88;
        box(x, base + 0.04, 0.49, width, 0.18, 1.06, stone);
        for (const s of [-1, 1]) box(x + s * width * 0.47, base + 0.59, 0.51, 0.087, 0.97, 0.96, stone);
        box(x, base + 1.1, 0.975, width, 0.094, 0.103, 0x515656);
        box(x, base + 0.27, 0.975, width, 0.134, 0.091, 0x756d5f);
        for (let k = -3; k <= 3; k++)
          box(x + k * width * 0.123, base + 0.683, 0.975, 0.036, 0.83, 0.04, 0x565452);
        continue;
      }
      if (!glazed && row && step > 2.85 && random() < 0.19) {
        box(x + w * 0.5 + 0.39, base + 0.32 * rise, 0.19, 0.66, 0.46, 0.38, 0xb3af9f);
        box(x + w * 0.5 + 0.39, base + 0.32 * rise, 0.386, 0.5, 0.32, 0.034, 0x504c47);
      }
    }
  }
}

// Fit service enclosures inside a roof, including irregular outlines. Keep
// mechanical plant off small homes, courtyards, setbacks and parapets.
function terraceEquipment(part, rings, top, m, random) {
  const outline = rings[0];
  const xs = outline.map((p) => p[0]),
    zs = outline.map((p) => p[1]);
  const x0 = Math.min(...xs),
    x1 = Math.max(...xs),
    z0 = Math.min(...zs),
    z1 = Math.max(...zs);
  if (Math.min(x1 - x0, z1 - z0) < 8 * m) return;
  let longest = 0,
    u = 1,
    v = 0;
  for (let i = 0; i < outline.length; i++) {
    const a = outline[i],
      b = outline[(i + 1) % outline.length],
      d = distance(a, b);
    if (d > longest) {
      longest = d;
      u = (b[0] - a[0]) / d;
      v = (b[1] - a[1]) / d;
    }
  }
  const inside = (x, z, ring) => {
    let hit = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [a, b] = ring[i],
        [c, d] = ring[j];
      if (b > z !== d > z && x < ((c - a) * (z - b)) / (d - b) + a) hit = !hit;
    }
    return hit;
  };
  const done = [];
  const area = ((x1 - x0) * (z1 - z0)) / (m * m);
  const budget = Math.min(16, Math.ceil(area / 440));
  for (let i = 0; i < budget * 8 && done.length < budget; i++) {
    const x = x0 + (x1 - x0) * (0.08 + 0.84 * random()),
      z = z0 + (z1 - z0) * (0.08 + 0.84 * random());
    const mayFit = (a, b) => {
      const l = x + m * (a * u - b * v),
        r = z + m * (a * v + b * u);
      return inside(l, r, outline) && !rings.slice(1).some((loop) => inside(l, r, loop));
    };
    if (done.some((p) => distance(p, [x, z]) < 6.4 * m)) continue;
    if (![-3, 0, 3].every((a) => [-2, 0, 2].every((b) => mayFit(a, b)))) continue;
    const put = edgeTrim(part, [x, z], [x + u, z + v], top, m);
    const skylight = random() < 0.3;
    if (!done.length && area > 275) {
      put(0, 1.15, 0, 4.95, 2.3, 3.18, 0x92897f);
      put(0, 2.4, 0, 5.31, 0.22, 3.57, 0xc0b9ac);
      put(-1.1, 0.97, 1.61, 1.15, 1.94, 0.093, 0x4c555a);
      for (let j = 0; j < 4; j++) put(1.1, 1.32 + j * 0.14, 1.63, 1.14, 0.073, 0.09, 0x4c5755);
    } else if (skylight) {
      put(0, 0.29, 0, 5.12, 0.58, 2.98, 0x757673);
      put(0, 0.58, 0, 4.91, 0.12, 2.78, 0x425c6e);
      for (let k = -2; k <= 2; k++) put(k * 0.97, 0.66, 0, 0.08, 0.076, 2.91, 0xbab6ac);
    } else {
      for (const k of [-1, 1]) {
        const a = 1.09 * k;
        put(a, 0.17, 0, 1.99, 0.34, 2.56, 0x66635d);
        put(a, 0.74, 0, 1.78, 0.91, 2.28, 0xb5b1a5);
        put(a, 1.21, 0, 1.54, 0.047, 1.95, 0x525657);
        for (let j = -2; j <= 2; j++) put(a + 0.278 * j, 1.25, 0, 0.102, 0.052, 1.98, 0xa7a69a);
      }
    }
    done.push([x, z]);
  }
}

// A vertical or leaning tapered shaft, shared by the trunks and lamp posts.
function shaft(mesh, x, z, lo, hi, r1, r2, color, dx = 0, dz = 0, sides = 5) {
  const end = [];
  for (let i = 0; i < sides; i++) {
    const angle = (2 * Math.PI * i) / sides;
    const u = Math.cos(angle),
      v = Math.sin(angle);
    end.push([
      mesh.vertex(x + u * r1, lo, z + v * r1, color, 0.62),
      mesh.vertex(x + dx + u * r2, hi, z + dz + v * r2, color, 1),
    ]);
  }
  for (let i = 0, j = sides - 1; i < sides; j = i++) mesh.quad(end[j][0], end[j][1], end[i][1], end[i][0]);
}

function branches(foliage, x, z, mid, radius, stretch, color, random) {
  // Shallow curved patches spread over a three-dimensional crown. The
  // normals point outwards, keeping the leaf colour continuous as we orbit.
  for (let i = 0; i < 13; i++) {
    const a = i * 2.39996 + x,
      sy = (i + 0.5) / 8.5 - 0.56;
    const horizontal = Math.sqrt(1 - sy * sy);
    const facing = [Math.cos(a) * horizontal, sy, Math.sin(a) * horizontal];
    const dx = [-Math.sin(a), 0, Math.cos(a)];
    const dy = [-sy * Math.cos(a), horizontal, -sy * Math.sin(a)];
    const r = radius * (0.44 + 0.3 * random());
    const reach = 0.68 + 0.33 * random();
    const light = (1.29 + sy * 0.64) * (0.81 + 0.54 * random());
    const points = [];
    for (const h of [-1, 0, 1])
      for (const w of [-1, 0, 1]) {
        const offset = (axis) =>
          facing[axis] * radius * (reach - 0.18 * (w * w + h * h)) + r * (dx[axis] * w + dy[axis] * h);
        points.push(
          foliage.vertex(
            x + offset(0),
            mid + stretch * offset(1),
            z + offset(2),
            color,
            light * (1 + 0.17 * h),
            0.5 + w * 0.5,
            0.5 - h * 0.5,
          ),
        );
      }
    for (const j of [0, 1, 3, 4]) foliage.quad(points[j], points[j + 3], points[j + 4], points[j + 1]);
  }
}

export function buildStreets(parent, terrain, alt, stops, network, widthOf) {
  let state = 49273;
  const random = () => (state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 4294967296;
  const pick = (a) => a[Math.floor(a.length * random())];
  const m = 1 / terrain.metresPerUnit;
  const nearby = (x, z, r) => stops.some((p) => Math.hypot(p.x - x, p.z - z) < r * m);
  const surfaces = streetSurfaces();
  const shopFinish = shopSurface();
  const visibility = terrain.streetscape ? streetSky(terrain.buildings, terrain.metresPerUnit, alt) : null;
  if (visibility) {
    // A single linear, non-repeating lookup on the second UV set. Window
    // colour, normal, roughness and emission keep their own tiled UVs.
    const data = new Uint8Array(256 * 4);
    for (let i = 0; i < 256; i++) data.set([i, i, i, 255], 4 * i);
    const ao = new T.DataTexture(data, 256, 1);
    ao.channel = 1;
    ao.minFilter = ao.magFilter = T.LinearFilter;
    ao.name = 'Facade sky visibility';
    ao.needsUpdate = true;
    for (const material of [surfaces.facade, surfaces.timber, shopFinish]) material.aoMap = ao;
  }
  const city = batch('Building walls', surfaces.facade),
    roof = batch('Roof tiles', surfaces.terrace);
  const timber = batch('Timber windows', surfaces.timber);
  const ends = batch('Brick gables', surfaces.gable);
  const pitched = batch('Pitched tiles', surfaces.tiles),
    grove = batch('Tree canopy');
  const trim = batch('Street trim'),
    lamps = batch('Street lamps');
  const shops = batch('Shop windows', shopFinish),
    foliage = batch('Leaf clusters', leafSurface());
  const clean = (ring) => (distance(ring[0], ring.at(-1)) < 1e-6 ? ring.slice(0, -1) : ring);
  for (const [height, outline, holes = []] of terrain.buildings) {
    if (!Number.isFinite(height) || height <= 0 || outline.length < 3) continue;
    const polygon = clean(outline);
    if (polygon.length < 3) continue;
    const [x, z] = polygon[0];
    const y = alt(x, z),
      top = y + height * m;
    const near = nearby(x, z, 790);
    // A spatial key keeps the facade mix stable when another block changes.
    const style = Math.abs(Math.imul(Math.round(x / m), 73856093) ^ Math.imul(Math.round(z / m), 19349663));
    const shade = pick(height < 11 && style % 5 < 3 ? masonry : walls);
    // Reverse courtyard winding as well, so trim always projects into open air.
    const rings = [polygon, ...holes.filter((h) => h.length > 2).map(clean)].map((loop, index) => {
      const area = loop.reduce((sum, [x, z], i) => {
        const q = loop[(i + 1) % loop.length];
        return sum + x * q[1] - q[0] * z;
      }, 0);
      return (index ? area > 0 : area < 0) ? loop.slice().reverse() : loop;
    });
    const ridge = rings.length === 1 && ridgeOf(rings[0]);
    const gabled = ridge && height < 15 && ridge.depth < 30 * m && random() < 0.82;
    const frontage = nearby(x, z, 108),
      mid = frontage || nearby(x, z, 232);
    const glazed = height > 7 && (!ridge || ridge.length > 16 * m) && random() < 0.48;
    const traditional = gabled && height < 11 && style % 5 !== 1;
    const wall = traditional ? timber : glazed ? shops : city;
    const modern = wall === shops;
    const balcony = !traditional && !modern && height > 6 && height < 24 && style % 4 === 0;
    const bay = (height > 24 ? 3.45 : traditional ? 2.81 : 3.1) * (0.91 + (style % 13) * 0.015);
    const levels = Math.max(1, Math.min(120, Math.round(height / 3.3)));
    const shop = frontage && (glazed || (height < 16 && random() < 0.56));
    const sign = pick([0x733d35, 0x514637, 0x374940, 0x585055, 0x35444b]);
    for (const loop of rings) {
      for (let i = 0; i < loop.length; i++) {
        const a = loop[i],
          b = loop[(i + 1) % loop.length],
          length = distance(a, b) / m;
        if (length < 0.01) continue;
        const count = Math.max(1, Math.round(length / bay));
        const u = Math.floor(random() * 4) / 4,
          v = Math.floor(random() * 4) / 4;
        const sample = visibility && near;
        const n = sample && mid ? Math.min(24, Math.ceil(length / 7.5)) : 1;
        const nx = (b[1] - a[1]) / (length * m),
          nz = (a[0] - b[0]) / (length * m);
        let prior;
        for (let column = 0; column <= n; column++) {
          const f = column / n;
          const x = a[0] + f * (b[0] - a[0]),
            z = a[1] + f * (b[1] - a[1]);
          const floor = Math.min(y, alt(x, z)) - 0.48 * m;
          const heights = sample && mid && height > 3.5 ? [floor, y + 2.7 * m, top] : [floor, top];
          const access = sample && visibility(x, z, nx, nz, heights);
          const ids = heights.map((h, j) =>
            wall.vertex(
              x,
              h,
              z,
              shade,
              0.73 + (0.44 * (h - floor)) / (top - floor),
              u + (f * count) / 4,
              v + (levels * (top - h)) / (4 * height * m),
              access ? access[j] * (j === 0 ? 0.7 : 1) : 1,
            ),
          );
          if (prior) {
            for (let j = 1; j < ids.length; j++) wall.quad(prior[j - 1], prior[j], ids[j], ids[j - 1]);
          }
          prior = ids;
        }
        if (mid && length > 0.6) {
          const box = edgeTrim(trim, a, b, y, m);
          const details = frontage && loop === rings[0] && length > 2.6;
          faceDetails(
            box,
            length,
            height,
            levels,
            count,
            sign,
            details,
            shop && (modern || i % 2 === 0),
            random,
            modern,
            balcony,
          );
          if (!gabled) {
            box(length / 2, height + 0.21, -0.12, length, 0.49, 0.235, shade);
            box(length / 2, height + 0.48, -0.12, length, 0.08, 0.29, 0xb2a899);
          }
        }
      }
    }
    if (gabled) {
      const { p, depth, length, left, right } = ridge;
      const color = pick(slate),
        rise = Math.min(3.6 * m, depth * (0.154 + (style % 7) * 0.021));
      const lengthUV = Math.max(1, Math.round(length / (0.234 * m))) / 18;
      const slope = Math.hypot(depth * 0.5, rise) / (m * 3.9);
      for (const [i, j, r, s] of [
        [0, 1, left, right],
        [2, 3, right, left],
      ]) {
        const point = (u, v) => {
          const e = p[u],
            t = p[(u + (u % 2 ? 1 : 3)) % 4];
          const k = near ? (0.32 * m) / depth : 0;
          return pitched.vertex(
            e[0] + (e[0] - t[0]) * k,
            top - rise * 2 * k,
            e[1] + (e[1] - t[1]) * k,
            color,
            0.96,
            v,
            slope,
          );
        };
        const peak = (q, u) => pitched.vertex(q[0], top + rise, q[1], color, 1.16, u, 0);
        pitched.quad(point(i, 0), peak(r, 0), peak(s, lengthUV), point(j, lengthUV));
      }
      for (const [a, b, r] of [
        [3, 0, left],
        [1, 2, right],
      ]) {
        const d = distance(p[a], p[b]),
          width = d / m;
        const nx = (p[b][1] - p[a][1]) / d,
          nz = (p[a][0] - p[b][0]) / d;
        ends.indices.push(
          ends.vertex(p[a][0], top, p[a][1], shade, 0.83, 0, 0),
          ends.vertex(r[0], top + rise, r[1], shade, 0.61, width / 6.24, -rise / (2.56 * m)),
          ends.vertex(p[b][0], top, p[b][1], shade, 0.83, width / 3.12, 0),
        );
        if (!mid || width < 2.6 || rise < 0.7 * m) continue;
        const cap = traditional ? 0x484c4d : 0x736d65;
        for (const endpoint of [p[a], p[b]]) verge(trim, endpoint, r, top, rise, nx, nz, m, cap);
        const box = edgeTrim(trim, p[a], p[b], top, m);
        box(width / 2, 0.042, 0.052, width + 0.11, 0.104, 0.23, cap);
        // Deep-set attic louvres with a lintel and a projecting stone drip.
        const y = (0.405 * rise) / m,
          h = Math.min(0.66, (rise / m) * 0.36),
          w = Math.min(width * 0.116, 0.94);
        box(width / 2, y, 0.025, w, h, 0.085, 0x302e2a);
        for (const sign of [-1, 1]) {
          box(width / 2 + (sign * (w + 0.08)) / 2, y, 0.056, 0.089, h + 0.057, 0.144, 0x887e6c);
          box(width / 2, y + (sign * (h + 0.073)) / 2, 0.103, w + 0.284, 0.105, 0.252, 0x9e9686);
        }
        if (frontage)
          for (let j = -2; j <= 2; j++) {
            box(width / 2, y + h * 0.166 * j, 0.092, w, 0.046, 0.116, traditional ? 0x745841 : 0x565850);
          }
      }
      if (mid) {
        const span = length / m;
        edgeTrim(trim, left, right, y, m)(
          span * 0.5,
          height + rise / m + 0.065,
          0,
          span + 0.36,
          0.2,
          0.29,
          0x6e6962,
        );
        for (const [i, j] of [
          [0, 1],
          [2, 3],
        ]) {
          const line = edgeTrim(trim, p[i], p[j], y, m);
          line(span * 0.5, height - 0.21, 0.26, span + 0.13, 0.21, 0.21, 0x464442);
          if (frontage) {
            const step = span / Math.max(1, Math.round(span / 0.85));
            for (let u = step / 2; u < span; u += step)
              line(u, height - 0.36, 0.13, 0.115, 0.17, 0.36, 0x655444);
          }
        }
      }
    } else {
      const color = pick(flats);
      const vertices = rings
        .flat()
        .map(([u, v]) => roof.vertex(u, top, v, color, 1, u / (m * 7.5), v / (m * 7.5)));
      const loops = rings.map((r) => r.map(([u, v]) => new T.Vector2(u, v)));
      for (const [a, b, c] of T.ShapeUtils.triangulateShape(loops[0], loops.slice(1)))
        roof.indices.push(vertices[c], vertices[b], vertices[a]);
      const wings = terrain.streetscape && near && !ridge && height <= 11 && polygon.length < 80
        ? roofWings(rings,m) : [];
      if (wings.length) hipTiles(pitched,wings,slate[style%slate.length],top,m);
      else if (mid) terraceEquipment(trim, rings, top, m, random);
    }
  }
  for (const [x, z] of terrain.trees) {
    const y = alt(x, z),
      size = (1.72 + random() * 2.48) * m,
      col = pick(leaves);
    const detailed = nearby(x, z, 192);
    const radius = detailed ? size * 0.54 : size;
    const stretch = 0.69 + random() * 0.74;
    const mid = y + size * (0.71 + stretch * 0.74 + random() * 0.32);
    if (detailed) branches(foliage, x, z, mid, size, stretch, col, random);
    const close = detailed || nearby(x, z, 515);
    const hi = grove.vertex(x + radius * 0.23, mid + stretch * radius * 0.94, z, col, 1.07);
    const lo = grove.vertex(x, mid - radius * 0.64 * stretch, z, col, 0.33);
    const ring = (dy, r, light, shift) => {
      const row = [];
      for (let i = 0; i < 6; i++) {
        const a = ((i + shift) * Math.PI) / 3 + x * 5,
          rad = radius * r * (0.85 + 0.28 * random());
        row.push(
          grove.vertex(
            x + Math.cos(a) * rad,
            mid + radius * stretch * (dy + random() * 0.31),
            z + Math.sin(a) * rad,
            col,
            light * (0.73 + random() * 0.45),
          ),
        );
      }
      return row;
    };
    const low = ring(-0.4, 1, 0.74, 0),
      high = close ? ring(0.34, 0.85, 1.16, 0.5) : low;
    for (let i = 0, j = 5; i < 6; j = i++) {
      grove.indices.push(hi, high[i], high[j], lo, low[j], low[i]);
      if (close) grove.quad(low[j], high[j], high[i], low[i]);
    }
    if (detailed) {
      const trunk = size * 0.069;
      shaft(trim, x, z, y - 0.24 * m, mid, trunk, trunk * 0.39, 0x665244);
      for (let i = 0; i < 3; i++) {
        const a = i * 2.0944 + z;
        shaft(
          trim,
          x,
          z,
          y + (mid - y) * (0.42 + random() * 0.21),
          mid + size * 0.05,
          trunk * 0.52,
          trunk * 0.15,
          0x665244,
          Math.cos(a) * size * 0.57,
          Math.sin(a) * size * 0.57,
          3,
        );
      }
    } else if (close) {
      for (const [dx, dz] of [
        [0.17 * m, 0],
        [0, 0.17 * m],
      ]) {
        const pt = (s, h) => trim.vertex(x + s * dx, h, z + s * dz, 0x665244);
        trim.quad(pt(-1, y - 0.3 * m), pt(1, y - 0.3 * m), pt(0.43, mid), pt(-0.43, mid));
      }
    }
  }
  for (const [x, z] of terrain.streetLights || []) {
    const y = alt(x, z),
      h = y + 4.75 * m;
    const close = nearby(x, z, 215);
    const metal = 0x4d4943;
    shaft(trim, x, z, y - 0.12 * m, h, 0.097 * m, 0.064 * m, metal, 0, 0, close ? 6 : 3);
    shaft(lamps, x, z, h, h + 0.52 * m, 0.205 * m, 0.312 * m, 0xffcf88);
    shaft(trim, x, z, h + 0.514 * m, h + 0.75 * m, 0.379 * m, 0.004 * m, metal);
    if (close) {
      shaft(trim, x, z, y - 0.08 * m, y + 0.74 * m, 0.21 * m, 0.154 * m, metal);
      shaft(trim, x, z, h - 0.24 * m, h, 0.083 * m, 0.25 * m, metal);
    }
  }
  for (const part of [city, shops, timber, ends, roof, pitched, grove, foliage, trim, lamps])
    part.finish(parent);
  if (terrain.streetscape && network?.roads && widthOf)
    addKerbs(parent, terrain, network, stops, alt, widthOf, batch);
}

export async function addSites(parent, sites, alt) {
  const loader = new GLTFLoader().register(embeddedTextures);
  for (const {
    label,
    xz: [x, z],
    scale,
    yaw,
    bytes,
  } of sites) {
    const data = unpackGLB(bytes);
    const { scene } = await loader.parseAsync(data.buffer, '');
    scene.position.set(x, alt(x, z), z);
    scene.name = label;
    scene.scale.setScalar(scale);
    scene.rotation.y = yaw;
    parent.add(scene);
  }
}
