// SPDX-License-Identifier: Apache-2.0
import React, { useLayoutEffect, useRef, useState } from 'react';
import { continueRender, delayRender } from 'remotion';
import * as T from 'three';
import { demBase64 } from './terrain/national-terrain-data.js';
import { project, framing, smooth, mix, sag } from './flight-geometry.mjs';

const size = { position: 'absolute', inset: 0, width: '100%', height: '100%' };
const light = '#fff5df',
  gold = '#ffd989',
  silver = '#e3f2ff';
const serif = '"Songti SC","STSong","Noto Serif CJK SC",serif';
const dem = new Uint16Array(Uint8Array.from(atob(demBase64), (c) => c.charCodeAt(0)).buffer);
export const nationalElevations = dem;
let terrain;
function surface() {
  if (terrain) return terrain;
  const geo = new T.PlaneGeometry(64, 52, 640, 520);
  for (let i = 0; i < dem.length; i++)
    geo.attributes.position.setXYZ(
      i,
      ...project(72 + (i % 641) / 10, 55 - Math.floor(i / 641) / 10, dem[i] * 0.000215),
    );
  geo.computeVertexNormals();
  terrain = geo;
  return geo;
}

// Encode boundaries and the two sets of visited cities separately on the DEM grid.
// The index is local to this map. Geometry is shared between editions, colours are not.
function plates(map) {
  const canvas = document.createElement('canvas');
  canvas.width = 4096;
  canvas.height = 3328;
  const ctx = canvas.getContext('2d');
  const polygons = new Map();
  function outline(feature) {
    if (polygons.has(feature)) return polygons.get(feature);
    const { type, coordinates } = feature.geometry;
    const path = new Path2D();
    const rings =
      type === 'MultiPolygon' ? coordinates.flat() : type === 'LineString' ? [coordinates] : coordinates;
    for (const ring of rings) {
      ring.forEach(([lon, lat], i) => path[i ? 'lineTo' : 'moveTo']((lon - 72) * 64, (55 - lat) * 64));
      if (type.endsWith('Polygon')) path.closePath();
    }
    polygons.set(feature, path);
    return path;
  }
  ctx.fillStyle = '#000';
  for (const f of map.country.features) {
    if (f.geometry.type.endsWith('Polygon')) ctx.fill(outline(f), 'evenodd');
  }
  const regions = new Map(
    [...map.country.features, ...(map.regions?.features ?? [])].map((f) => [String(f.properties.adcode), f]),
  );
  ctx.globalCompositeOperation = 'lighter';
  for (const stop of map.series) {
    const current = stop.id === map.currentId;
    const items = regions.has(stop.id) ? [regions.get(stop.id)] : current ? map.districts.features : [];
    ctx.fillStyle = current ? '#0000ff' : '#00c500';
    for (const f of items) ctx.fill(outline(f), 'evenodd');
  }
  ctx.lineJoin = 'round';
  for (const f of map.country.features) {
    const line = !f.geometry.type.endsWith('Polygon');
    ctx.lineWidth = line ? 5 : 1.8;
    ctx.strokeStyle = line ? '#ff0000' : '#770000';
    ctx.stroke(outline(f));
  }
  const mask = new T.CanvasTexture(canvas);
  mask.anisotropy = 4;
  return mask;
}

