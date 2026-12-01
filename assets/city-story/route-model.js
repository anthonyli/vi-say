import * as T from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { cityLights } from './relief-lights.js';
import { annotate, places } from './route-labels.js';
const { terrain: data, stops, attribution } = window.cityModel;
const network = window.cityModel.network;
const legs = window.cityModel.legs || [];
const textureUrl = window.cityTexture;

const W = 1280,
  H = 720,
  // The 2D overlay keeps 1280x720 coordinates while the picture itself is rendered at 1.5x.
  SCALE = 1.5;
const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(SCALE);
renderer.setSize(W, H);
const drawTerrain = cityLights(renderer, W * SCALE, H * SCALE);
renderer.setClearColor(0xc9d0ad);
renderer.toneMapping = T.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;
const scene = new T.Scene();
// Fog, clear colour and the ground skirt share one tone so the far edge of the model dissolves instead of showing a seam.
scene.fog = new T.FogExp2(0xc9d0ad, 0.00048);
const camera = new T.PerspectiveCamera(43, W / H, 0.7, 15000);
const { w, h, size, gw, gh } = data;
const tiles = 2 ** data.zoom;
// Remove isolated elevation spikes (bad DEM samples) before anything uses the grid: any cell more than
// 90 m away from the median of its 7x7 neighbourhood is replaced by that median. Real hills are smooth
// at this resolution, so they are untouched; a single bad cell would otherwise also drag the datum down.
{
  const R = 3,
    LIMIT = 90,
    src = Float32Array.from(data.dem),
    win = [];
  for (let pass = 0; pass < 2; pass++) {
    const before = Float32Array.from(src);
    let changed = 0;
    for (let r = 0; r < gh; r++)
      for (let c = 0; c < gw; c++) {
        win.length = 0;
        for (let dr = -R; dr <= R; dr++)
          for (let dc = -R; dc <= R; dc++)
            win.push(before[Math.max(0, Math.min(gh - 1, r + dr)) * gw + Math.max(0, Math.min(gw - 1, c + dc))]);
        win.sort((a, b) => a - b);
        const median = win[win.length >> 1];
        if (Math.abs(before[r * gw + c] - median) > LIMIT) {
          src[r * gw + c] = median;
          changed++;
        }
      }
    if (!changed) break;
  }
  data.dem = Array.from(src);
}
const datum = data.baseElevation ?? data.dem.reduce((lowest, h) => Math.min(lowest, h), Infinity);
const verticalScale = data.verticalScale ?? 0.115;
function alt(x, z) {
  const a = Math.max(0, Math.min(gw - 1.01, (x / w) * (gw - 1))),
    b = Math.max(0, Math.min(gh - 1.01, (z / h) * (gh - 1))),
    i = Math.floor(a) + Math.floor(b) * gw;
  const lo = T.MathUtils.lerp(data.dem[i], data.dem[i + 1], a % 1),
    hi = T.MathUtils.lerp(data.dem[i + gw], data.dem[i + gw + 1], a % 1);
  return (T.MathUtils.lerp(lo, hi, b % 1) - datum) * verticalScale;
}
function point(s) {
  const x = (((s.lon + 180) / 360) * tiles - data.x) * size,
    z = (((1 - Math.asinh(Math.tan((s.lat * Math.PI) / 180)) / Math.PI) * tiles) / 2 - data.y) * size;
  return new T.Vector3(x, alt(x, z) + 0.22, z);
}
const pts = stops.map(point);
const tex = new T.TextureLoader().load(textureUrl);
tex.colorSpace = T.SRGBColorSpace;
tex.anisotropy = 16;
const geom = new T.PlaneGeometry(w, h, gw - 1, gh - 1);
geom.rotateX(-Math.PI / 2);
geom.translate(w / 2, 0, h / 2);
const pos = geom.attributes.position;
// Let the terrain settle to ground level over its outer 6% so the model has no visible cliff or paper edge.
const edgeFade = (t) => T.MathUtils.smoothstep(Math.min(t, 1 - t), 0, 0.06);
for (let i = 0; i < pos.count; i++) {
  const rim = Math.min(edgeFade(pos.getX(i) / w), edgeFade(pos.getZ(i) / h));
  pos.setY(i, (data.dem[i] - datum) * verticalScale * rim);
}
geom.computeVertexNormals();
// Base map tiles come in flat, washed-out daylight tones; a light warm
// multiply tint keeps the real tile data but stops the wide establishing shot
// from reading as a grey photocopy.
// Soft edge: the outer ~7% of the tile fades to transparent over the ground skirt, so no hard border shows.
const fadeCanvas = document.createElement('canvas');
fadeCanvas.width = fadeCanvas.height = 128;
{
  const fctx = fadeCanvas.getContext('2d'),
    img = fctx.createImageData(128, 128);
  for (let y = 0; y < 128; y++)
    for (let x = 0; x < 128; x++) {
      const edge = Math.min(x, 127 - x, y, 127 - y) / 127,
        v = Math.round(255 * T.MathUtils.smoothstep(edge, 0.0, 0.07));
      img.data.set([v, v, v, 255], (y * 128 + x) * 4);
    }
  fctx.putImageData(img, 0, 0);
}
const terrainMesh = new T.Mesh(
  geom,
  new T.MeshStandardMaterial({
    map: tex,
    color: 0xfff0d9,
    roughness: 0.93,
    transparent: true,
    alphaMap: new T.CanvasTexture(fadeCanvas),
  }),
);
terrainMesh.name = 'City terrain and streets';
scene.add(terrainMesh);
// Ground skirt: same earthy tone as the base map, fading into fog, so the wide shots read as land rather than a floating tile.
const skirt = new T.Mesh(
  new T.PlaneGeometry(40000, 40000).rotateX(-Math.PI / 2),
  new T.MeshBasicMaterial({ color: 0xb9bf97 }),
);
skirt.position.set(w / 2, -0.05, h / 2);
skirt.name = 'Ground';
scene.add(skirt);
scene.add(new T.HemisphereLight(0xfff3df, 0x6d7a68, 1.2));
const light = new T.DirectionalLight(0xfff0d2, 2.05);
light.position.set(-300, 470, -230);
scene.add(light);
const vertices = [],
  colors = [],
  shade = new T.Color();
