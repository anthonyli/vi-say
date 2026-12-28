// SPDX-License-Identifier: Apache-2.0
// Small seamless material swatches baked into the GLB. All maps for a surface
// share a parametrisation, so the window mask never drifts off its frame.
import * as T from 'three';

const fract = (s) => s - Math.floor(s);
const hash = (x, y) => {
  let a = Math.imul(x + 83, 0x85ebca6b) ^ Math.imul(y + 97, 0x27d4eb2d);
  a = Math.imul(a ^ (a >>> 15), 0x846ca68b);
  return ((a ^ (a >>> 16)) >>> 0) / 4294967296;
};
const byte = (n) => Math.max(0, Math.min(255, Math.round(n)));

function swatch(name, edge, paint, lights = false) {
  const color = new Uint8Array(edge * edge * 4);
  const normal = new Uint8Array(color.length);
  const rough = new Uint8Array(color.length);
  const glow = lights && new Uint8Array(color.length);
  const relief = new Float32Array(edge * edge);
  for (let y = 0; y < edge; y++) {
    for (let x = 0; x < edge; x++) {
      const i = y * edge + x;
      const [r, g, b, z, a, light = 0] = paint((x + 0.5) / edge, (y + 0.5) / edge, hash(x, y) - 0.5);
      color.set([byte(r), byte(g), byte(b), 255], i * 4);
      rough.set([255, byte(a), 0, 255], i * 4);
      if (lights) glow.set([byte(light), byte(0.82 * light), byte(0.55 * light), 255], i * 4);
      relief[i] = z;
    }
  }
  // Tangent-space normals, differentiating *through* the wrap seam.
  const height = (x, y) => relief[((y + edge) % edge) * edge + ((x + edge) % edge)];
  for (let y = 0; y < edge; y++) {
    for (let x = 0; x < edge; x++) {
      const a = height(x - 1, y) - height(x + 1, y),
        b = height(x, y - 1) - height(x, y + 1);
      const k = 127 / Math.hypot(1, a, b);
      normal.set([byte(128 + k * a), byte(128 + k * b), byte(128 + k), 255], (y * edge + x) * 4);
    }
  }
  function texture(bytes, kind, srgb) {
    // GLTFExporter reads normal maps through drawImage. Supply a real canvas
    // there and retain the same bytes for headless geometry inspection.
    let t;
    if (typeof document !== 'undefined') {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = edge;
      const pixels = new ImageData(new Uint8ClampedArray(bytes.buffer), edge, edge);
      canvas.getContext('2d').putImageData(pixels, 0, 0);
      t = new T.CanvasTexture(canvas);
      t.flipY = false;
    } else {
      t = new T.DataTexture(bytes, edge, edge);
    }
    t.name = name + ' ' + kind;
    if (srgb) t.colorSpace = T.SRGBColorSpace;
    t.wrapS = t.wrapT = T.RepeatWrapping;
    t.magFilter = T.LinearFilter;
    t.minFilter = T.LinearMipmapLinearFilter;
    t.generateMipmaps = t.needsUpdate = true;
    return t;
  }
  const packed = texture(rough, 'roughness');
  return {
    map: texture(color, 'albedo', true),
    normalMap: texture(normal, 'normals'),
    roughnessMap: packed,
    metalnessMap: packed,
    roughness: 1,
    ...(lights
      ? {
          emissive: new T.Color(1, 0.81, 0.58),
          emissiveIntensity: 0.01,
          emissiveMap: texture(glow, 'interiors', true),
        }
      : {}),
  };
}