function relief(canvas, map, terrainInk, live = false) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setSize(1920, 1080, false);
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-1, 1, 0.5625, -0.5625, 0.1, 250);
  const texture = plates(map);
  const material = new T.ShaderMaterial({
    uniforms: {
      plates: { value: texture }, arrival: { value: 0 },
      ...(terrainInk ? {
        ground: { value: terrainInk.base }, inset: { value: terrainInk.focus },
        insetUV: { value: terrainInk.extent }, approachMix: { value: 0 },
      } : {}),
    },
    defines: terrainInk ? { TERRAIN_INK: 1 } : live ? { SHARED_DEM: 1 } : {},
    vertexShader: `
      varying vec2 st;
      varying vec3 normalWorld;
      varying float altitude;
      void main() {
        st=uv; normalWorld=normal; altitude=position.y;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader: `
      varying vec2 st;
      varying vec3 normalWorld;
      varying float altitude;
      uniform sampler2D plates;
      uniform float arrival;
      #ifdef TERRAIN_INK
        uniform sampler2D ground, inset;
        uniform vec4 insetUV;
        uniform float approachMix;
      #endif
      void main() {
        vec4 bits=texture2D(plates,st);
        if(bits.a < .12) discard;
        float side=dot(normalize(normalWorld), normalize(vec3(-.85,.68,-.61))) - .53;
        #ifdef TERRAIN_INK
        vec2 q=(st-insetUV.xy)/insetUV.zw;
        vec2 edge=min(q,1.-q);
        vec3 color=mix(texture2D(ground,st).rgb,texture2D(inset,q).rgb,
                       smoothstep(.005,.18,min(edge.x,edge.y))*approachMix);
        color*=.93+clamp(side,-.38,.52)*.31;
        color=mix(color,vec3(.72,.87,.93),bits.g*.68);
        color=mix(color,vec3(1.,.70,.29),bits.b*arrival*.84);
        color=mix(color,vec3(.86,.93,.98),bits.r*.71);
        #elif defined(SHARED_DEM)
        vec3 color=mix(vec3(.173,.341,.47),vec3(.72,.849,.924),min(altitude*.91,1.));
        color*=.93+clamp(side,-.38,.52)*.31;
        color=mix(color,vec3(.72,.87,.93),bits.g*.68);
        color=mix(color,vec3(1.,.70,.29),bits.b*arrival*.84);
        color=mix(color,vec3(.86,.93,.98),bits.r*.71);
        #else
        vec3 color=mix(vec3(.077,.258,.45),vec3(.57,.76,.97),min(altitude*.85,1.));
        color+=clamp(side,-.34,.56)*vec3(.35,.41,.46);
        color=mix(color,vec3(.48,.70,.91),bits.g*.77);
        color=mix(color,vec3(.98,.65,.25),bits.b*arrival*.9);
        color=mix(color,vec3(.79,.9,1.),bits.r*.80);
        #endif
        gl_FragColor=vec4(color,smoothstep(.12,.6,bits.a));
      }`,
  });
  scene.add(new T.Mesh(surface(), material));
  const pins = map.series.map(({ coords: [x, y] }) => {
    const index = Math.round((55 - y) * 10) * 641 + Math.round((x - 72) * 10);
    return new T.Vector3(...project(x, y, (dem[index] || 0) * 0.000215 + 0.04));
  });
  // The first city has no previous pin. Draw an incoming sweep without
  // inventing another stop in the ledger, the labels or the footage.
  const approach = pins.at(-2) ?? pins[0].clone().add(new T.Vector3(-48, 0, 0));
  return {
    draw(p, depart) {
      const view = framing(approach.toArray(), pins.at(-1).toArray(), p, depart);
      const center = new T.Vector3(...view.center);
      camera.position.copy(center).addScaledVector(new T.Vector3(...view.axis), 92);
      camera.lookAt(center);
      camera.zoom = 2 / view.width;
      camera.updateProjectionMatrix();
      material.uniforms.arrival.value = pins.length === 1 ? 1 : smooth((view.flight - 0.72) / 0.27);
      if (terrainInk) material.uniforms.approachMix.value = smooth((view.zoom - .1) / .65);
      renderer.render(scene, camera);
      const onScreen = (pin) => {
        const q = pin.clone().project(camera);
        return [(q.x + 1) * 640, (1 - q.y) * 360];
      };
      return { ...view, points: pins.map(onScreen), departure: onScreen(approach) };
    },
    dispose() {
      texture.dispose();
      material.dispose();
      renderer.dispose();
    },
  };
}

function line(ctx, points, color, thickness) {
  ctx.beginPath();
  for (const [x, y] of points) ctx.lineTo(x, y);
  ctx.strokeStyle = color;
  ctx.lineWidth = thickness;
  ctx.stroke();
}
function dot(ctx, x, y, r, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}
function name(ctx, text, x, y, font, color, max = 300) {
  ctx.save();
  ctx.font = font;
  ctx.textAlign = 'center';
  ctx.fillStyle = color;
  ctx.shadowColor = '#020a17';
  ctx.shadowBlur = 8;
  ctx.fillText(text, x, y, max);
  ctx.restore();
}
function heading(ctx, city, style, p) {
  ctx.save();
  line(
    ctx,
    [
      [66, 135],
      [106, 135],
    ],
    gold,
    1.3,
  );
  name(ctx, [...style.seriesTitle].join(' '), 212, 142, '600 19px ' + serif, light, 198);
  name(ctx, city.name, 193, 278, '900 ' + Math.min(126, 268 / city.name.length) + 'px ' + serif, light, 268);
  if (style.seal) {
    ctx.fillStyle = '#b84128';
    ctx.fillRect(332, 233, 40, 46);
    ctx.strokeStyle = '#ffc891';
    ctx.strokeRect(335, 236, 34, 40);
    const sign = style.seal;
    const half = Math.ceil(sign.length / 2);
    for (let i = 0; i < 2; i++)
      name(ctx, sign.slice(i * half, (i + 1) * half), 352, 253 + 16 * i, '700 16px ' + serif, light, 29);
  }
  if (city.nameEn)
    name(ctx, [...city.nameEn.toUpperCase()].join('  '), 205, 343, '600 21px Georgia,serif', light, 274);
  // The colophon repeats the tangent of the flight in miniature.
  for (const y of [456, 461, 470])
    line(
      ctx,
      [
        [60, y],
        [363, y],
      ],
      '#c9a673',
      1,
    );
  for (let i = 0; i < 3; i++) {
    const x = 64 + 98 * i;
    const point = (t) => [x + t * 98, 456 - sag(t) * 0.158];
    line(
      ctx,
      Array.from({ length: 65 }, (_, k) => point(k / 64)),
      gold,
      1.35,
    );
    for (let j = 1; j < 10; j++) line(ctx, [point(j / 10), [x + j * 9.8, 455]], '#af905c', 0.7);
    const t = p * 9 - i;
    if (t >= 0 && t < 1) {
      ctx.shadowBlur = 16;
      ctx.shadowColor = gold;
      dot(ctx, ...point(t), 3, light);
      ctx.shadowBlur = 0;
    }
  }
  ctx.restore();
}

function history(ctx, points, series) {
  const occupied = [];
  for (let i = 1; i < points.length - 1; i++) {
    const [x, y] = points[i - 1],
      [u, v] = points[i];
    const h = Math.min(66, Math.hypot(x - u, y - v) * 0.175);
    line(
      ctx,
      Array.from({ length: 49 }, (_, k) => [
        mix(x, u, k / 48),
        mix(y, v, k / 48) - (h * 4 * k * (48 - k)) / 2304,
      ]),
      '#c8e4ff91',
      1.14,
    );
  }
  const previous = points.length - 2;
  for (let i = previous; i >= 0; i--) {
    const [x, y] = points[i],
      label = series[i].name;
    const w = label.length * 23 + 10;
    ctx.save();
    ctx.shadowBlur = 11;
    ctx.shadowColor = '#c3ebff';
    dot(ctx, x, y, 3.6, light);
    ctx.restore();
    const direction = x > 920 ? 1 : -1;
    const options = [];
    for (const sign of [direction, -direction])
      for (const [dx, dy] of [
        [70, -53],
        [62, 54],
        [106, -19],
        [75, 19],
        [28, -98],
        [28, 98],
        [124, 86],
        [126, -97],
        [128, 128],
        [144, -130],
      ]) {
        const a = x + dx * sign,
          b = y + dy;
        if (a < 410 + w / 2 || a > 1248 - w / 2 || b < 48 || b > 548) continue;
        if (occupied.some(([c, d, l]) => Math.abs(a - c) < (l + w) / 2 + 16 && Math.abs(b - d) < 40))
          continue;
        if (points.some(([c, d]) => Math.abs(a - c) < w / 2 + 13 && Math.abs(b - d) < 27)) continue;
        options.push([a, b, sign]);
      }
    if (!options.length) continue;
    const [a, b, sign] = options[0];
    occupied.push([a, b, w]);
    line(
      ctx,
      [
        [x, y],
        [a - sign * (w / 2 + 14), b],
        [a - (sign * w) / 2, b],
      ],
      '#dbecffbf',
      1,
    );
    name(
      ctx,
      label,
      a,
      b + 8,
      (i === previous ? 'bold 30px ' : '500 22px ') + serif,
      i === previous ? gold : silver,
      w + 7,
    );
  }
}

function paint(overlay, map, style, p, depart, { points, departure, zoom, flight, span, width }) {
  const ctx = overlay.getContext('2d');
  ctx.setTransform(1.5, 0, 0, 1.5, 0, 0);
  ctx.clearRect(0, 0, 1280, 720);
  const first = points.length - 2;
  const exit = 1 - smooth((p - depart + 0.065) / 0.115);
  if (exit > 0) {
    ctx.globalAlpha = exit;
    heading(ctx, map.series.at(-1), style, p);
    history(ctx, points, map.series);
    ctx.globalAlpha = 1;
  }
  const a = departure,
    b = points[first + 1];
  const distance = Math.hypot(a[0] - b[0], a[1] - b[1]);
  const lift = mix(Math.max(21, distance * 0.29), (228 * span) / width, zoom);
  // Raise the arc perpendicular to the projected chord, including north/south flights.
  const direction = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const position = (t) => {
    const offset = (sag(t) * lift) / 228;
    return [
      mix(a[0], b[0], t) + Math.sin(direction) * offset,
      mix(a[1], b[1], t) - Math.cos(direction) * offset,
    ];
  };
  const path = Array.from({ length: 121 }, (_, k) => position(k / 120));
  ctx.save();
  if (flight > 0) {
    ctx.globalAlpha = smooth(flight * 5);
    ctx.setLineDash([4, 6]);
    line(ctx, path, '#ffe4a0cc', 1.4);
    ctx.setLineDash([]);
    ctx.shadowBlur = 13;
    ctx.shadowColor = '#ffae37';
    const trace = [...path.slice(0, Math.ceil(flight * 120)), position(flight)];
    line(ctx, trace, '#e88c2c8c', 5.8);
    line(ctx, trace, '#ffe096', 2.9);
    if (flight < 1) dot(ctx, ...position(flight), 6.8, '#fff8dc');
  }
  ctx.restore();
  ctx.save();
  ctx.globalAlpha = 1 - smooth((p - 0.875) / 0.082);
  for (const [i, [x, y]] of [a, b].entries()) {
    if (i === 0 && first < 0) continue;
    if (i === 1 && flight < 0.9) continue;
    ctx.save();
    ctx.shadowBlur = 20;
    ctx.shadowColor = gold;
    dot(ctx, x, y, 10, '#ffcd75bb');
    dot(ctx, x, y, 7, '#162339');
    dot(ctx, x, y, 4.1, light);
    ctx.restore();
    if (!i && exit > 0.45) continue;
    const item = map.series[first + i],
      en = i ? item.nameEn : style.originEn || item.nameEn;
    const sx = Math.max(108, Math.min(1172, x + (i ? 1 : -1) * (82 - 28 * zoom)));
    const sy = Math.max(60, Math.min(520, y + (i ? 1 : -1) * (38 + 24 * zoom)));
    name(ctx, item.name, sx, sy, 'bold 36px ' + serif, i ? gold : light, 200);
    if (en) name(ctx, [...en.toUpperCase()].join(' '), sx, sy + 25, '600 14px Georgia,serif', light, 184);
  }
  ctx.restore();
  overlay.dataset.flight = flight.toFixed(4);
  overlay.dataset.chord = [...a, ...b, ...position(0.5)].map((v) => v.toFixed(2)).join(',');
}

function stars(canvas) {
  const ctx = canvas.getContext('2d');
  let seed = 41;
  const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  for (let i = 0; i < 1750; i++)
    dot(
      ctx,
      1920 * random(),
      1080 * random(),
      0.24 + 1.3 * random() ** 4,
      'rgba(174,215,255,' + (0.08 + random() * 0.43) + ')',
    );
}

// The offline player uses exactly the same projection, flight and typography
// as the timeline renderer. Higher detail cartography is optional.
export function createLiveFlight(land, lines, map, style, images) {
  let ink;
  if (images) {
    const [x, y, u, v] = images.bounds;
    const texture = (img) => {
      const t = new T.CanvasTexture(img);
      t.anisotropy = 4;
      return t;
    };
    ink = {
      base: texture(images.base), focus: texture(images.focus),
      extent: new T.Vector4((x - 72)/64, (y - 3)/52, (u - x)/64, (v - y)/52),
    };
  }
  const view = relief(land, map, ink, true);
  const depart = Math.min(0.56, Math.max(0.18, style.depart ?? 0.39));
  return (progress) => {
    const p = Math.min(1, Math.max(0, progress));
    paint(lines, map, style, p, depart, view.draw(p, depart));
    lines.dataset.progress = p.toFixed(4);
  };
}

export function ReliefFlight({ map, style, progress }) {
  const sky = useRef(),
    land = useRef(),
    lines = useRef(),
    atlas = useRef();
  const [handle] = useState(() => delayRender('Build relief flight'));
  useLayoutEffect(() => {
    stars(sky.current);
    const view = relief(land.current, map);
    atlas.current = view;
    continueRender(handle);
    return () => view.dispose();
  }, [map]);
  useLayoutEffect(() => {
    const p = Math.min(1, Math.max(0, progress)),
      depart = Math.min(0.56, Math.max(0.18, style.depart ?? 0.39));
    const view = atlas.current.draw(p, depart);
    paint(lines.current, map, style, p, depart, view);
    lines.current.dataset.progress = p.toFixed(4);
  }, [map, style, progress]);
  return (
    <div
      data-relief-flight=""
      style={{
        ...size,
        background: 'radial-gradient(ellipse farthest-side at 67% 37%, #124b79, #061831 73%, #020817)',
      }}
    >
      <canvas ref={sky} width="1920" height="1080" style={size} />
      <canvas ref={land} data-national-map="3d" style={size} />
      <canvas ref={lines} data-footprints={map.series.length} width="1920" height="1080" style={size} />
      <div style={{ ...size, background: 'linear-gradient(0deg,#030e21d9,transparent 25%)' }} />
    </div>
  );
}
