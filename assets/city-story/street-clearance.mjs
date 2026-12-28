// SPDX-License-Identifier: Apache-2.0
// Metres on the horizontal XZ plane. Constant speed and fixed yaw only.
// Test continuous motion, including a crossing between two sampled frames.

// In the coordinate frame of a rectangular obstacle, each signed distance
// to an edge is linear. Split at the crossings. The squared point-to-box
// distance is a quadratic (or a constant) within each interval.
function nearest(x, z, vx, vz, w, d, duration) {
  const times = [0, duration];
  for (const [p, v, extent] of [
    [x, vx, w],
    [z, vz, d],
  ]) {
    if (!v) continue;
    for (const boundary of [-extent, extent]) {
      const t = (boundary - p) / v;
      if (t > 0 && t < duration) times.push(t);
    }
  }
  times.sort((a, b) => a - b);
  const outside = (a, half) => a - Math.max(-half, Math.min(a, half));
  let best = { metres: Infinity };
  function consider(t) {
    const metres = Math.hypot(outside(x + vx * t, w), outside(z + vz * t, d));
    if (metres < best.metres) best = { metres, seconds: t };
  }
  for (let i = 1; i < times.length; i++) {
    const a = times[i - 1],
      b = times[i],
      m = (a + b) / 2;
    consider(a);
    const dx = outside(x + vx * m, w),
      dz = outside(z + vz * m, d);
    const speed2 = (dx ? vx * vx : 0) + (dz ? vz * vz : 0);
    if (speed2) {
      const t = m - (vx * dx + vz * dz) / speed2;
      if (t > a && t < b) consider(t);
    }
  }
  consider(duration);
  return best;
}

// name, x, z, yaw (radians); walkers also have speed in m/s along local +Z.
// Fixtures use full world dimensions before rotation. The result contains
// distances to axes/footprints, not limb contacts. Pick margins in the project.
export function streetClearances({ people, fixtures = [], duration }) {
  if (!Array.isArray(people) || !Array.isArray(fixtures) || !Number.isFinite(duration) || duration < 0)
    throw Error('请提供街上人员、物件和有效时长');
  const names = new Set();
  function validate({ name, x, z, yaw = 0 }) {
    if (typeof name !== 'string' || !name.trim() || names.has(name) || ![x, z, yaw].every(Number.isFinite))
      throw Error('请核对街面坐标、朝向和唯一名称');
    names.add(name);
  }
  const paths = people.map((p) => {
    validate(p);
    const { speed = 0, yaw = 0 } = p;
    if (!Number.isFinite(speed)) throw Error('请核对行人速度');
    return { ...p, vx: Math.sin(yaw) * speed, vz: Math.cos(yaw) * speed };
  });
  for (const item of fixtures) {
    validate(item);
    if (![item.width, item.depth].every((v) => Number.isFinite(v) && v > 0))
      throw Error('街面物件需要正的宽度与进深');
  }
  const rows = [];
  for (let i = 0; i < paths.length; i++) {
    const a = paths[i];
    for (const b of paths.slice(i + 1)) {
      rows.push({
        person: a.name,
        other: b.name,
        kind: 'person',
        ...nearest(a.x - b.x, a.z - b.z, a.vx - b.vx, a.vz - b.vz, 0, 0, duration),
      });
    }
    for (const b of fixtures) {
      const yaw = b.yaw ?? 0,
        c = Math.cos(yaw),
        s = Math.sin(yaw);
      const x = a.x - b.x,
        z = a.z - b.z;
      rows.push({
        person: a.name,
        other: b.name,
        kind: 'fixture',
        ...nearest(
          c * x - s * z,
          s * x + c * z,
          c * a.vx - s * a.vz,
          s * a.vx + c * a.vz,
          b.width / 2,
          b.depth / 2,
          duration,
        ),
      });
    }
  }
  return rows.sort((a, b) => a.metres - b.metres);
}