function tri(a, b, c, col) {
  vertices.push(...a, ...b, ...c);
  shade.set(col);
  for (let j = 0; j < 3; j++) colors.push(shade.r, shade.g, shade.b);
}
function inside([x, z], ring) {
  let contained = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [a, b] = ring[i],
      [c, f] = ring[j];
    if (b > z !== f > z && x < ((c - a) * (z - b)) / (f - b) + a) contained = !contained;
  }
  return contained;
}
// Deterministic per-footprint hash so each ordinary building gets a slightly
// different tone instead of every block sharing one flat, unvaried color.
function footprintSeed(poly) {
  let seed = 0;
  for (const [x, z] of poly) seed = seed * 31 + x * 7.13 + z * 11.7;
  return Math.abs(seed % 1000);
}
const tint = new T.Color();
function jitter(baseHex, seed, hueRange, lightRange) {
  tint.set(baseHex);
  const hsl = { h: 0, s: 0, l: 0 };
  tint.getHSL(hsl);
  const r1 = Math.abs(Math.sin(seed * 12.9898) * 43758.5453) % 1,
    r2 = Math.abs(Math.sin(seed * 78.233) * 12543.123) % 1;
  tint.setHSL(
    (hsl.h + (r1 - 0.5) * hueRange + 1) % 1,
    T.MathUtils.clamp(hsl.s + (r2 - 0.5) * 0.1, 0, 1),
    T.MathUtils.clamp(hsl.l + (r1 - 0.5) * lightRange, 0.1, 0.92),
  );
  return tint.getHex();
}
const centroids = [];
for (const [height, poly] of data.buildings) {
  const landmark = places.find((l) => inside(l.xz, poly));
  const p = poly;
  if (p.length < 3) continue;
  centroids.push([p.reduce((s, q) => s + q[0], 0) / p.length, p.reduce((s, q) => s + q[1], 0) / p.length]);
  const y = alt(...p[0]) + 0.1,
    top = y + Math.max(1.05, Math.min(12, height * 0.23));
  const floor = p.map(([x, z]) => [x, y - 0.5, z]),
    roof = p.map(([x, z]) => [x, top, z]);
  const seed = footprintSeed(p);
  const roofColor = landmark ? 0x3fc2bd : jitter(0xf1ead8, seed, 0.02, 0.07);
  for (const [a, b, c] of T.ShapeUtils.triangulateShape(
    p.map(([x, z]) => new T.Vector2(x, z)),
    [],
  ))
    tri(roof[a], roof[b], roof[c], roofColor);
  for (let a = 0; a < p.length; a++) {
    let b = (a + 1) % p.length,
      c = landmark
        ? 0x2f9d97
        : jitter(p[b][0] - p[a][0] > 0 ? 0xaab8a9 : 0x7f9690, seed + a, 0.025, 0.08);
    tri(floor[a], roof[a], roof[b], c);
    tri(floor[a], roof[b], floor[b], c);
  }
}
// Cast short directional contact shadows on the model terrain.
for (const [, poly] of data.buildings) {
  const ring = poly;
  if (ring.length < 3) continue;
  const roof = ring.map(([x, z]) => [x + 1.25, alt(x, z) + 0.12, z + 1.1]);
  for (const [a, b, c] of T.ShapeUtils.triangulateShape(
    ring.map(([x, z]) => new T.Vector2(x, z)),
    [],
  ))
    tri(roof[a], roof[b], roof[c], 0x72897c);
}
for (const [x, z] of data.trees) {
  const y = alt(x, z),
    radius = 0.52,
    height = 1.1;
  const base = Array.from({ length: 5 }, (_, j) => [
    x + radius * Math.cos(j * 1.2566),
    y + 0.25,
    z + radius * Math.sin(j * 1.2566),
  ]);
  for (let j = 0; j < 5; j++)
    tri(base[j], base[(j + 1) % 5], [x, y + height, z], j < 2 ? 0x678f77 : 0x547e6b);
}

