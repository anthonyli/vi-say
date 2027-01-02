// SPDX-License-Identifier: Apache-2.0
// Keep the default municipal view in the same coordinate and colour system
// as the opening map. Fine regional surveys can replace both layers together.
const northing = lat => Math.asinh(Math.tan(lat*Math.PI/180));
const latitude = n => Math.atan(Math.sinh(n))*180/Math.PI;
const rings = ({geometry:g}) => g.type==='MultiPolygon'?g.coordinates.flat():g.coordinates;

export function defaultRegions(map) {
  const districts=map.districts.features.map((feature,i)=>{
    const {adcode,name,center,centroid}=feature.properties;
    const paths=rings(feature);
    return {id:String(adcode??feature.id??i), name, paths, point:centroid??center??paths[0][0]};
  });
  const region=map.regions?.features?.find(f=>String(f.properties.adcode??f.id)===String(map.currentId));
  const outline=region?rings(region):districts.flatMap(d=>d.paths);
  let west=180,east=-180,north=-90,south=90;
  for (const ring of outline) for (const [lon,lat] of ring) {
    west=Math.min(west,lon); east=Math.max(east,lon);
    south=Math.min(south,lat); north=Math.max(north,lat);
  }
  const cx=(west+east)/2, cy=(northing(south)+northing(north))/2;
  const span=Math.max((east-west)*Math.PI/180,1.45*(northing(north)-northing(south)),.0002);
  const dx=.83*span*180/Math.PI, dy=.53*span;
  const terrain={gw:321, gh:205, world_width:48000, world_height:48000*dy/(.83*span),
    world_y_scale:.1, bounds:[cx-dx,latitude(cy-dy),cx+dx,latitude(cy+dy)]};
  return {terrain,districts,outline};
}

export function sampleNationalHeight(data,lon,lat) {
  const u=(lon-72)*10, v=(55-lat)*10;
  if(u<0||v<0||u>640||v>520)return 0;
  const x=Math.min(639,Math.floor(u)),y=Math.min(519,Math.floor(v)), i=y*641+x;
  const row=k=>data[k]+(u-x)*(data[k+1]-data[k]);
  return row(i)+(v-y)*(row(i+641)-row(i));
}

export function regionalSamples(meta, data) {
  const {bounds:[w,s,e,n],gw,gh}=meta;
  const top=northing(n),span=top-northing(s);
  const cells=new Uint16Array(gw*gh);
  for(let y=0;y<gh;y++) {
    const lat=latitude(top-span*y/(gh-1));
    for(let x=0;x<gw;x++)cells[y*gw+x]=Math.round(sampleNationalHeight(data,w+(e-w)*x/(gw-1),lat));
  }
  return (u,v)=>cells[Math.min(gh-1,Math.max(0,Math.round(v*(gh-1))))*gw+
                       Math.min(gw-1,Math.max(0,Math.round(u*(gw-1))))];
}
