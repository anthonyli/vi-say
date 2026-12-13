// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useLayoutEffect, useMemo, useRef} from 'react';
import {AbsoluteFill, Img} from 'remotion';
import ink from './local-map-style.json';

const clamp = x => Math.max(0, Math.min(1, x));
const ease = value => {
  const x = clamp(value);
  return x*x*x*(10+x*(-15+x*6));
};
const fill = {position:'absolute', inset:0, width:'100%', height:'100%'};

// Trajectories are pure functions of the frame. A seek never advances the generator.
function starField(targets) {
  let seed = 7316;
  const random = () => ((seed = Math.imul(1664525,seed)+1013904223) >>> 0) / 4294967296;
  return targets.map(([x,y],i) => {
    const angle = random()*Math.PI*2, radius = 26+random()**1.8*780;
    return {x,y, dx:Math.cos(angle)*radius, dy:Math.sin(angle)*radius*.83,
      z:random()*2.2, phase:random()*6.28, delay:random(), light:random(), color:i%13===0?2:i%5===0?1:0};
  });
}

function starSprites() {
  return ['151,193,255','205,215,255','255,225,202'].map(rgb=>{
    const buf = document.createElement('canvas');
    buf.width = buf.height = 56;
    const ctx = buf.getContext('2d'), glow = ctx.createRadialGradient(28,28,0,28,28,28);
    glow.addColorStop(0,'white');
    glow.addColorStop(.09,'white');
    for (const [r,a] of [[.2,.89],[.42,.25],[1,0]]) glow.addColorStop(r,'rgba('+rgb+','+a+')');
    ctx.fillStyle = glow;
    ctx.fillRect(0,0,56,56);
    return buf;
  });
}