// ---- Road ribbons laid on the terrain (1 model unit is roughly 15 m, so widths are exaggerated). ----
const ROAD_STYLE = {
  motorway: [2.2, 0x6f7773],
  trunk: [2.0, 0x777f7a],
  primary: [1.7, 0x808883],
  secondary: [1.4, 0x8a918c],
  tertiary: [1.15, 0x969c96],
  minor: [0.9, 0xa3a8a0],
  service: [0.7, 0xaaaea6],
};
function resample(path, spacing) {
  const out = [];
  for (let k = 1; k < path.length; k++) {
    const [x0, z0] = path[k - 1],
      [x1, z1] = path[k];
    const n = Math.max(1, Math.ceil(Math.hypot(x1 - x0, z1 - z0) / spacing));
    for (let j = k === 1 ? 0 : 1; j <= n; j++) out.push([x0 + ((x1 - x0) * j) / n, z0 + ((z1 - z0) * j) / n]);
  }
  return out;
}
const roadList = network?.roads ?? [];
{
  const position = [],
    color = [],
    paint = new T.Color();
  for (const road of roadList) {
    const style = ROAD_STYLE[road.cls];
    if (!style) continue;
    const [width, hex] = style;
    paint.set(hex);
    const line = resample(road.path, 6);
    if (line.length < 2) continue;
    const left = [],
      right = [];
    for (let k = 0; k < line.length; k++) {
      const a = line[Math.max(0, k - 1)],
        b = line[Math.min(line.length - 1, k + 1)];
      let dx = b[0] - a[0],
        dz = b[1] - a[1];
      const len = Math.hypot(dx, dz) || 1;
      dx /= len;
      dz /= len;
      const nx = (-dz * width) / 2,
        nz = (dx * width) / 2;
      left.push([line[k][0] + nx, line[k][1] + nz]);
      right.push([line[k][0] - nx, line[k][1] - nz]);
    }
    const lift = road.brunnel === 'bridge' ? 0.55 : 0.3;
    const vertex = ([x, z]) => [x, alt(x, z) + lift, z];
    for (let k = 0; k + 1 < line.length; k++) {
      if (line[k][0] < 0 || line[k][0] > w || line[k][1] < 0 || line[k][1] > h) continue;
      const quad = [vertex(left[k]), vertex(right[k]), vertex(left[k + 1]), vertex(right[k + 1])];
      for (const [a, b, c] of [
        [0, 1, 2],
        [1, 3, 2],
      ]) {
        position.push(...quad[a], ...quad[b], ...quad[c]);
        for (let j = 0; j < 3; j++) color.push(paint.r, paint.g, paint.b);
      }
    }
  }
  if (position.length) {
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.Float32BufferAttribute(position, 3));
    g.setAttribute('color', new T.Float32BufferAttribute(color, 3));
    g.setAttribute(
      'normal',
      new T.Float32BufferAttribute(
        Array.from({ length: position.length / 3 }, () => [0, 1, 0]).flat(),
        3,
      ),
    );
    const roads = new T.Mesh(
      g,
      new T.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.95,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
      }),
    );
    roads.name = 'Roads';
    scene.add(roads);
  }
}

