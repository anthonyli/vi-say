// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
export const northing = lat => Math.asinh(Math.tan(lat*Math.PI/180))*180/Math.PI;

// Both the narrated atlas and street locator show the full administrative area.
// An itinerary extending outside it must fit in the locator as well.
export function projectDistricts(collection, {width, height, cx, cy}, itinerary = []) {
  let west=Infinity, east=-Infinity, north=-Infinity, south=Infinity;
  function include([x,y]) {
    west=Math.min(west,x); east=Math.max(east,x);
    north=Math.max(north,y); south=Math.min(south,y);
  }
  itinerary.forEach(include);
  const districts=(collection?.features ?? []).map(({geometry,properties})=>{
    const polygons=geometry.type==='MultiPolygon' ? geometry.coordinates : [geometry.coordinates];
    const rings=polygons.flat().map(ring=>ring.map(([lon,lat])=>{
      const p=[lon,northing(lat)];
      include(p);
      return p;
    }));
    return {name:properties.name, rings, center:properties.centroid ?? properties.center ?? polygons[0][0][0]};
  });
  const scale=Math.min(width/Math.max(1e-8,east-west),height/Math.max(1e-8,north-south));
  const point=(x,y)=>[cx+(x-(east+west)/2)*scale,cy-(y-(north+south)/2)*scale];
  const paths=districts.map(({name,rings,center})=>{
    let x1=Infinity,x2=-Infinity,y1=Infinity,y2=-Infinity;
    const d=rings.map(ring=>ring.map(([lon,y],i)=>{
      const [x,py]=point(lon,y);
      x1=Math.min(x1,x); x2=Math.max(x2,x); y1=Math.min(y1,py); y2=Math.max(y2,py);
      return (i?'L':'M')+x.toFixed(1)+' '+py.toFixed(1);
    }).join('')+'Z').join('');
    return {name,d,rings,anchor:point(center[0],northing(center[1])),area:(x2-x1)*(y2-y1),viewBox:[x1-3,y1-3,x2-x1+6,y2-y1+6].join(' ')};
  });
  return {point,paths};
}

// Test the original rings, including holes, before rounding coordinates for display.
function contains(rings, [x, y]) {
  let inside = false;
  for (const ring of rings) {
    let [ax, ay] = ring.at(-1);
    for (const [bx, by] of ring) {
      if ((ay > y) !== (by > y) && x < ax + (bx-ax)*(y-ay)/(by-ay)) inside = !inside;
      ax = bx;
      ay = by;
    }
  }
  return inside;
}

export function routeInset(collection, stops) {
  const geo = !!collection?.features.length;
  const stations = stops.map(s => geo ? [s.lon,northing(s.lat)] : [s.mapPoint[0],-s.mapPoint[1]]);
  // The terrain grid and supplied street rasters are both north-up Web Mercator.
  // Calibrate against the farthest stop so the inset follows each bend in a road.
  const [x0,y0] = stops[0].mapPoint;
  const [lon,north] = stations[0];
  let longest = 0, ratio = 1;
  stops.forEach(({mapPoint:[x,y]}, i) => {
    const distance = Math.hypot(x-x0,y-y0);
    if (distance<=longest) return;
    longest=distance;
    ratio=Math.hypot(stations[i][0]-lon,stations[i][1]-north)/distance;
  });
  const world = ([x,y]) => [lon+(x-x0)*ratio,north-(y-y0)*ratio];
  const route = stops.flatMap(s => s.stableRoute?.path ?? [s.mapPoint]).map(world);
  const {point, paths} = projectDistricts(collection, {width:297, height:159, cx:166, cy:94}, route);
  const screen = p => point(...p);
  return {
    districts:paths, active:stations.map(p => paths.findIndex(area => contains(area.rings,p))),
    points:stations.map(screen), track:route.map(screen), project:p => screen(world(p)),
  };
}
