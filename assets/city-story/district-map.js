// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import * as T from 'three';
import ink from './local-map-style.json';

const washes=['#385ca6','#213f74','#435e9b','#23487e','#3158a8'];
export function districtLayer(features, point, project, ctx, firstTarget) {
  const districts=features.map(({geometry,properties},i)=>{
    const polygons=geometry.type==='MultiPolygon'?geometry.coordinates:[geometry.coordinates];
    const rings=polygons.flat().map(ring=>ring.map(([lon,lat])=>point({lon,lat})));
    const box=new T.Box3().setFromPoints(rings.flat());
    const [lon,lat]=properties.centroid ?? properties.center ?? polygons[0][0][0];
    const size=box.getSize(new T.Vector3());
    return {name:properties.name,rings,box,anchor:point({lon,lat}),target:firstTarget-i,
      range:Math.max(120,size.x*1.05,size.z*1.65),wash:washes[i%washes.length]};
  });
  const bounds=new T.Box3();
  for(const d of districts) bounds.union(d.box);
  let hitAreas=[];
  function draw(selected, overview, hits) {
    hitAreas=[];
    const labels=[];
    const exterior=new Path2D();
    exterior.rect(-1,-1,1282,722);
    for(const d of districts){
      const active=d.target===selected;
      if(!overview&&!active)continue;
      const outline=new Path2D();
      for(const ring of d.rings){
        const projected=ring.map(project);
        if(projected.some(p=>p[2]<-1||p[2]>1))continue;
        projected.forEach(([x,y],i)=>i?outline.lineTo(x,y):outline.moveTo(x,y));
        outline.closePath();
      }
      exterior.addPath(outline);
      ctx.save();
      ctx.fillStyle=active?ink.area:d.wash;
      ctx.globalAlpha=active ? .69 : .43;
      ctx.fill(outline,'evenodd');
      ctx.globalAlpha=active?1:.88;
      ctx.strokeStyle=active?ink.label:ink.boundary;
      ctx.lineWidth=active?2.3:1.35;
      ctx.stroke(outline);
      ctx.restore();
      if(hits)hitAreas.push({outline,target:d.target});
      labels.push({...d,xy:project(d.anchor),active});
    }
    if(overview){
      ctx.save();ctx.fillStyle='rgba(3,10,29,.26)';ctx.fill(exterior,'evenodd');ctx.restore();
    }
    if(!hits)return;
    // Place the smallest administrative areas first. A short leader keeps displaced names attached to their area.
    labels.sort((a,b)=>a.range-b.range);
    ctx.save();
    ctx.font='500 18px "PingFang SC",sans-serif';
    ctx.textAlign='center';ctx.textBaseline='middle';ctx.lineJoin='round';
    for(const d of labels){
      const [cx,cy,depth]=d.xy;
      if(depth<=-1||depth>=1||cx<0||cx>1280||cy<0||cy>720)continue;
      const w=ctx.measureText(d.name).width+6,h=22;
      let chosen;
      for(const r of [0,23,42,63,87,114]){
        for(const [dx,dy] of [[0,0],[0,-1],[0,1],[1,0],[-1,0],[.8,-.7],[-.8,.7],[.8,.7],[-.8,-.7]]){
          const x=cx+r*dx,y=cy+r*dy,box={x:x-w/2,y:y-h/2,w,h,target:d.target};
          if(box.x<5||box.x+w>1275||box.y<12||box.y+h>713||hits.some(b=>box.x<b.x+b.w+2&&box.x+w>b.x-2&&box.y<b.y+b.h+2&&box.y+h>b.y-2))continue;
          chosen={x,y,box};break;
        }
        if(chosen)break;
      }
      if(!chosen)continue;
      const {x,y,box}=chosen;
      if(Math.hypot(x-cx,y-cy)>10){
        ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(x,y);ctx.strokeStyle=ink.area;ctx.lineWidth=.9;ctx.stroke();
      }
      ctx.strokeStyle=ink.ground;ctx.lineWidth=3.7;ctx.strokeText(d.name,x,y);
      ctx.fillStyle=d.active?'#ffffff':ink.label;ctx.fillText(d.name,x,y);
      hits.push(box);
    }
    ctx.restore();
  }
  function hit(x,y){
    // Coordinates are in film pixels while the backing canvas uses a higher device scale.
    ctx.save();ctx.setTransform(1,0,0,1,0,0);
    const match=hitAreas.findLast(d=>ctx.isPointInPath(d.outline,x,y,'evenodd'));
    ctx.restore();return match?.target;
  }
  return {districts,bounds,draw,hit};
}