// ---- Infill houses. OSM only maps a few hundred buildings here, so streets near the
// narrated stops get houses laid out along the real road lines (illustrative, see credit). ----
const HOUSE_ROADS = new Set(['primary', 'secondary', 'tertiary', 'minor', 'service']);
const URBAN_R = 200;
const MAX_HOUSES = 22000;
const rand = (() => {
  let s = 20261129;
  return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
})();
const stopDistance = (x, z) => pts.reduce((d, p) => Math.min(d, Math.hypot(p.x - x, p.z - z)), Infinity);
const urbanity = (x, z) => Math.max(0, 1 - stopDistance(x, z) / URBAN_R);
const CELL = 3;
const hashAdd = (map, x, z, extra) => {
  const key = Math.floor(x / CELL) + ',' + Math.floor(z / CELL);
  const item = extra === undefined ? [x, z] : [x, z, extra];
  const list = map.get(key);
  if (list) list.push(item);
  else map.set(key, [item]);
};
// Nearest stored sample within r, with its payload (used for road direction).
function hashNearest(map, x, z, r) {
  const cx = Math.floor(x / CELL),
    cz = Math.floor(z / CELL),
    span = Math.ceil(r / CELL);
  let best = null;
  for (let i = -span; i <= span; i++)
    for (let j = -span; j <= span; j++)
      for (const p of map.get(cx + i + ',' + (cz + j)) ?? []) {
        const d = Math.hypot(p[0] - x, p[1] - z);
        if (d < r && (!best || d < best.d)) best = { d, extra: p[2] };
      }
  return best;
}
function hashNear(map, x, z, r) {
  const cx = Math.floor(x / CELL),
    cz = Math.floor(z / CELL),
    span = Math.ceil(r / CELL);
  for (let i = -span; i <= span; i++)
    for (let j = -span; j <= span; j++)
      for (const p of map.get(cx + i + ',' + (cz + j)) ?? []) if (Math.hypot(p[0] - x, p[1] - z) < r) return true;
  return false;
}
const water = (network?.water ?? []).map((ring) => ({
  ring,
  x0: Math.min(...ring.map((p) => p[0])),
  x1: Math.max(...ring.map((p) => p[0])),
  z0: Math.min(...ring.map((p) => p[1])),
  z1: Math.max(...ring.map((p) => p[1])),
}));
const inWater = (x, z) =>
  water.some((b) => x >= b.x0 && x <= b.x1 && z >= b.z0 && z <= b.z1 && inside([x, z], b.ring));
