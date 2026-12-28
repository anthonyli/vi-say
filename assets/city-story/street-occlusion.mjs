// SPDX-License-Identifier: Apache-2.0
// Estimate how much of a facade's sky is masked by the local skyline.
// Horizontal rays sample equal intervals in sin(azimuth), so the middle
// directions have more weight. Only indirect light uses this factor.
const directions = Array.from({ length: 7 }, (_, i) => {
  const x = (2 * i + 1) / 7 - 1;
  return [x, Math.sqrt(1 - x * x)];
});

export function streetSky(buildings, metresPerUnit, alt) {
  const reach = 32 / metresPerUnit;
  const bucket = (n) => Math.floor(n / reach);
  const cells = new Map();
  for (const [height, outline, holes = []] of buildings) {
    if (!Number.isFinite(height) || height <= 0 || outline.length < 3) continue;
    const roof = alt(...outline[0]) + height / metresPerUnit;
    for (const ring of [outline, ...holes]) {
      for (let i = 0; i < ring.length; i++) {
        const [x, z] = ring[i],
          [u, v] = ring[(i + 1) % ring.length];
        if (x === u && z === v) continue;
        const segment = { x, z, sx: u - x, sz: v - z, roof };
        const a = bucket(Math.min(x, u)),
          b = bucket(Math.max(x, u));
        const c = bucket(Math.min(z, v)),
          d = bucket(Math.max(z, v));
        // Walk long diagonals in short steps rather than storing every
        // bucket inside their bounding box.
        const steps = Math.max(1, b - a, d - c);
        let left = bucket(x),
          top = bucket(z);
        for (let j = 1; j <= steps; j++) {
          const right = bucket(x + ((u - x) * j) / steps);
          const bottom = bucket(z + ((v - z) * j) / steps);
          for (let k = Math.min(left, right); k <= Math.max(left, right); k++) {
            for (let l = Math.min(top, bottom); l <= Math.max(top, bottom); l++) {
              const key = k + ',' + l;
              if (!cells.has(key)) cells.set(key, new Set());
              cells.get(key).add(segment);
            }
          }
          left = right;
          top = bottom;
        }
      }
    }
  }

  let previous = '',
    edges;
  return function visibility(x, z, nx, nz, heights) {
    const a = bucket(x),
      b = bucket(z),
      key = a + ',' + b;
    if (previous !== key) {
      previous = key;
      const local = new Set();
      for (let j = a - 1; j <= a + 1; j++) {
        for (let k = b - 1; k <= b + 1; k++) {
          for (const segment of cells.get(j + ',' + k) || []) local.add(segment);
        }
      }
      edges = Array.from(local);
    }
    const sum = heights.map(() => 0),
      highest = heights.map(() => 0);
    for (const [s, c] of directions) {
      const dx = nx * c - nz * s,
        dz = nz * c + nx * s;
      highest.fill(0);
      for (const { x: u, z: v, sx, sz, roof } of edges) {
        if (roof <= heights[0]) continue;
        const det = dx * sz - dz * sx;
        if (Math.abs(det) < 1e-10) continue;
        const qx = u - x,
          qz = v - z;
        const t = (qx * sz - qz * sx) / det;
        if (t <= 0.04 / metresPerUnit || t >= reach) continue;
        const k = (qx * dz - qz * dx) / det;
        if (k < 0 || k > 1) continue;
        for (let j = 0; j < heights.length; j++) {
          const h = Math.max(0, roof - heights[j]);
          // The horizon at the top edge is what matters, not how many
          // buildings are behind it. Fade at the edge of the local sample.
          highest[j] = Math.max(highest[j], (h / Math.sqrt(t * t + h * h)) * (1 - (t / reach) ** 2));
        }
      }
      for (let j = 0; j < heights.length; j++) sum[j] += highest[j];
    }
    return sum.map((blocked) => 1 - (0.83 * blocked) / directions.length);
  };
}
