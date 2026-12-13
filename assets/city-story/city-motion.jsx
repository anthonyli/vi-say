// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import { NationalMap } from './national-map.jsx';
import ink from './local-map-style.json';
import React, { useLayoutEffect, useMemo, useRef } from 'react';
import { AbsoluteFill, Img } from 'remotion';

const clamp = (n) => Math.min(1, Math.max(0, n));
const smooth = (n) => {
  const t = clamp(n);
  return t * t * (3 - 2 * t);
};

export function ParticleArrival({ colors, progress }) {
  const canvas = useRef(null);
  const dots = useMemo(() => {
    const rgba = Uint8Array.from(atob(colors), (c) => c.charCodeAt(0));
    let seed = 4771;
    const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    const samples = [];
    for (let i = 0; i < 96 * 54; i++) {
      if (rgba[4 * i + 3] < 32) continue;
      samples.push({
        x: ((i % 96) + 0.5) * 12 + 64,
        y: (Math.floor(i / 96) + 0.5) * 12 + 36,
        angle: random() * Math.PI * 2,
        radius: 180 + random() * 570,
        depth: random() * 520 - 260,
        delay: random() * 0.15,
        color: 'rgb(' + rgba.subarray(4 * i, 4 * i + 3).join(',') + ')',
      });
    }
    return samples;
  }, [colors]);
  useLayoutEffect(() => {
    const ctx = canvas.current.getContext('2d');
    ctx.clearRect(0, 0, 1280, 720);
    for (const dot of dots) {
      const t = smooth((progress - dot.delay) / 0.76),
        angle = dot.angle + progress;
      const spread = smooth(progress / 0.32),
        perspective = 780 / (780 - dot.depth * spread);
      const x = (640 + Math.cos(angle) * dot.radius * spread * perspective) * (1 - t) + dot.x * t;
      const y = (360 + Math.sin(angle) * dot.radius * 0.7 * spread * perspective) * (1 - t) + dot.y * t;
      ctx.fillStyle = t < 0.36 ? ink.area : dot.color;
      const size = 2 + 8 * t;
      ctx.fillRect(x - size / 2, y - size / 2, size, size);
    }
  }, [dots, progress]);
  return (
    <canvas
      ref={canvas}
      data-city-particles=""
      width={1280}
      height={720}
      style={{
        position: 'absolute',
        inset: 0,
        width: '100%',
        height: '100%',
        opacity: smooth(progress / 0.16),
      }}
    />
  );
}