const WALLS = [0xe8e0cf, 0xd9d3c2, 0xcfc7b4, 0xe3d7c1, 0xbfc6c0, 0xd8cfc0, 0xe9e4da];
const ROOFS = [0xa5614a, 0x8f5a4a, 0x6c7a80, 0x7d8a8e, 0x9c6a52];
const FLAT = [0xbdc2bb, 0xc8c9c0, 0xaab1ab];
function addHouse(cx, cz, width, depth, theta, height, gable) {
  const ux = Math.cos(theta),
    uz = Math.sin(theta),
    vx = -uz,
    vz = ux;
  const corner = (a, b) => [cx + ux * a * width + vx * b * depth, cz + uz * a * width + vz * b * depth];
  const xz = [corner(-0.5, -0.5), corner(0.5, -0.5), corner(0.5, 0.5), corner(-0.5, 0.5)];
  const ys = xz.map(([x, z]) => alt(x, z));
  const yb = Math.min(...ys) - 0.3,
    yt = Math.max(...ys) + height;
  const seed = Math.abs(cx * 7.13 + cz * 11.7) % 1000;
  const wall = jitter(WALLS[Math.floor(rand() * WALLS.length)], seed, 0.02, 0.06);
  const base = xz.map(([x, z]) => [x, yb, z]),
    top = xz.map(([x, z]) => [x, yt, z]);
  for (let a = 0; a < 4; a++) {
    const b = (a + 1) % 4,
      shadeColor = a % 2 ? wall : jitter(wall, seed + a, 0.0, -0.1);
    tri(base[a], top[a], top[b], shadeColor);
    tri(base[a], top[b], base[b], shadeColor);
  }
  if (gable) {
    const rise = Math.min(0.55, 0.22 + width * 0.18),
      roof = jitter(ROOFS[Math.floor(rand() * ROOFS.length)], seed, 0.02, 0.06);
    const ridge0 = [cx - ux * 0.5 * width, yt + rise, cz - uz * 0.5 * width],
      ridge1 = [cx + ux * 0.5 * width, yt + rise, cz + uz * 0.5 * width];
    tri(top[0], top[1], ridge1, roof);
    tri(top[0], ridge1, ridge0, roof);
    tri(top[2], top[3], ridge0, jitter(roof, seed, 0, -0.08));
    tri(top[2], ridge0, ridge1, jitter(roof, seed, 0, -0.08));
    tri(top[1], top[2], ridge1, wall);
    tri(top[3], top[0], ridge0, wall);
  } else {
    const roof = jitter(FLAT[Math.floor(rand() * FLAT.length)], seed, 0.02, 0.05);
    tri(top[0], top[1], top[2], roof);
    tri(top[0], top[2], top[3], roof);
  }
}
let houseCount = 0;
if (roadList.length) {
  const solid = new Map(),
    roadSamples = new Map(),
    placed = new Map();
  for (const [x, z] of centroids) hashAdd(solid, x, z);
  const lines = [];
  for (const road of roadList) {
    if (!ROAD_STYLE[road.cls]) continue;
    const line = resample(road.path, 1.4);
    if (!line.some(([x, z]) => stopDistance(x, z) < URBAN_R * 1.25)) continue;
    // Each road sample remembers its heading so infill houses can line up with the nearest street.
    for (let k = 0; k < line.length; k++) {
      const a = line[Math.max(0, k - 2)],
        b = line[Math.min(line.length - 1, k + 2)];
      hashAdd(roadSamples, line[k][0], line[k][1], Math.atan2(b[1] - a[1], b[0] - a[0]));
    }
    if (HOUSE_ROADS.has(road.cls)) lines.push([road.cls, line]);
  }
  for (const [cls, line] of lines) {
    let since = rand() * 2.7;
    const halfRoad = ROAD_STYLE[cls][0] / 2;
    for (let k = 1; k < line.length && houseCount < MAX_HOUSES; k++) {
      since += 1.4;
      if (since < 2.7) continue;
      since = 0;
      const [x, z] = line[k],
        p = urbanity(x, z);
      if (p <= 0) continue;
      const a = line[Math.max(0, k - 3)],
        b = line[Math.min(line.length - 1, k + 3)];
      let dx = b[0] - a[0],
        dz = b[1] - a[1];
      const len = Math.hypot(dx, dz);
      if (!len) continue;
      dx /= len;
      dz /= len;
      const theta = Math.atan2(dz, dx);
      for (const side of [-1, 1]) {
        if (rand() > 0.3 + 0.65 * p) continue;
        const width = 1 + rand() * 0.9,
          depth = 1.1 + rand() * 1.1,
          off = halfRoad + 0.5 + depth / 2;
        const cx = x - dz * off * side,
          cz = z + dx * off * side;
        if (cx < 2 || cx > w - 2 || cz < 2 || cz > h - 2) continue;
        if (inWater(cx, cz) || hashNear(solid, cx, cz, 2.0) || hashNear(roadSamples, cx, cz, 1.7)) continue;
        if (hashNear(placed, cx, cz, 1.9)) continue;
        hashAdd(placed, cx, cz);
        const height = (0.7 + rand() * rand() * 2.6) * (0.55 + 0.8 * p);
        addHouse(cx, cz, width, depth, theta, height, height < 1.3 && rand() < 0.65);
        houseCount++;
      }
    }
  }
  // Second pass: fill the blocks behind the street frontage. Candidates sit on a jittered grid around each stop,
  // keep 2.6-18 units from the nearest road (so open fields stay open), and face the nearest street.
  const MAX_INFILL = 16000,
    STEP = 3.4;
  let infill = 0;
  for (const stop of pts) {
    for (let gx = -URBAN_R; gx <= URBAN_R && infill < MAX_INFILL; gx += STEP)
      for (let gz = -URBAN_R; gz <= URBAN_R && infill < MAX_INFILL; gz += STEP) {
        const cx = stop.x + gx + (rand() - 0.5) * 1.6,
          cz = stop.z + gz + (rand() - 0.5) * 1.6;
        if (cx < 2 || cx > w - 2 || cz < 2 || cz > h - 2) continue;
        const p = urbanity(cx, cz);
        if (p <= 0 || rand() > 0.18 + 0.55 * p) continue;
        const street = hashNearest(roadSamples, cx, cz, 18);
        if (!street || street.d < 2.6) continue;
        if (inWater(cx, cz) || hashNear(solid, cx, cz, 2.0) || hashNear(placed, cx, cz, 2.2)) continue;
        hashAdd(placed, cx, cz);
        const width = 0.9 + rand() * 0.9,
          depth = 1 + rand() * 1.0,
          height = (0.7 + rand() * rand() * 2.4) * (0.55 + 0.8 * p);
        addHouse(cx, cz, width, depth, street.extra, height, height < 1.3 && rand() < 0.65);
        houseCount++;
        infill++;
      }
  }
}
const blocks = new T.BufferGeometry();
blocks.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
blocks.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
// Flat per-triangle normals (vertices aren't shared) so lighting actually
// shades each building face instead of the old unlit, flat-color look.
blocks.computeVertexNormals();
const blockMesh = new T.Mesh(
  blocks,
  new T.MeshStandardMaterial({ vertexColors: true, side: T.DoubleSide, roughness: 0.85, metalness: 0.03 }),
);
blockMesh.name = 'Buildings and vegetation';
scene.add(blockMesh);
window.houseCount = houseCount;

