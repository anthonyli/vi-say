// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React from 'react';
import {Img} from 'remotion';

const pin = [320, 360];
const name = (stop) => stop.shortLabel || stop.label;

function position({path, distances}, progress) {
  const distance = progress * distances.at(-1);
  const end = distances.findIndex((v) => v >= distance);
  if (end <= 0) return path[0];
  const part = (distance - distances[end - 1]) / (distances[end] - distances[end - 1]);
  return path[end].map((value, axis) => path[end - 1][axis] + part * (value - path[end - 1][axis]));
}

export function StableRoute({stops, index, progress, src, city}) {
  const stop = stops[index], previous = stops[Math.max(0, index - 1)];
  const route = stop.stableRoute;
  const [x,y] = position(route, progress);
  // One terrain grid and camera scale for all stations, including arrival and departure frames.
  const scale = route.scale ?? 3600 / Math.max(route.width, route.height);
  const offset={x:pin[0]-x*scale, y:pin[1]-y*scale};
  const screen=([px,py])=>({x:px*scale+offset.x,y:py*scale+offset.y});
  const points=stops.map(s=>s.mapPoint);
  const xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
  const minX=Math.min(...xs), minY=Math.min(...ys);
  const sx=Math.max(...xs)-minX, sy=Math.max(...ys)-minY;
  const ms=Math.min(244/Math.max(1,sx),115/Math.max(1,sy));
  const mini=([px,py])=>({x:(px-minX-sx/2)*ms+143,y:(py-minY-sy/2)*ms+71});
  const ma=mini(previous.mapPoint), mb=mini(stop.mapPoint), mp=mini([x,y]);
  const lands=[...new Map(stops.map(s=>[name(s),{label:name(s),point:s.mapPoint}])).values(), ...(route.labels ?? [])];
  const polyline = (project) => route.path.map(p=>{const q=project(p);return q.x+','+q.y;}).join(' ');
  return <div data-stable-route={index} data-map-scale={scale} data-from={name(previous)} data-to={name(stop)} style={{position:'absolute',inset:0,overflow:'hidden',background:'#19373d',color:'#fff'}}>
    <Img data-route-base="" src={src} style={{position:'absolute',width:route.width*scale,height:route.height*scale,maxWidth:'none',left:offset.x,top:offset.y}}/>
    <svg width="1280" height="720" style={{position:'absolute',inset:0}}>
      {index>0 && <g fill="none">
        <polyline points={polyline(screen)} stroke="#182a2c" strokeWidth="7"/>
        <polyline points={polyline(screen)} stroke="#ffd58c" strokeWidth="3" strokeDasharray={route.alongRoad ? undefined : '8 6'}/>
      </g>}
      {lands.map(({label,point})=>{
        const q=screen(point),active=label===name(stop),from=label===name(previous);
        if(q.x<25||q.x>1175||q.y<35||q.y>594||(!active&&!from&&Math.hypot(point[0]-stop.mapPoint[0],point[1]-stop.mapPoint[1])*scale<93))return null;
        return <g key={label}><circle cx={q.x} cy={q.y} r={active||from?8:4} fill={active?'#ffd58c':'#afc9c6'} stroke="#143b40" strokeWidth="3"/>
          <text x={q.x-10} y={q.y-14} textAnchor={q.x<140?'start':'end'} fill={active?'#fff4d4':'#dce8dd'} fontWeight={active||from?700:550} fontSize={active||from?29:20} stroke="#162e31" strokeWidth="5" paintOrder="stroke">{label}</text></g>;
      })}
      <circle cx={pin[0]} cy={pin[1]} r="13" fill="none" stroke="#ffdd95" strokeWidth="2"/><circle cx={pin[0]} cy={pin[1]} r="6" fill="#ffdc90" stroke="#1e3030" strokeWidth="2"/>
    </svg>
    <div data-route-endpoints="" style={{position:'absolute',left:37,top:26,background:'#112c30f2',borderLeft:'4px solid #f7cd83',borderRadius:4,padding:'12px 18px',maxWidth:329}}>
      <div style={{fontSize:17,color:'#c2d5cf',letterSpacing:2}}>{city}　{route.alongRoad?'路网示意':'地点方位示意'}</div>
      {index>0&&<div style={{fontSize:22,color:'#deebe4',marginTop:9}}>从　{name(previous)}</div>}
      <div style={{fontSize:32,fontWeight:700,color:'#fff4d7',marginTop:3}}>{index?'到　':''}{name(stop)}</div>
    </div>
    <svg width="286" height="140" viewBox="0 0 286 140" style={{position:'absolute',left:38,top:447,border:'1px solid #83a4a1',borderRadius:7,background:'#1c393d'}}>
      <image href={src} x={mini([0,0]).x} y={mini([0,0]).y} width={route.width*ms} height={route.height*ms}/>
      {points.map((p,j)=><circle key={j} cx={mini(p).x} cy={mini(p).y} r="2.5" fill="#bcd2c9"/>)}
      <polyline fill="none" points={polyline(mini)} stroke="#ffdc92" strokeWidth="3"/>
      <circle cx={ma.x} cy={ma.y} r="4.5" stroke="white" strokeWidth="1.5" fill="#33514f"/>
      <circle cx={mb.x} cy={mb.y} r="4.5" stroke="#ffe2a1" strokeWidth="1.5" fill="#33514f"/>
      <circle cx={mp.x} cy={mp.y} r="4" fill="#ffe09e"/>
      <text x="10" y="24" fill="white" fontSize="17" stroke="#183438" strokeWidth="3" paintOrder="stroke">{city}方位</text>
    </svg>
  </div>;
}