// Four structural bays × four storeys. Dimensions are snapped by the mesh
// builder to complete bays per wall and complete storeys per building.
function facade(u, v, grain) {
  const col = Math.floor(u * 4),
    row = Math.floor(v * 4);
  const seed = hash(col, row),
    x = fract(u * 4),
    y = fract(v * 4);
  const s = Math.abs(x - 0.5),
    t = Math.abs(y - 0.48);
  const joints = Math.min(0.5 - s, 0.5 - Math.abs(y - 0.5));
  const side = Math.max(s - 0.292, t - 0.265);
  const course = Math.floor(36 * y);
  const brick = fract(12 * x + 0.5 * (course % 2));
  const joint = fract(36 * y) < 0.1 || brick < 0.038;
  const wall =
    233 +
    grain * 18 +
    (hash(Math.floor(12 * x), course) - 0.5) * 13 -
    (joint ? 13 : 0) -
    37 * Math.exp(-joints * 30) -
    35 * Math.exp(-Math.abs(side) * 20) -
    (s < 0.32 && y > 0.78 ? 42 * Math.exp(-22 * (y - 0.78)) : 0);
  if (s < 0.336 && y > 0.745 && y < 0.796) return [180, 177, 169, 1.3, 193];
  if (side > 0.024) return [wall + 3, wall + 2, wall, grain * 0.052 - (joint ? 0.055 : 0), 219];
  if (side > 0) return [153, 151, 146, 0.36, 191];
  if (side > -0.028) return [64, 69, 72, -0.48, 162];
  const cross = Math.abs(y - 0.38) < 0.012 || Math.abs(s - 0.093) < 0.011;
  if (cross) return [176, 179, 178, -0.7, 105];
  // Recessed glazing. The transom, curtain and cast shadow remain unlit.
  const curtain = s > 0.245 - seed * 0.088 && seed < 0.79;
  const shadow = y < 0.32 || x < 0.28;
  const light = seed > 0.62 && !shadow ? (curtain ? 105 : 194) + seed * 56 : 0;
  const g =
    (curtain ? 146 : 61 + seed * 35) +
    (y < 0.38 ? 23 : 0) -
    (shadow ? 36 : 0) +
    grain * 5 +
    7 * Math.sin(8 * x + 4 * y);
  return [g * 0.88, g * 1.04, g * 1.22, -1.65, curtain ? 149 : 62, light];
}

function clay(u, v, grain) {
  const rib = fract(u * 18),
    row = fract(v * 13);
  const roll = Math.pow(Math.max(0, Math.cos(rib * Math.PI * 2)), 0.58);
  const overlap = Math.min(1, row * 18);
  const tile = hash(Math.floor(u * 18), Math.floor(v * 13));
  const n = 192 + 42 * roll + (tile - 0.5) * 27 + grain * 15 - 70 * (1 - overlap) - 13 * (1 - row);
  return [n, n + 2, n + 4, roll * 0.95 + 0.65 * row * overlap + grain * 0.03, 185 - roll * 35 + grain * 18];
}
function cement(u, v, grain) {
  const a = fract(4 * u),
    b = fract(4 * v);
  const seam = Math.min(a, b, 1 - a, 1 - b);
  const rain = Math.cos(u * 2 * Math.PI) * Math.sin(v * 6 * Math.PI);
  const stain = Math.sin(Math.PI * 2 * u + 2 * Math.sin(v * 6 * Math.PI));
  const n =
    214 +
    grain * 29 +
    rain * 17 -
    55 * Math.exp(-seam * 46) -
    21 * Math.max(stain, 0) ** 6 +
    (hash(Math.floor(u * 4), Math.floor(v * 4)) - 0.5) * 14;
  return [n + 4, n + 2, n, grain * 0.084 - (seam < 0.014 ? 0.14 : 0), 213 + grain * 12];
}

// Narrow, timber-framed openings for smaller buildings. A separate map
// keeps the frame, panes, unlit shutters and joint lines in registration.
function timber(u, v, grain) {
  const col = Math.floor(4 * u),
    row = Math.floor(4 * v);
  const x = fract(4 * u),
    y = fract(4 * v);
  const s = Math.abs(x - 0.5);
  const edge = Math.max(s - 0.302, Math.abs(y - 0.48) - 0.275);
  const seed = hash(row + 16, col);
  const course = Math.floor(34 * y);
  const block = Math.floor(11 * x + 0.5 * (course % 2));
  const seam = fract(34 * y) < 0.1 || fract(11 * x + 0.5 * (course % 2)) < 0.06;
  if (edge > 0.041) {
    const wall =
      204 +
      24 * grain +
      28 * (hash(block, course) - 0.5) -
      (seam ? 24 : 0) -
      47 * Math.exp(-y * 13) -
      66 * Math.exp(-edge * 20) -
      26 * Math.exp(-(0.5 - s) * 25);
    return [wall + 2, wall + 1, wall, grain * 0.08 - (seam ? 0.1 : 0), 217];
  }
  if (y > 0.743 || y < 0.204) return [113, 102, 85, 0.64, 164];
  if (edge > 0 || s < 0.016 || Math.abs(s - 0.154) < 0.013 || Math.abs(y - 0.37) < 0.021)
    return [97 + grain * 34, 69 + grain * 29, 54 + grain * 26, 0.26, 155];
  if (seed < 0.18 || (s > 0.17 && seed < 0.36)) {
    const board = fract(25 * x) < 0.125;
    return board ? [53, 43, 38, -0.5, 182] : [125, 98, 77, -0.25, 165];
  }
  const shadow = y < 0.279 || x < 0.242;
  const g = (82 + seed * 41 + grain * 16) * (shadow ? 0.52 : 1);
  return [g * 0.81, g, g * 1.09, -1.41, 77, seed > 0.51 && !shadow ? 129 + 86 * seed : 0];
}