const canvas = document.createElement('canvas');
canvas.width = W * SCALE;
canvas.height = H * SCALE;
const ctx = canvas.getContext('2d');
ctx.setTransform(SCALE, 0, 0, SCALE, 0, 0);
function project(pt) {
  let p = pt.clone().project(camera);
  return [((1 + p.x) * W) / 2, ((1 - p.y) * H) / 2, p.z];
}
const clamp01 = (t) => Math.max(0, Math.min(1, t));
const smoother = (t) => {
  t = clamp01(t);
  return t * t * t * (t * (t * 6 - 15) + 10);
};
const lerp = T.MathUtils.lerp;
const lerpAngle = (a, b, t) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * t;
window.ready = () => tex.image?.naturalWidth > 0;

const ground = (x, z, delta = 0) => new T.Vector3(x, alt(x, z) + delta, z);
const bounds = new T.Box3().setFromPoints(pts),
  center = bounds.getCenter(new T.Vector3());
const overviewRange =
  Math.max(
    ...stops.map((s) => s.range),
    bounds.max.x - bounds.min.x,
    (bounds.max.z - bounds.min.z) * 1.72,
  ) * 1.12;
function aim(focus, radius, bearing, tilt, shift) {
  // At very large radius (the opening wide shot) 0.2/radius alone drops
  // toward zero, leaving almost no fog to hide the terrain plane's far
  // edge. Flooring it keeps that edge fading into the background.
  scene.fog.density = Math.max(0.00016, Math.min(0.00048, 0.2 / radius));
  camera.setViewOffset(W, H, W * shift, 0, W, H);
  camera.position
    .copy(focus)
    .add(
      new T.Vector3(
        radius * Math.sin(bearing) * Math.cos(tilt),
        radius * Math.sin(tilt),
        radius * Math.cos(bearing) * Math.cos(tilt),
      ),
    );
  camera.lookAt(focus);
  camera.updateMatrixWorld();
  drawTerrain(scene, camera);
  ctx.drawImage(renderer.domElement, 0, 0, W, H);
}

