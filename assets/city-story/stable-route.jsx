// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useMemo} from 'react';
import {Img, useCurrentFrame, useVideoConfig} from 'remotion';
import {routeInk as ink} from './route-palette.js';
import {routeInset} from './district-projection.js';

const pin = [320, 360]; // The photo leader in CityRoute begins here.
const name = (stop) => stop.shortLabel || stop.label;
const clamp = (value) => Math.max(0, Math.min(1, value));

function position({path, distances}, progress) {
  const distance = progress * distances.at(-1);
  const end = distances.findIndex((v) => v >= distance);
  if (end <= 0) return path[0];
  const part = (distance - distances[end - 1]) / (distances[end] - distances[end - 1]);
  return path[end].map((value, axis) => path[end - 1][axis] + part * (value - path[end - 1][axis]));
}

function StreetNames({stops, index, route, screen, photo}) {
  const stop = stops[index], previous = stops[Math.max(0, index - 1)];
  const seen = new Set(), occupied = [];
  const places = [stop, previous, ...stops].map(s => ({label:name(s), point:s.mapPoint}));
  const close = s => {
    const [x,y] = screen(s.mapPoint);
    return Math.hypot(x-pin[0], y-pin[1]) < 40;
  };
  const here = close(stop) ? name(stop) : close(previous) ? name(previous) : '';
  if (here) {
    const half = Math.min(134,here.length*13);
    occupied.push({x:296-half, y:326, half:half+10});
  }
  return <>
    {[...places, ...(route.labels ?? [])].map(({label, point}) => {
      if (seen.has(label)) return null;
      seen.add(label);
      const [x,y] = screen(point), half = label.length*12+6;
      // Reserve the title, photo, pin, inset and captions even when the street is crowded.
      const edge = Math.min(x-half-14, 1266-x-half, y-50, 572-y,
        Math.max(x-half-389, Math.min(y-231, 396-y)), Math.hypot(x-320,y-360)-119);
      const alpha = clamp(edge/22) * (x+half>385 ? 1-photo : 1);
      if (label===here || alpha<=0 || occupied.some(p=>Math.abs(x-p.x)<half+p.half && Math.abs(y-p.y)<49)) return null;
      occupied.push({x,y,half});
      return <g key={label} data-route-place={label} opacity={alpha}>
        <circle cx={x} cy={y} r="5" stroke={ink.pin} strokeWidth="2" fill="#162a57"/>
        <text x={x} y={y-14} textAnchor="middle" fill={ink.local.label} fontSize="23" fontWeight="600"
          stroke={ink.edge} strokeWidth="4" paintOrder="stroke">{label}</text>
      </g>;
    })}
    {here && <text x="296" y="323" textAnchor="end" fontSize={Math.min(26, 268/here.length)} fill="white"
      fontWeight="650" stroke={ink.edge} strokeWidth="6" paintOrder="stroke">{here}</text>}
  </>;
}

function Beacon({route, screen, time, wave, progress, arrival}) {
  return <>
    <defs><radialGradient id="street-halo">
      <stop stopColor="#a5daff" stopOpacity=".6"/><stop offset="1" stopColor="#3673e2" stopOpacity="0"/>
    </radialGradient></defs>
    <circle cx="320" cy="360" r={46+12*Math.sin(time*3.4)} fill="url(#street-halo)"/>
    <circle cx="320" cy="360" r={18+wave*51} fill="none" stroke={ink.pin} strokeWidth="1.8" opacity={.8*(1-wave)}/>
    {progress<1 && route.distances.at(-1)>0 && Array.from({length:24}, (_,j) => {
      const [x,y] = screen(position(route, Math.max(0, progress-j*.002)));
      return <circle key={j} cx={x} cy={y} r={4-j*.14} fill={ink.highlight} opacity={1-j/24}/>;
    })}
    {arrival>0 && arrival<1 && <g opacity={Math.sin(arrival*Math.PI)} style={{mixBlendMode:'screen'}}>
      <path d="M315 360L319 33H321L325 360Z" fill="#b8d8ff" opacity=".5"/>
      {Array.from({length:48}, (_,k) => {
        const theta=2.4*k, r=Math.sqrt(arrival)*(47+k%6*12);
        return <circle key={k} cx={320+r*Math.sin(theta)} cy={360+r*.68*Math.cos(theta)}
          r={k%3===0?2:1} fill={k%4===0 ? ink.highlight : ink.pin}/>;
      })}
    </g>}
    <circle cx="320" cy="360" r="27" fill="#91bcff24" stroke={ink.halo}/>
    <circle cx="320" cy="360" r="14" fill="#071832" stroke={ink.pin} strokeWidth="2"/>
    <circle cx="320" cy="360" r="6" fill={ink.pin}/>
  </>;
}