// An inset can share the incoming route, leaving the previous photograph on screen.
export function TransferPanorama({stops, time, map, rendering, media}) {
  const index = stops.findIndex(stop => {
    const wide = stop.cityPanorama;
    if (wide && (wide.duringFlight ?? stop.streetFlight)) return time >= stop.start && time < stop.start + wide.seconds;
    return wide && time >= stop.start - wide.seconds && time < stop.start + Math.min(.35, stop.flightSeconds * .25);
  });
  const leg = useMemo(() => index<1 ? null : stops.slice(index-1,index+1).map((s,i)=>({
    id:String(i),name:s.shortLabel||s.label,coords:[s.lon,s.lat],
  })),[stops,index]);
  if (!leg) return null;
  const stop = stops[index], wide = stop.cityPanorama;
  const duringFlight = wide.duringFlight ?? stop.streetFlight;
  const elapsed = time - stop.start + (duringFlight ? 0 : wide.seconds);
  const fade = Math.min(.32, wide.seconds / 4);
  const exit = Math.min(.35, stop.flightSeconds * .25);
  const opacity = smooth(elapsed / fade) * smooth(duringFlight ? (wide.seconds-elapsed)/fade : (stop.start + exit - time) / exit);
  const mapTime=wide.seconds*.55;
  const photo=smooth((elapsed-mapTime)/Math.min(.40,wide.seconds*.14));
  const inset = duringFlight ? {width:1280,height:720,left:'auto',right:32,top:28,
    transform:'scale(.31)',transformOrigin:'top right',border:'3px solid '+ink.boundary} : {};
  return <AbsoluteFill data-city-panorama={index} style={{opacity,background:ink.ground,overflow:'hidden',...inset}}>
    {photo<1 && (wide.districtFile
      ? <Img data-municipal-panorama="" src={media(wide.districtFile,rendering)} style={{width:'100%',height:'100%',objectFit:'cover'}}/>
      : <NationalMap map={map} leg={leg} elapsed={elapsed} duration={mapTime}/>)}
    <AbsoluteFill style={{opacity:photo}}>
      <Img src={media(wide.file,rendering)} style={{width:'100%',height:'100%',objectFit:'cover',
        transform:'scale('+(1.06-.06*smooth((elapsed-mapTime)/(wide.seconds-mapTime)))+')'}}/>
      <span style={{position:'absolute',right:36,top:32,color:'white',fontSize:21,textShadow:'0 1px 5px '+ink.ground}}>{wide.label}</span>
    </AbsoluteFill>
    {photo<1 && <div style={{position:'absolute',top:33,left:42,color:ink.label,fontSize:27,fontWeight:600,opacity:1-photo,
      textShadow:'0 2px 6px '+ink.ground}}>{wide.districtFile && <div style={{fontSize:18,color:ink.route,marginBottom:4}}>{map.series.at(-1).name}市域</div>}{leg[0].name} → {leg[1].name}</div>}
  </AbsoluteFill>;
}

