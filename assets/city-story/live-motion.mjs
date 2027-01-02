// SPDX-License-Identifier: Apache-2.0
/** Sample deterministic, closed 3D tracks. All angles are radians about the +Y axis.
 * Each actor owns two vec4s (8 floats). Actor 0 is static and must bypass the transform.
 * First vec4 = destination XYZ and delta yaw. Second = source XYZ and optional packed slope.
 * If present, the slope is (dY/dX, dY/dZ) in world space, quantized to 1/4096.
 * A negative seek or an exact wrap needs no stored playback state.
 */
export function sampleTraffic(data, time, out) {
  if (!Number.isFinite(time)) throw new RangeError('time must be finite');
  if (out.length < (data.maxId + 1) * 8) throw new RangeError('traffic output is too small');
  out.fill(0, 0, 8);
  for (const actor of data.actors) {
    const path = data.paths[actor.path];
    const keys = path.knots;
    const u = ((time + actor.offset) % path.duration + path.duration) % path.duration;
    let lo = 0, hi = keys.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >>> 1;
      if (keys[mid][0] <= u) lo = mid;
      else hi = mid;
    }
    const p = keys[lo], q = keys[hi];
    const a = (u - p[0]) / (q[0] - p[0]);
    const index = 8 * actor.id;
    out[index] = p[1] + a * (q[1] - p[1]);
    out[index + 1] = p[2] + a * (q[2] - p[2]);
    out[index + 2] = p[3] + a * (q[3] - p[3]);
    out[index + 3] = p[4] + a * (q[4] - p[4]) - actor.yaw;
    out[index + 4] = actor.origin[0];
    out[index + 5] = actor.origin[1];
    out[index + 6] = actor.origin[2];
    const sx = p[5] + a * (q[5] - p[5]);
    const sz = p[6] + a * (q[6] - p[6]);
    out[index + 7] = (sx || sz) ? (1024 + Math.round(4096 * sx))
      + 2048 * (1024 + Math.round(4096 * sz)) : 0;
  }
  return out;
}

// Ease an orbit camera from one local vantage point to the next. Interpolate
// distance geometrically and select the shortest yaw, even across north.
export function landingPose(view, from, to, p) {
  if (!from || !to) return view;
  const q = Math.max(0,Math.min(1,p));
  const edge = q<.5 ? from : to;
  const a = Math.min(1, Math.min(q,1-q)/.37);
  const t = a*a*(3-2*a);
  if(t===0) return [...edge];
  if(t===1) return view;
  const result=view.map((v,i)=>edge[i]+t*(v-edge[i]));
  const delta=view[3]-edge[3];
  result[3]=edge[3]+Math.atan2(Math.sin(delta), Math.cos(delta))*t;
  result[5]=Math.exp((1-t)*Math.log(edge[5])+t*Math.log(view[5]));
  return result;
}