function StarFlow({targets, t, fall=false}) {
  const canvas = useRef();
  const stars = useMemo(()=>starField(targets),[targets]);
  const sprites = useMemo(starSprites,[]);
  useLayoutEffect(()=>{
    const ctx = canvas.current.getContext('2d');
    ctx.clearRect(0,0,1280,720);
    ctx.globalCompositeOperation = 'lighter';
    const speed = .22*t+.94*ease((t-.33)/1.78)+.71*ease((t-1.04)/1.4);
    const motion = .2+.65*Math.sin(clamp((t-.36)/1.78)*Math.PI)**2;
    const co = Math.cos(-.055*speed), si = Math.sin(-.055*speed);
    for (const p of stars) {
      const z = (p.z+4.4-speed)%2.2, k = 1/(fall ? .51+p.z*.8 : z+.055);
      let dx = (p.dx*co-p.dy*si)*k, dy = (p.dx*si+p.dy*co)*k;
      if (fall) {
        dx = p.x-640+(p.delay-.5)*310+dx*.12;
        dy = p.y-360-(72+p.z*168)+dy*.09;
      }
      const u = fall ? ease((t-.05-p.delay*.29)/1.76) : 0;
      const x = (640+dx)*(1-u)+p.x*u, y = (360+dy)*(1-u)+p.y*u;
      if (x < -25 || x > 1305 || y < -25 || y > 745) continue;
      const tail = fall ? Math.sin(Math.PI*u)*.054 : (.009+.027*motion)*k;
      const tx = (fall?p.x-640-dx:dx)*tail, ty = (fall?p.y-360-dy:dy)*tail;
      const fade = fall ? 1-ease((t-1.4-p.delay*.46)/1.1) : ease(z/.12)*(1-ease((z-1.69)/.5));
      const alpha = (fall?1.46:1)*(.27+.7*p.light)*(.8+.2*Math.cos(p.phase+3.22*t))*fade;
      if (alpha < .022) continue;
      const d = (fall?1.8:1)*(1.5+p.light*3.9)*Math.min(3.5,.44+k*.85);
      ctx.globalAlpha = Math.min(1,alpha);
      if (tx*tx+ty*ty > 1.3) {
        ctx.strokeStyle = p.color===2 ? '#ffe4d1a4' : '#96caffb3';
        ctx.lineWidth = Math.min(1.7,.27+d*.09);
        ctx.beginPath();
        ctx.moveTo(x-tx,y-ty);
        ctx.lineTo(x,y);
        ctx.stroke();
      }
      ctx.drawImage(sprites[p.color],x-d/2,y-d/2,d,d);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  },[stars,sprites,t,fall]);
  return <canvas data-star-motion={fall?'fall':'flight'} ref={canvas} width="1280" height="720" style={fill}/>;
}

function CityNames({layout, city, progress}) {
  const {places,districts,route} = layout;
  const show = ease((progress-.12)/.35);
  const nameSize = Math.min(68,214/city.name.length-4);
  const english = city.nameEn?.toUpperCase();
  return <svg viewBox="0 0 1280 720" style={{...fill,opacity:show}} fill={ink.label}>
    <g transform="translate(48 46)" style={{filter:'drop-shadow(0 1px 6px #030a20)'}}>
      <text fontSize={nameSize} y="57" letterSpacing="4" fontWeight="700">{city.name}</text>
      {english && <text y="93" fontSize={Math.min(18,220/english.length)} letterSpacing="3"
        fontFamily="Arial,sans-serif" fill={ink.route}>{english}</text>}
      <path d={'M0 '+(english?115:80)+'h128'} stroke={ink.boundary}/>
      <text y={english?147:115} letterSpacing="3" fontSize="18">{route.length>1?'行程示意':'市域全景'}</text>
    </g>
    <g transform="translate(1170 120)" fill="white">
      <circle r="31" fill="none" stroke={ink.area}/>
      {Array.from({length:36},(_,i)=><path key={i} d={i%9?'M0 -27v3':'M0 -35v12'} stroke={ink.route} transform={'rotate('+i*10+')'}/>)}
      <path d="M0 -21L8 15L0 9L-8 15Z"/><path d="M0 -21V9L-8 15Z" fill={ink.area}/>
      <text y="-45" fontSize="18" textAnchor="middle">N</text>
    </g>
    {route.length>1 && <g fill="none" strokeLinejoin="round">
      <polyline points={route.join(' ')} stroke={ink.ground} strokeWidth="5"/>
      <polyline points={route.join(' ')} stroke={ink.label} strokeWidth="2.3"
        pathLength="1" strokeDasharray="1" strokeDashoffset={1-ease((progress-.24)/.62)}/>
    </g>}
    {/* All leaders go under all names and marker rings, including neighbouring ones. */}
    {[districts,places].map((group,station)=><g key={station} fill="none">
      {group.map(({point:[x,y],label},i)=>{
        if (!label || (x===label[0] && y===label[1])) return null;
        const d = 'M'+x+' '+y+'L'+label.join(' ');
        const f = ease((progress-.17-.2*i/group.length)/.24);
        return <g key={i} opacity={f}>
          <path d={d} stroke={ink.ground} strokeWidth="3" opacity=".77"/>
          <path d={d} stroke={ink.route} strokeWidth={station?1.4:.85}
            pathLength="1" strokeDasharray="1" strokeDashoffset={1-f}/>
        </g>;
      })}
    </g>)}
    {places.map(({point:[x,y]},i)=>{
      const pulse = clamp((progress-.18-i*.33/places.length)*3);
      return <g key={i}>
        {pulse>0 && pulse<1 && <circle cx={x} cy={y} r={6+26*pulse} fill="none" stroke={ink.route} strokeWidth="2" opacity={1-pulse}/>}
        <circle cx={x} cy={y} r="5.6" fill={ink.ground} stroke="white" strokeWidth="2"/>
        <circle cx={x} cy={y} r="2.4" fill="white"/>
      </g>;
    })}
    {[districts,places].map((group,station)=><g key={station} fill={station?'white':'#bad7ff'}
      textAnchor="middle" fontWeight={station?650:550} fontSize={station?23:19}>
      {group.map(({name,label},i)=>label &&
        <text key={i} data-city-place={name} x={label[0]} y={label[1]} dominantBaseline="central"
          opacity={ease((progress-.17-.2*i/group.length)/.24)}
          stroke="#020a20" strokeWidth="5.5" strokeLinejoin="round" paintOrder="stroke">{name}</text>)}
    </g>)}
  </svg>;
}

// The existing national flight is visible between title and municipal overview.
// Reserve the last part of a photographic opening for the original photo particles.
export function Starlight({layout, elapsed, duration, city, asset}) {
  const p = clamp(elapsed/duration);
  const t = Math.min(2.88, p/.325*2.88);
  const progress = clamp((p-.44)/.56);
  const scale = 1+.032*(1-ease(progress));
  return <>
    {p<.325 && <AbsoluteFill data-star-intro="" style={{opacity:1-ease((t-1.79)/1.09),overflow:'hidden',background:'#030817'}}>
      <Img src={asset(layout.sky)} style={{...fill,transform:'scale('+(1.01+.065*t+.21*ease((t-.93)/1.68))+')'}}/>
      <StarFlow targets={layout.targets} t={t}/>
      <AbsoluteFill style={{alignItems:'center',justifyContent:'center',opacity:1-ease((t-1.58)/.91),
        transform:'scale('+(1.015+.021*t+.23*ease((t-1.3)/1.1))+')',textShadow:'0 3px 22px #02081cca'}}>
        <div style={{fontSize:Math.min(114,950/city.name.length-14),fontWeight:650,letterSpacing:14,paddingLeft:14}}>{city.name}</div>
        {city.nameEn && <div style={{fontFamily:'Arial,sans-serif',fontSize:22,letterSpacing:11,marginTop:18,color:ink.label}}>{city.nameEn.toUpperCase()}</div>}
      </AbsoluteFill>
    </AbsoluteFill>}
    {p>.42 && <AbsoluteFill data-city-lights="" style={{opacity:ease((p-.42)/.14),background:'#030817',overflow:'hidden'}}>
      <AbsoluteFill style={{transform:'scale('+scale+')'}}>
        <Img src={asset(layout.sky)} style={{...fill,opacity:.82}}/>
        <Img data-city-outline="" src={asset(layout.lights)} style={{...fill,opacity:.52+.46*ease(progress/.6),mixBlendMode:'screen'}}/>
        {progress<.8 && <StarFlow targets={layout.targets} t={progress*3.8} fall/>}
        <CityNames layout={layout} progress={progress} city={city}/>
      </AbsoluteFill>
      <AbsoluteFill style={{background:'linear-gradient(0deg,#020618ec,transparent 19%)'}}/>
    </AbsoluteFill>}
  </>;
}