// Unbroken brickwork above the top storey. A separate repeat prevents
// the rectangular wall map from leaving half a window under a sloping roof.
function gable(u, v, grain) {
  const row = Math.floor(32 * v),
    course = 13 * u + (row % 2) * 0.5;
  const x = fract(course),
    y = fract(32 * v);
  const mortar = Math.min(3 * x, 3 * (1 - x), y, 1 - y) < 0.075;
  const frost = hash(Math.floor(course) % 13, row);
  const rain = Math.sin(12 * Math.PI * u + Math.sin(2 * Math.PI * v));
  const wall = 220 + (frost - 0.5) * 40 + grain * 21 - 11 * Math.max(0, rain) ** 6;
  const g = mortar ? 164 + grain * 24 : wall;
  return [g + 4, g + 2, g, grain * 0.061 - (mortar ? 0.31 : 0), mortar ? 231 : 207 + grain * 25];
}

export function streetSurfaces() {
  return {
    facade: swatch('Masonry', 512, facade, true),
    timber: swatch('Timber', 384, timber, true),
    tiles: swatch('Clay', 256, clay),
    terrace: swatch('Terrace', 256, cement),
    gable: swatch('Gable masonry', 384, gable),
  };
}

// A single storey of deeper ribbons of glazing for larger, newer footprints.
export function shopSurface() {
  function shop(u, v, grain) {
    const x = fract(u * 4),
      y = fract(v * 4),
      seed = hash(Math.floor(u * 4), Math.floor(v * 4));
    const stone = y < 0.118 || y > 0.876 || x < 0.045 || x > 0.955;
    const seam = fract(x * 5) < 0.017 || fract(y * 6) < 0.025;
    if (stone) {
      const k = (seam ? 145 : 225) + grain * 26 - (y > 0.876 ? 16 : 0);
      return [k, k, k + 6, 0.2 + (seam ? -0.12 : 0), 183];
    }
    if (
      Math.abs(x - 0.5) < 0.012 ||
      x < 0.067 ||
      x > 0.933 ||
      Math.abs(y - 0.31) < 0.014 ||
      y < 0.148 ||
      y > 0.851
    )
      return [87, 92, 91, 0.31, 113];
    let k = 105 + grain * 7 + 20 * Math.cos(u * 8 * Math.PI) - 59 * y + seed * 43;
    const blind = y < seed * 0.63;
    if (blind) k = 147 + grain * 13 - 42 * (fract(y * 51) < 0.25);
    if (y < 0.245 || x < 0.126) k *= 0.73;
    return [k * 0.78, k * 1.05, k * 1.22, -1.62, 63, seed > 0.74 ? (blind ? 104 : 224) : 0];
  }
  return swatch('Frontage', 512, shop, true);
}

export function pavementSurface(kerb = true) {
  return swatch('Paving', 256, (u, v, grain) => {
    const x = fract(u * 6),
      y = fract(v * 12);
    const seam = Math.min(x, y, 1 - x, 1 - y) < 0.041;
    const n =
      161 +
      grain * 28 +
      19 * (hash(Math.floor(u * 6), Math.floor(v * 12)) - 0.5) -
      (seam ? 38 : 0) -
      (kerb ? 52 * Math.exp(-u * 13) : 0);
    return [n + 6, n + 2, n - 5, grain * 0.048 - (seam ? 0.21 : 0), 217];
  });
}