function Locator({inset, index, current, wave}) {
  const {districts, points, active, track, project} = inset;
  const [x,y] = project(current);
  return <svg data-route-locator="" width="355" height="188" viewBox="0 0 355 188"
    style={{position:'absolute',left:27,top:408}}>
    {districts.map(({d,name},i) => <path key={i} d={d} data-route-district={name}
      stroke={i===active[index] ? ink.pin : ink.local.boundary} fillRule="evenodd"
      fill={i===active[index] ? '#518aff' : '#0e2450'}/>)}
    <polyline points={track.join(' ')} fill="none" stroke={ink.history} strokeWidth="1.2" opacity=".8"/>
    {points.map(([px,py],k) => <circle key={k} cx={px} cy={py} r="2.3" fill={k<=index ? 'white' : ink.pastPin}/>)}
    <circle cx={x} cy={y} r={8+wave*15} stroke={ink.pin} strokeWidth="1.6" fill="none" opacity={1-wave}/>
    <circle cx={x} cy={y} r="4.6" stroke="white" strokeWidth="1.4" fill="#4286ff"/>
    <g transform="translate(335 34)">
      <path d="M0 -9L-5 7L0 3L5 7Z" fill={ink.pin}/>
      <text textAnchor="middle" y="-13" fill="white" fontSize="15" fontFamily="Times New Roman,serif">N</text>
    </g>
  </svg>;
}

export function StableRoute({stops, index, progress, src, city, map}) {
  const stop = stops[index], previous = stops[Math.max(0, index - 1)];
  const route = stop.stableRoute, current = position(route, progress);
  const time = useCurrentFrame()/useVideoConfig().fps;
  const age = Math.max(0, time-stop.start), wave = age*.58%1;
  const arrival = clamp((age-stop.flightSeconds)/1.35);
  const lift = (1-clamp(age/.83))**4;
  // Keep one grid and scale through arrival and departure. The raster never zooms.
  const scale = route.scale ?? 3600 / Math.max(route.width, route.height);
  const screen = ([x,y]) => [pin[0]+(x-current[0])*scale, pin[1]+(y-current[1])*scale];
  const [left,top] = screen([0,0]);
  const inset = useMemo(() => routeInset(map?.districts, stops), [map?.districts, stops]);
  const area = inset.districts[inset.active[index]]?.name || city;
  const line = route.path.map(screen).join(' ');
  return <div data-stable-route={index} data-map-scale={scale} data-from={name(previous)} data-to={name(stop)}
    style={{position:'absolute',inset:0,overflow:'hidden',isolation:'isolate',background:ink.local.ground,color:'white'}}>
    <Img data-route-base="" src={src} style={{position:'absolute',width:route.width*scale,
      height:route.height*scale,maxWidth:'none',left,top}}/>
    {/* Keep the registered raster's luminance, geometry and labels. Tint the basemap only. */}
    {route.registered && <div data-route-tint="" style={{position:'absolute',inset:0,
      background:ink.local.street,mixBlendMode:'color'}}/>}
    <div style={{position:'absolute',inset:0,background:
      'radial-gradient(ellipse 470px 270px at 65px 60px,#020e24fc 13%,#030b1df0 45%,transparent),'+
      'radial-gradient(ellipse 450px 210px at 65px 550px,#03102afa 28%,transparent),'+
      'linear-gradient(0deg,#020d20fa 0%,transparent 22%,transparent 95%,#02152177)'}}/>
    <svg width="1280" height="720" style={{position:'absolute',inset:0}}>
      {index>0 && <g fill="none" strokeLinejoin="round">
        <polyline points={line} stroke={ink.edge} strokeWidth="6"/>
        <polyline points={line} stroke={ink.highlight} strokeWidth="2" strokeDasharray={route.alongRoad ? undefined : '9 6'} strokeDashoffset={-age*16}/>
      </g>}
      <Beacon {...{route,screen,time,wave,progress,arrival}}/>
      <StreetNames {...{stops,index,route,screen}} photo={stop.mapOnly ? 0 : clamp(arrival*5)}/>
    </svg>
    <div data-route-endpoints="" style={{position:'absolute',left:42,top:33,width:334,opacity:1-.5*lift,
      transform:'translateY('+(lift*10)+'px)',textShadow:'0 2px 10px #000f'}}>
      <div style={{fontFamily:'"Songti SC","Noto Serif CJK SC",serif',fontSize:Math.max(27,Math.min(57,308/name(stop).length)),
        letterSpacing:2,fontWeight:700,lineHeight:1.26}}>{name(stop)}</div>
      {stop.labelEn && <div style={{fontFamily:'Arial,sans-serif',fontSize:18,letterSpacing:2,color:ink.pin,marginTop:7}}>
        {stop.labelEn.toUpperCase()}</div>}
      <div style={{marginTop:12,fontSize:18,color:ink.pin}}>{area}　{route.alongRoad?'路网示意':'地点方位示意'}</div>
      {index>0 && <div style={{fontSize:19,marginTop:5}}>从{name(previous)}出发</div>}
    </div>
    <Locator {...{inset,index,current,wave}}/>
  </div>;
}