// ---- Walking along the real roads between stops. ----
const legCache = new Map();
function legGeometry(i) {
  if (legCache.has(i)) return legCache.get(i);
  const a = pts[i - 1],
    b = pts[i];
  const raw = legs[i]?.length > 1 ? legs[i] : [[a.x, a.z], [b.x, b.z]];
  const dense = resample(raw, 2.5);
  const n = dense.length;
  // Light moving average rounds off sharp corners; the ends stay pinned to the stops.
  const path = dense.map((p, k) => {
    const r = Math.min(10, k, n - 1 - k);
    if (!r) return p;
    let x = 0,
      z = 0;
    for (let j = k - r; j <= k + r; j++) {
      x += dense[j][0];
      z += dense[j][1];
    }
    return [x / (2 * r + 1), z / (2 * r + 1)];
  });
  const cum = [0];
  for (let k = 1; k < n; k++)
    cum.push(cum[k - 1] + Math.hypot(path[k][0] - path[k - 1][0], path[k][1] - path[k - 1][1]));
  const geometry = { path, cum, length: cum[n - 1] };
  legCache.set(i, geometry);
  return geometry;
}
function pointAt(g, s) {
  const target = clamp01(s) * g.length;
  let lo = 0,
    hi = g.cum.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (g.cum[mid] <= target) lo = mid;
    else hi = mid;
  }
  const span = g.cum[hi] - g.cum[lo] || 1,
    t = (target - g.cum[lo]) / span;
  return [
    g.path[lo][0] + (g.path[hi][0] - g.path[lo][0]) * t,
    g.path[lo][1] + (g.path[hi][1] - g.path[lo][1]) * t,
  ];
}
function heading(g, s) {
  const reach = T.MathUtils.clamp(g.length * 0.04, 25, 140) / (g.length || 1);
  const a = pointAt(g, s - reach),
    b = pointAt(g, s + reach);
  const dx = b[0] - a[0],
    dz = b[1] - a[1];
  return Math.hypot(dx, dz) < 1e-6 ? 0.46 : Math.atan2(-dx, -dz);
}
function trail(i, f) {
  const g = legGeometry(i),
    target = clamp01(f) * g.length,
    out = [];
  for (let k = 0; k < g.path.length && g.cum[k] <= target; k++) out.push(g.path[k]);
  if (f < 1 && out.length) out.push(pointAt(g, f));
  return out;
}
// C1-continuous interpolation through keyframes, so camera distance never stalls between keys.
function hermite(keys, p) {
  let k = 0;
  while (k < keys.length - 2 && p > keys[k + 1][0]) k++;
  const [x0, y0] = keys[k],
    [x1, y1] = keys[k + 1];
  const slope = (j) =>
    j <= 0 || j >= keys.length - 1 ? 0 : (keys[j + 1][1] - keys[j - 1][1]) / (keys[j + 1][0] - keys[j - 1][0]);
  const span = x1 - x0,
    t = clamp01((p - x0) / span),
    t2 = t * t,
    t3 = t2 * t;
  return (
    (2 * t3 - 3 * t2 + 1) * y0 +
    (t3 - 2 * t2 + t) * span * slope(k) +
    (-2 * t3 + 3 * t2) * y1 +
    (t3 - t2) * span * slope(k + 1)
  );
}

