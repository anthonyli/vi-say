// SPDX-License-Identifier: Apache-2.0
// Albers equal-area conic, east/up/south. One world unit is a degree on the sphere.
const rad = Math.PI / 180;
const n = (Math.sin(25 * rad) + Math.sin(47 * rad)) / 2;
const C = Math.cos(25 * rad) ** 2 + 2 * n * Math.sin(25 * rad);
const rho = (lat) => Math.sqrt(C - 2 * n * Math.sin(lat * rad)) / (n * rad);
const origin = rho(35);
export function project(lon, lat, elevation = 0) {
  const r = rho(lat),
    t = n * (lon - 105) * rad;
  return [r * Math.sin(t), elevation, r * Math.cos(t) - origin];
}

export function smooth(t) {
  const u = Math.max(0, Math.min(1, t));
  return u * u * (3 - 2 * u);
}
export const mix = (a, b, t) => a + (b - a) * t;

// Circular segment in a 1280 x 720 frame. Keep the chord and crown coincident with
// the first detail shot even for northbound legs or unequal endpoint elevations.
export const arch = { half: 540, crown: 232, base: 460 };
const height = arch.base - arch.crown;
const radius = (height * height + arch.half ** 2) / (2 * height);
export function sag(t) {
  return Math.sqrt(radius ** 2 - ((2 * t - 1) * arch.half) ** 2) - (radius - height);
}

export function framing(start, dest, p, depart) {
  const dx = dest[0] - start[0],
    dy = dest[1] - start[1],
    dz = dest[2] - start[2];
  const length = Math.hypot(dx, dz);
  const wide = 72.9 - p * 2.55;
  const flight = smooth((p - depart) / 0.17);
  const zoom = length < 0.001 ? 0 : smooth((p - depart - 0.12) / (0.835 - depart));
  const elevation = mix(0.565, 0.664, zoom);
  const slope = Math.sqrt(1 - elevation ** 2);
  const tilt = Math.asin(Math.max(-0.99, Math.min(0.99, (slope * dy) / (elevation * (length || 1)))));
  const turn = Math.atan2(-dz, dx) + tilt;
  const yaw = mix(-0.029 * p, turn, zoom);
  const span = (Math.max(0.001, length * Math.cos(tilt)) * 640) / arch.half;
  const width = wide ** (1 - zoom) * span ** zoom;
  const travel = Math.abs(wide - span) < 0.0001 ? zoom : (wide - width) / (wide - span);
  const center = [-7.4 + 0.81 * p, 0, 12.2 - 0.08 * p].map((v, i) =>
    mix(v, (start[i] + dest[i]) / 2 + (i === 1 ? ((arch.base - 360) * span) / (1280 * slope) : 0), travel),
  );
  const axis = [Math.sin(yaw) * slope, elevation, Math.cos(yaw) * slope];
  return { center, axis, width, zoom, flight, slope, span };
}

// Check the actual rendered pixels before labelling the shot. Sample the two
// sides of the expected edge, allowing for antialiasing and a narrow rim.
export function arcCoverage({ data, width, height }, guide) {
  const [half, top, base] = guide === 'flight' ? [arch.half, arch.crown, arch.base] : guide;
  const h = base - top,
    r = (half * half + h * h) / (2 * h);
  const index = (x, y) => (Math.round((y * height) / 720) * width + Math.round((x * width) / 1280)) * 4;
  let hits = 0;
  for (let i = -40; i <= 40; i++) {
    const x = (half * i) / 41,
      y = top + r - Math.sqrt(r * r - x * x);
    for (let d = -4; d <= 4; d++) {
      const a = index(640 + x, y + d - 1.5),
        b = index(640 + x, y + d + 1.5);
      const contrast = Math.max(...[0, 1, 2].map((c) => Math.abs(data[a + c] - data[b + c])));
      if (contrast >= 22) {
        hits++;
        break;
      }
    }
  }
  return hits / 81;
}