export function roadSurface(main) {
  // Each ribbon advances in metres. A dash remains the same length through
  // short bends regardless of how many points the original centreline used.
  return swatch(main ? 'Avenue' : 'Lane', 512, (x, v, grain) => {
    const curb = Math.min(x, 1 - x);
    const seam = fract(v * 42) < 0.088;
    if (curb < 0.048) {
      const worn = hash(Math.floor(v * 42), Math.round(x));
      const k = (seam ? 129 : 177 + worn * 29) + grain * 30 - 30 * Math.exp(-curb * 67);
      return [k, k, k - 4, seam ? 0.23 : 0.42, 225];
    }
    const width = main ? 14 : 8;
    const dy = (v - (x > 0.5 ? 0.73 : 0.14)) * 27;
    if (curb < 0.048 + 0.34 / width && Math.abs(dy) < 0.39) {
      const slat = fract(10 * dy) < 0.52;
      return slat ? [82, 80, 76, 0.06, 144] : [39, 38, 36, -0.25, 196];
    }
    const d = Math.hypot((x - 0.354) * width, (v - 0.384) * 27);
    if (d < 0.37) {
      const rim = d > 0.334 || (d < 0.315 && d > 0.294);
      const diamond = fract((x + v) * 112) < 0.24 && fract((x - v) * 77) < 0.62;
      const k = (rim ? 40 : diamond ? 105 : 71) + grain * 9;
      return [k + 4, k, k - 2, rim ? -0.14 : 0.03, 128 + grain * 30];
    }
    const wander = 0.003 * Math.sin(4 * Math.PI * v);
    const tyre = Math.abs(fract((curb - 0.08 + wander) * (main ? 5 : 2.5)) - 0.5);
    const track = Math.exp(-((tyre - 0.224) ** 2) * 208);
    const lane =
      main && (Math.abs(x - 0.5) < 0.007 || (Math.abs(curb - 0.28) < 0.006 && fract(3 * v) < 0.52));
    if ((lane || (curb > 0.086 && curb < 0.096)) && grain > -0.414) {
      const k = 217 + grain * 45 - track * 29;
      return [
        k,
        Math.abs(x - 0.5) < 0.01 ? k * 0.78 : k,
        Math.abs(x - 0.5) < 0.01 ? k * 0.37 : k * 0.96,
        0.04,
        189,
      ];
    }
    const joint = Math.abs(v - 0.79 - 0.024 * x + 0.004 * Math.sin(43 * x)) < 0.003;
    const patch = x > 0.54 && x < 0.706 && v > 0.321 && v < 0.392;
    const k =
      118 +
      grain * 49 -
      track * 13 -
      Math.exp(-curb * 25) * 116 +
      Math.sin(2 * Math.PI * v + 16 * x) * 4 -
      (patch ? 13 : joint ? 26 : 0);
    return [
      k,
      k + 3,
      k + 6,
      grain * 0.19 - (joint ? 0.12 : 0),
      210 + grain * 26 - track * 29 - (patch ? 12 : 0),
    ];
  });
}

// Cutout leaves are applied to curved clusters attached to a solid crown.
// No camera-facing sprites are used for the trees.
export function leafSurface() {
  const edge = 256;
  const bytes = new Uint8ClampedArray(4 * edge * edge);
  function leaf(x, y, r, aspect, angle, color) {
    const a = Math.cos(angle),
      b = Math.sin(angle);
    for (let j = Math.max(0, Math.floor(y - r)); j <= Math.min(edge - 1, y + r); j++)
      for (let i = Math.max(0, Math.floor(x - r)); i <= Math.min(edge - 1, x + r); i++) {
        const u = ((i - x) * a + (j - y) * b) / r,
          v = ((j - y) * a - (i - x) * b) / (r * aspect);
        if (u * u + v * v > 0.98 - Math.abs(u) * 0.24) continue;
        const c = byte(color * (1 - v * 0.12 + u * 0.08));
        bytes.set([c, c, byte(c * 0.94), 255], 4 * (j * edge + i));
      }
  }
  // Separated sprays leave real gaps for sky and cast patterned shadows.
  for (let i = 0; i < 53; i++) {
    const roll = i * 2.39996,
      r = Math.sqrt(i / 53) * (70 + hash(i, 6) * 34);
    const x = 128 + Math.cos(roll) * r,
      y = 132 + Math.sin(roll) * r;
    const val = 158 + hash(i, 3) * 78 - (y - 128) * 0.27;
    if (r < 78) leaf(x, y, 13 + hash(i, 9) * 7, 0.72, roll, val * 0.83);
    for (let j = 0; j < 30; j++) {
      const a = j * 2.39996 + i,
        k = Math.sqrt(j) * 4.65;
      leaf(
        x + Math.cos(a) * k,
        y + Math.sin(a) * k,
        3.8 + hash(i, j) * 4,
        0.48,
        a + roll,
        val + hash(j, i) * 58 - 26,
      );
    }
  }
  const map = new T.DataTexture(new Uint8Array(bytes.buffer), edge, edge);
  map.minFilter = T.LinearMipmapLinearFilter;
  map.magFilter = T.LinearFilter;
  map.colorSpace = T.SRGBColorSpace;
  map.generateMipmaps = map.needsUpdate = true;
  return { map, alphaTest: 0.35, flatShading: false, roughness: 0.95 };
}
