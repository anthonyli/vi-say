// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useMemo} from 'react';
import {AbsoluteFill, Img} from 'remotion';
import ink from './local-map-style.json';

const northing = lat => Math.asinh(Math.tan(lat*Math.PI/180))*180/Math.PI;

function projectDistricts(collection) {
  let west=Infinity, east=-Infinity, north=-Infinity, south=Infinity;
  const districts=collection.features.map(({geometry,properties})=>{
    const polygons=geometry.type==='MultiPolygon' ? geometry.coordinates : [geometry.coordinates];
    const rings=polygons.flat().map(ring=>ring.map(([lon,lat])=>{
      const y=northing(lat);
      west=Math.min(west,lon); east=Math.max(east,lon); north=Math.max(north,y); south=Math.min(south,y);
      return [lon,y];
    }));
    return {name:properties.name, rings, center:properties.centroid ?? properties.center ?? polygons[0][0][0]};
  });
  const scale=Math.min(670/(east-west),520/(north-south));
  const point=(x,y)=>[895+(x-(east+west)/2)*scale,315-(y-(north+south)/2)*scale];
  const paths=districts.map(({name,rings,center})=>{
    let x1=Infinity,x2=-Infinity,y1=Infinity,y2=-Infinity;
    const d=rings.map(ring=>ring.map(([lon,y],i)=>{
      const [x,py]=point(lon,y);
      x1=Math.min(x1,x); x2=Math.max(x2,x); y1=Math.min(y1,py); y2=Math.max(y2,py);
      return (i?'L':'M')+x.toFixed(1)+' '+py.toFixed(1);
    }).join('')+'Z').join('');
    return {name,d,anchor:point(center[0],northing(center[1])),area:(x2-x1)*(y2-y1),viewBox:[x1-3,y1-3,x2-x1+6,y2-y1+6].join(' ')};
  });
  const labels=[];
  for (const path of [...paths].sort((a,b)=>a.area-b.area)) {
    const [cx,cy]=path.anchor,half=path.name.length*7;
    for(const [dx,dy] of [[0,0],[0,-18],[0,20],[30,-12],[-30,12],[39,14],[-40,-20],[0,40],[0,-42]]){
      const x=cx+dx,y=cy+dy;
      if(labels.some(b=>Math.abs(x-b.x)<half+b.half+2 && Math.abs(y-b.y)<16))continue;
      labels.push({name:path.name,cx,cy,x,y,half});break;
    }
  }
  return {point,paths,labels};
}

export function DistrictAtlas({atlas, row, map, media, rendering}) {
  const {point,paths,labels}=useMemo(()=>projectDistricts(map.districts),[map.districts]);
  const active=paths.find(p=>p.name===row.name);
  const [w,s,e,n]=atlas.bounds;
  const [bx,by]=point(w,northing(n)),[ex,ey]=point(e,northing(s));
  const city=map.series.find(p=>p.id===map.currentId);
  return <AbsoluteFill data-district-atlas={row.name||''} style={{background:ink.ground,color:ink.label,overflow:'hidden'}}>
    <svg width="1280" height="720" viewBox="0 0 1280 720" style={{position:'absolute'}}>
      <image href={media(atlas.file,rendering)} x={bx} y={by} width={ex-bx} height={ey-by} preserveAspectRatio="none"/>
      {paths.map(path=><path key={path.name} d={path.d} fillRule="evenodd" stroke={ink.boundary} strokeWidth={1.35} fill={ink.ground} fillOpacity={.18}/>)}
      {active && <path data-active-district={active.name} d={active.d} fill={ink.area} fillRule="evenodd" fillOpacity=".8" stroke={ink.label} strokeWidth="2"/>}
      {labels.map(({name,cx,cy,x,y})=><g key={name} opacity={row.name && row.name!==name ? .75 : 1}>
        {(x!==cx||y!==cy) && <line x1={cx} y1={cy} x2={x} y2={y} stroke="#9fc6c9" strokeWidth=".7"/>}
        <text x={x} y={y} fill="white" fontSize={name===row.name?19:14} fontWeight={name===row.name?700:500}
          stroke="#102e38" strokeWidth="2.8" paintOrder="stroke" textAnchor="middle" dominantBaseline="central">{name}</text>
      </g>)}
    </svg>
    <AbsoluteFill style={{background:'linear-gradient(90deg,#0b222e 0%,#0d2732ee 24%,transparent 59%),linear-gradient(0deg,#0c202a 1%,transparent 29%)'}}/>
    <div style={{position:'absolute',left:54,top:46,width:515}}>
      <div style={{fontSize:22,letterSpacing:3,color:ink.area}}>{city?.name} · 市域地图</div>
      <div style={{marginTop:10,fontFamily:'"Songti SC",serif',fontSize:58,fontWeight:700,lineHeight:1.18}}>{row.name||'区县市全览'}</div>
      <div style={{marginTop:9,fontSize:27,color:'#dfefec'}}>{row.detail}</div>
      {row.file ? <div style={{marginTop:18}}>
        <Img data-district-photo={row.name} src={media(row.file,rendering)} style={{width:506,height:310,background:'#0b2029',objectFit:row.fit,display:'block'}}/>
        <div style={{fontSize:18,marginTop:9,color:'#c2d9da'}}>{row.photoLabel}</div>
      </div> : active && <svg viewBox={active.viewBox} width="210" height="145" style={{marginTop:36}} aria-hidden="true">
        <path d={active.d} fill={ink.area} fillOpacity=".12" fillRule="evenodd" stroke={ink.area} strokeWidth="1.25" vectorEffect="non-scaling-stroke"/>
      </svg>}
    </div>
  </AbsoluteFill>;
}
