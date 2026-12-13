// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useMemo} from 'react';
import {AbsoluteFill, Img} from 'remotion';
import ink from './local-map-style.json';
import {northing, projectDistricts} from './district-projection.js';

function atlasView(collection) {
  const {point, paths} = projectDistricts(collection, {width:670, height:520, cx:895, cy:315});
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
  const {point,paths,labels}=useMemo(()=>atlasView(map.districts),[map.districts]);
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
        {(x!==cx||y!==cy) && <line x1={cx} y1={cy} x2={x} y2={y} stroke={ink.area} strokeWidth=".7"/>}
        <text x={x} y={y} fill="white" fontSize={name===row.name?19:14} fontWeight={name===row.name?700:500}
          stroke={ink.ground} strokeWidth="2.8" paintOrder="stroke" textAnchor="middle" dominantBaseline="central">{name}</text>
      </g>)}
    </svg>
    <AbsoluteFill style={{background:`linear-gradient(90deg,${ink.ground} 0%,${ink.ground}ee 24%,transparent 59%),linear-gradient(0deg,${ink.ground} 1%,transparent 29%)`}}/>
    <div style={{position:'absolute',left:54,top:46,width:515}}>
      <div style={{fontSize:22,letterSpacing:3,color:ink.area}}>{city?.name} · 市域地图</div>
      <div style={{marginTop:10,fontFamily:'"Songti SC",serif',fontSize:58,fontWeight:700,lineHeight:1.18}}>{row.name||'区县市全览'}</div>
      <div style={{marginTop:9,fontSize:27,color:'#e5edff'}}>{row.detail}</div>
      {row.file ? <div style={{marginTop:18}}>
        <Img data-district-photo={row.name} src={media(row.file,rendering)} style={{width:506,height:310,background:ink.ground,objectFit:row.fit,display:'block'}}/>
        <div style={{fontSize:18,marginTop:9,color:'#c5d9ff'}}>{row.photoLabel}</div>
      </div> : active && <svg viewBox={active.viewBox} width="210" height="145" style={{marginTop:36}} aria-hidden="true">
        <path d={active.d} fill={ink.area} fillOpacity=".12" fillRule="evenodd" stroke={ink.area} strokeWidth="1.25" vectorEffect="non-scaling-stroke"/>
      </svg>}
    </div>
  </AbsoluteFill>;
}