export function RouteOverview({ previous, stop, elapsed, media, rendering, index }) {
  const { points, distances, file } = stop.overview;
  const t = clamp(elapsed / stop.flightSeconds),
    progress = smooth((t - 0.12) / 0.75);
  const length = distances.at(-1),
    distance = progress * length;
  const next = distances.findIndex((n, i) => i > 0 && n >= distance),
    j = next < 0 ? points.length - 1 : next;
  const u = (distance - distances[j - 1]) / Math.max(0.001, distances[j] - distances[j - 1]);
  const position = points[j].map((value, k) => points[j - 1][k] + (value - points[j - 1][k]) * u);
  const roads = stop.walk.steps.filter((r) => r.name !== '沿途公路').slice(0, 4);
  const stopNames = [previous.label, stop.label];
  return (
    <AbsoluteFill
      data-stop={stop.label}
      data-distance-route={index}
      data-bubble="0"
      style={{ background: ink.ground }}
    >
      <Img
        src={media((t > 0.5 ? 'stop-' : 'from-') + index + '.jpg', rendering)}
        style={{ width: '100%', height: '100%' }}
      />
      <AbsoluteFill style={{ opacity: Math.min(smooth(t / 0.1), smooth((1 - t) / 0.14)) }}>
        <Img src={media(file, rendering)} style={{ width: '100%', height: '100%' }} />
        <svg
          viewBox="0 0 1280 720"
          style={{ position: 'absolute', inset: 0 }}
          width="100%"
          height="100%"
        >
          <polyline points={points.join(' ')} fill="none" stroke={ink.boundary} strokeWidth="2" />
          <polyline
            points={points.join(' ')}
            fill="none"
            stroke={ink.route}
            strokeWidth="2.5"
            strokeDasharray={distance + ' ' + (length + 10)}
          />
          {[points[0], points.at(-1), position].map(([x, y], i) => (
            <circle
              key={i}
              cx={x}
              cy={y}
              r={i === 2 ? 5 : 4}
              fill={i === 2 ? ink.label : ink.area}
              stroke={ink.ground}
            />
          ))}
          {[points[0], points.at(-1)].map(([x, y], i) => (
            <text
              key={i}
              x={x > 990 ? x - 14 : x + 14}
              y={y + (i === 0 && Math.abs(points[0][1] - points.at(-1)[1]) < 50 ? 32 : -16)}
              textAnchor={x > 990 ? 'end' : 'start'}
              fill={ink.label}
              fontSize="22"
              stroke={ink.ground}
              strokeWidth="4"
              paintOrder="stroke"
            >
              {stopNames[i]}
            </text>
          ))}
        </svg>
        <div style={{ position: 'absolute', right: 30, top: 24, color: ink.label }}>↑ 北</div>
        <div
          style={{
            position: 'absolute',
            left: 32,
            top: 56,
            width: 270,
            padding: 20,
            background: `linear-gradient(90deg,${ink.ground}f2,${ink.ground}a8 76%,transparent)`,
            borderLeft: '1px solid '+ink.area,
          }}
        >
          <div>从{previous.label}出发</div>
          <h2>到{stop.label}</h2>
          <p>约 {(stop.walk.meters / 1000).toFixed(stop.walk.meters >= 10000 ? 1 : 2)} 公里</p>
          {roads.map((road, i) => (
            <div key={i} style={{ color: Math.abs(progress - road.at) < 0.17 ? ink.label : ink.area }}>
              {road.name}
            </div>
          ))}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

// Shared frame geometry keeps the moving edge and its particles exactly aligned on a seek.
const cityEdge = (p, y, mode) => {
  const envelope = Math.sin(p * Math.PI);
  const wave =
    mode === 'city-arch'
      ? 0.075 * (1 - Math.abs(y * 2 - 1))
      : 0.044 * Math.sin(6.7 * y + 2.2 * p) + 0.022 * Math.sin(13 * y - 3 * p);
  return -0.13 + 1.26 * p + wave * envelope;
};
export function cityPhotoReveal(p, mode) {
  const edge = [];
  for (let j = 0; j <= 36; j++) {
    const y = j / 36;
    edge.push((100 * cityEdge(p, y, mode)).toFixed(2) + '% ' + (100 * y).toFixed(2) + '%');
  }
  return { clipPath: 'polygon(0 0,' + edge.join(',') + ',0 100%)' };
}
export function CityPhotoInk({ p, mode }) {
  const ref = React.useRef(null);
  React.useLayoutEffect(() => {
    const c = ref.current,
      ctx = c.getContext('2d'),
      w = c.width,
      h = c.height;
    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    const strength = Math.sin(p * Math.PI),
      hue = mode === 'city-arch' ? '255,192,100' : '92,225,224';
    for (let pass = 0; pass < 2; pass++) {
      ctx.beginPath();
      for (let j = 0; j <= 80; j++) {
        const y = j / 80,
          x = cityEdge(p, y, mode) * w;
        j ? ctx.lineTo(x, y * h) : ctx.moveTo(x, 0);
      }
      ctx.lineWidth = pass ? 1.4 : 6;
      ctx.strokeStyle = 'rgba(' + hue + ',' + strength * (pass ? 0.78 : 0.12) + ')';
      ctx.stroke();
    }
    for (let j = 0; j < 125; j++) {
      const z = (j * 0.754877666) % 1,
        age = (z + p * 1.7) % 1;
      const y = (j * 0.61803399 + 0.026 * Math.sin(p * 2 + j)) % 1;
      const x = cityEdge(p, y, mode) * w + (z > 0.5 ? 1 : -1) * age * age * (14 + 46 * z);
      ctx.fillStyle = 'rgba(' + (j % 4 ? hue : '255,233,190') + ',' + 0.76 * (1 - age) * strength + ')';
      ctx.beginPath();
      ctx.arc(x, y * h, 0.6 + 1.25 * z, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }, [p, mode]);
  return React.createElement('canvas', {
    ref,
    width: 842,
    height: 510,
    'aria-hidden': true,
    'data-photo-ink': mode,
    style: {
      position: 'absolute',
      inset: 0,
      width: '100%',
      height: '100%',
      zIndex: 5,
      pointerEvents: 'none',
    },
  });
}
