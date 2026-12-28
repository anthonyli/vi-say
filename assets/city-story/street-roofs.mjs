// SPDX-License-Identifier: Apache-2.0
// Low street wings follow actual edges of a complex footprint. Reject the
// entire rectangular roof if it crosses a boundary or encloses a light well.
export function roofWings(rings, metre) {
  const out = [];
  const sides = rings[0].map((a,i) => {
    const b = rings[0][(i+1)%rings[0].length];
    return {a, b, span: Math.hypot(b[0]-a[0],b[1]-a[1])/metre};
  });
  function overlaps(poly, other) {
    return [poly,other].every(points => points.slice(0,2).every((p,i) => {
      const q = points[i+1], dx = p[0]-q[0], dz = p[1]-q[1];
      const axis = ([x,z]) => x*dx+z*dz;
      const a = poly.map(axis), b = other.map(axis);
      return Math.max(...a) > Math.min(...b) && Math.max(...b) > Math.min(...a);
    }));
  }
  for (const {a,b,span} of sides.sort((l,r) => r.span-l.span)) {
    if (span < 8 || out.length >= 10) break;
    const u = (b[0]-a[0])/span, v = (b[1]-a[1])/span;
    const point = (x,z) => [a[0]+u*x-v*z,a[1]+v*x+u*z];
    const local = ([x,z]) => [((x-a[0])*u+(z-a[1])*v)/metre**2,((z-a[1])*u-(x-a[0])*v)/metre**2];
    const polys = rings.map(r => r.map(local));
    const n = Math.max(1,Math.round(span/20));
    for (let j=0;j<n && out.length<10;j++) {
      const lo = j*span/n+.38, hi=(j+1)*span/n-.38;
      // The anchor is an exterior edge of a positively wound polygon.
      // Test from just inside it through the back eave with segment clipping.
      for (const width of [12,8,5]) {
        const hits = ([x,z],[xx,zz]) => {
          let t=0, end=1;
          for (const [p,d,min,max] of [[x,xx-x,lo,hi],[z,zz-z,.001,width+.3]]) {
            if (Math.abs(d)<1e-8) {
              if (p<min || p>max) return false;
            } else {
              const f=(min-p)/d,g=(max-p)/d;
              t=Math.max(t,Math.min(f,g)); end=Math.min(end,Math.max(f,g));
            }
          }
          return t<=end;
        };
        if (polys.some(r => r.some((p,i) => hits(p,r[(i+1)%r.length])))) continue;
        const corners = [point(lo,.22),point(hi,.22),point(hi,width),point(lo,width)];
        if (out.some(w => overlaps(corners,w.corners))) continue;
        const inset = Math.min(.27*(hi-lo),width*.39);
        const z = (width+.22)/2;
        out.push({corners, peaks:[point(lo+inset,z),point(hi-inset,z)], rise:width*.196*metre});
        break;
      }
    }
  }
  return out;
}

export function hipTiles(tiles, wings, colour, top, metre) {
  for (const {corners,peaks,rise} of wings) {
    for (let i=0;i<4;i++) {
      const [x,z]=corners[i], [u,v]=corners[(i+1)%4];
      const length = Math.hypot(u-x,v-z);
      const face = [[x,z],[u,v],peaks[[1,1,0,0][i]]];
      if (i%2===0) face.push(peaks[i/2]);
      const ids=face.map(([a,b],k) => {
        const along = ((a-x)*(u-x)+(b-z)*(v-z))/length;
        const run = ((b-z)*(u-x)-(a-x)*(v-z))/length;
        const h = k<2?0:rise;
        return tiles.vertex(a,top+.06*metre+h,b,colour,h?1.12:.78,along/(4.212*metre),Math.hypot(run,h)/(3.9*metre));
      });
      tiles.indices.push(ids[0],ids[2],ids[1]);
      if (ids.length>3) tiles.indices.push(ids[0],ids[3],ids[2]);
    }
  }
}