function renderShot(index, progress) {
  const s = stops[index];
  if (index === 0) {
    const wide = progress <= 0.53;
    const u = smoother(Math.max(0, (progress - 0.53) / 0.47));
    const focus = center.clone().lerp(pts[0], u);
    const radius = Math.exp(lerp(Math.log(overviewRange), Math.log(s.range), u));
    aim(focus, radius, 0.46 * u, 1.03 - 0.34 * u, 0.25 * u);
    annotate(ctx, project, ground, stops, pts, 0, wide ? 'wide' : u > 0.96 ? 'near' : 'flight', radius, u, null, trail);
    return canvas;
  }
  // After the previous stop is told: pull back to frame the city, then follow the road to the next stop.
  const g = legGeometry(index);
  const prevRange = stops[index - 1].range;
  const panorama = T.MathUtils.clamp(460 + g.length * 0.25, 520, 1000);
  const chase = T.MathUtils.clamp(70 + g.length * 0.2, 150, 520);
  const along = smoother((progress - 0.22) / 0.68);
  const [fx, fz] = pointAt(g, along);
  const focus = ground(fx, fz, 0.22);
  const radius = Math.max(
    60,
    Math.exp(
      hermite(
        [
          [0, Math.log(prevRange)],
          [0.26, Math.log(panorama)],
          [0.62, Math.log(chase)],
          [1, Math.log(s.range)],
        ],
        progress,
      ),
    ),
  );
  const tilt = hermite(
    [
      [0, 0.69],
      [0.26, 0.88],
      [0.62, 0.64],
      [1, 0.69],
    ],
    progress,
  );
  const follow = smoother(Math.min(along, 1 - along) / 0.2);
  const bearing = lerpAngle(0.46, heading(g, along), follow);
  aim(focus, radius, bearing, tilt, 0.25);
  const start = progress < 0.08;
  annotate(
    ctx,
    project,
    ground,
    stops,
    pts,
    start ? index - 1 : index,
    start || progress > 0.94 ? 'near' : 'flight',
    radius,
    start ? 1 : along,
    null,
    trail,
  );
  return canvas;
}
window.cityshot = (index, progress) => {
  renderShot(index, progress);
  return canvas.toDataURL('image/jpeg', 0.94).split(',')[1];
};
window.tourShot = (index, progress) => renderShot(index, progress);
const focusOf = (index) => {
  const landmark = index < -1 ? places[-index - 2] : null;
  const origin = landmark ? ground(...landmark.xz, 0.22) : index < 0 ? center : pts[index];
  return { x: origin.x, z: origin.z };
};
window.focusOf = focusOf;
// Free camera: absolute focus so the page can tween smoothly between any two views.
window.panoramaAt = (fx, fz, bearing, tilt, range, active = stops.length - 1, wide = false) => {
  const target = ground(Math.max(0, Math.min(w, fx)), Math.max(0, Math.min(h, fz)), 0.22);
  aim(target, range || overviewRange, bearing, tilt, 0);
  window.mapHits = [];
  annotate(
    ctx,
    project,
    ground,
    stops,
    pts,
    active < 0 ? stops.length - 1 : active,
    wide ? 'wide' : 'free',
    range || overviewRange,
    1,
    window.mapHits,
    trail,
  );
  return canvas;
};
window.panorama = (index, bearing, tilt, range, panX = 0, panZ = 0) => {
  const o = focusOf(index);
  return window.panoramaAt(
    o.x + panX,
    o.z + panZ,
    bearing,
    tilt,
    range,
    index < 0 ? stops.length - 1 : index,
    index === -1 && range > 500,
  );
};
window.viewInfo = { overviewRange, stops, landmarks: places.map((l) => l.name), houses: houseCount };
window.exportCity = async () => {
  const content = new T.Group();
  for (const item of scene.children)
    if (item.isMesh && item.name !== 'Ground') {
      let mesh = item.clone();
      mesh.name = item.name || 'City model';
      content.add(mesh);
    }
  const ptsGroup = new T.Group();
  ptsGroup.name = 'Narrated itinerary';
  stops.forEach((s, i) => {
    const pin = new T.Object3D();
    pin.name = s.label;
    pin.position.copy(pts[i]);
    pin.userData = { longitude: s.lon, latitude: s.lat };
    ptsGroup.add(pin);
  });
  content.add(ptsGroup);
  content.userData = {
    attribution,
    note: 'Building heights and local terrain relief are illustrative; infill houses along mapped streets are illustrative.',
  };
  const file = await new GLTFExporter().parseAsync(content, { binary: true });
  return await new Promise((resolve) => {
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result.split(',')[1]);
    fr.readAsDataURL(new Blob([file]));
  });
};
