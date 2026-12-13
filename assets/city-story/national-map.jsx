// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useLayoutEffect, useRef, useState} from 'react';
import {continueRender, delayRender} from 'remotion';
import * as T from 'three';
// Shared national relief: a 0.1° elevation grid and a shaded, country-masked colour map (see terrain/ATTRIBUTION.md).
// Both live in a plain JS module as base64, so esbuild and Remotion's webpack bundle them the same way
// and the preview works from file:// where fetch and cross-origin WebGL textures fail.
import {terrainImage, demBase64} from './terrain/national-terrain-data.js';
import {routeInk} from './route-palette.js';

const ink = routeInk.local;
const width = 1280, height = 720;
const COLS = 641, ROWS = 521, RELIEF = 4100;
const dem = new Uint16Array(Uint8Array.from(atob(demBase64), c => c.charCodeAt(0)).buffer);
const project = ([lon, lat]) => new T.Vector3((lon - 104) * .82, 0, 35 - lat);
const ease = t => T.MathUtils.smoothstep(t, 0, 1);
const mix = (a, b, t) => a + (b - a) * t;

function elevation(lon, lat) {
  const x = Math.min(COLS - 1.001, Math.max(0, (lon - 72) * 10)),
    y = Math.min(ROWS - 1.001, Math.max(0, (55 - lat) * 10));
  const j = Math.floor(y) * COLS + Math.floor(x), fx = x % 1, fy = y % 1;
  return mix(mix(dem[j], dem[j + 1], fx), mix(dem[j + COLS], dem[j + COLS + 1], fx), fy) / RELIEF;
}
// A point on the relief at the given [lon, lat], lifted a little so lines and pins sit on top of it.
function place(coords, lift = 0) {
  const point = project(coords);
  point.y = elevation(coords[0], coords[1]) + lift;
  return point;
}

// The grid and texture are identical for every film, so build them once and share them between scenes.
let shared;
function terrainAssets() {
  if (shared) return shared;
  const geometry = new T.PlaneGeometry(64 * .82, 52, COLS - 1, ROWS - 1);
  geometry.rotateX(-Math.PI / 2);
  const pos = geometry.attributes.position;
  for (let i = 0; i < pos.count; i++) pos.setXYZ(i, pos.getX(i), dem[i] / RELIEF, pos.getZ(i) + 6);
  geometry.computeVertexNormals();
  geometry.userData.shared = true;
  const state = {geometry, loaded: false};
  state.ready = new Promise(resolve => {
    state.texture = new T.TextureLoader().load(terrainImage, () => { state.loaded = true; resolve(); }, undefined, resolve);
  });
  state.texture.colorSpace = T.SRGBColorSpace;
  state.texture.anisotropy = 8;
  shared = state;
  return state;
}

function makeScene(canvas, map, leg) {
  const assets = terrainAssets();
  const renderer = new T.WebGLRenderer({canvas, antialias: true});
  renderer.setSize(width, height, false);
  renderer.setClearColor(ink.ground);
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(39, width / height, .02, 400);

  // The oblique light follows DEM normals, lifting ridges without bleaching the lowlands.
  const landMaterial = new T.ShaderMaterial({
    uniforms: {relief: {value: assets.texture}, contourFrequency: {value: leg ? 110 : 18}},
    vertexShader: `
      varying vec2 terrainUV;
      varying float altitude;
      varying vec3 terrainNormal;
      void main() {
        terrainUV = uv;
        altitude = position.y;
        terrainNormal = normal;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec2 terrainUV;
      varying float altitude;
      varying vec3 terrainNormal;
      uniform sampler2D relief;
      uniform float contourFrequency;
      void main() {
        vec4 texel = texture2D(relief, terrainUV);
        if (texel.a < .45) discard;
        float light = sqrt(dot(texel.rgb, vec3(.25, .60, .15)));
        float reliefLine = altitude * contourFrequency;
        float spacing = max(fwidth(reliefLine), .015);
        float contour = 1. - smoothstep(0., spacing, abs(fract(reliefLine + .5) - .5));
        contour *= smoothstep(.005, .07, altitude) * (1. - smoothstep(.25, 1., spacing));
        float sidelight = dot(normalize(terrainNormal), normalize(vec3(.44,.26,-.69)));
        float slope = clamp(1. - terrainNormal.y, 0., 1.);
        vec3 color = mix(vec3(.026,.057,.15), vec3(.244,.468,.848), pow(light, 1.28));
        color += clamp(sidelight - .23, -.55, .74) * vec3(.38,.42,.53) * (.33 + .67 * smoothstep(0.,.06,slope));
        color += vec3(.52,.46,.34) * smoothstep(.62,.95,sidelight) * smoothstep(.15,.8,altitude);
        gl_FragColor = vec4(color + contour * vec3(.12,.14,.21), 1.);
      }`,
  });
  const land = new T.Mesh(assets.geometry, landMaterial);
  land.visible = assets.loaded;
  scene.add(land);
  const floor = new T.Mesh(new T.PlaneGeometry(350, 350), new T.MeshBasicMaterial({color: 0x020719}));
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -.16;
  const grid = new T.GridHelper(240, 120, 0x182955, 0x0b1937);
  grid.position.y = -.14;
  scene.add(floor, grid);

  // Highlight a region by laying its outline on the relief; it is drawn over the terrain so a mountain never hides it.
  function drape(feature, color, lift, opacity=.85) {
    const geom = feature.geometry;
    const polygons = geom.type === 'MultiPolygon' ? geom.coordinates : [geom.coordinates];
    const ring = r => r.map(([lon, lat]) => new T.Vector2((lon - 104) * .82, lat - 35));
    const shapes = polygons.map(([outer, ...holes]) => {
      const shape = new T.Shape(ring(outer));
      shape.holes = holes.map(hole => new T.Path(ring(hole)));
      return shape;
    });
    const fill = new T.ShapeGeometry(shapes);
    fill.rotateX(-Math.PI / 2);
    const at = fill.attributes.position;
    for (let i = 0; i < at.count; i++) at.setY(i, elevation(at.getX(i) / .82 + 104, 35 - at.getZ(i)) + lift);
    const group = new T.Group();
    const area = new T.Mesh(fill, new T.MeshBasicMaterial({
      color, transparent: true, opacity, side: T.DoubleSide, depthTest: false, depthWrite: false,
    }));
    area.renderOrder = 2;
    group.add(area);
    for (const [outer] of polygons) {
      const edge = new T.LineLoop(
        new T.BufferGeometry().setFromPoints(outer.map(p => place(p, lift + .03))),
        new T.LineBasicMaterial({color: 0xeaf6ff, depthTest: false}));
      edge.renderOrder = 3;
      group.add(edge);
    }
    scene.add(group);
    return group;
  }
  // Walk along the surface so a long leg follows the ground instead of cutting through hills.
  function surfaceLine(a, b, color, lift) {
    const points = Array.from({length: 56}, (_, k) => place([mix(a[0], b[0], k / 55), mix(a[1], b[1], k / 55)], lift));
    scene.add(new T.Line(new T.BufferGeometry().setFromPoints(points), new T.LineBasicMaterial({color})));
  }

  const landFeatures = map.country.features.filter(f => ['MultiPolygon', 'Polygon'].includes(f.geometry.type));
  const regions = new Map([...landFeatures, ...(map.regions?.features ?? [])].map(f => [String(f.properties.adcode), f]));
  const stops = leg || map.series.slice(0, map.series.findIndex(stop => stop.id === map.currentId) + 1);
  const bounds = new T.Box3();
  if (leg) {
    const hit = document.createElement('canvas').getContext('2d');
    for (const feature of map.districts.features) {
      const geometry = feature.geometry;
      const polygons = geometry.type === 'MultiPolygon' ? geometry.coordinates : [geometry.coordinates];
      const path = new Path2D();
      for (const polygon of polygons) for (const ring of polygon) {
        ring.forEach(([lon,lat],i) => i ? path.lineTo(lon,lat) : path.moveTo(lon,lat));
        path.closePath();
      }
      const visited = leg.some(s => hit.isPointInPath(path, ...s.coords, 'evenodd'));
      bounds.expandByObject(drape(feature, ink.area, .015, visited ? .58 : .035));
    }
    surfaceLine(leg[0].coords,leg[1].coords,ink.route,.08);
  }
  const points = stops.map(s => place(s.coords, .07));
  const last = points.length - 1, arrival = points[last], departure = points[Math.max(0, last - 1)];
  const currentShapes = [];
  if (!leg) stops.forEach((s, i) => {
    const shapes = regions.has(s.id) ? [regions.get(s.id)] : i === last ? map.districts.features : [];
    for (const f of shapes) {
      const group = drape(f, i === last ? ink.area : 0x83b7ff, .065);
      if (i === last) currentShapes.push(group);
    }
  });
  for (let i = 1; i < last; i++) surfaceLine(stops[i - 1].coords, stops[i].coords, routeInk.history, .105);
  const distance = Math.max(1, departure.distanceTo(arrival));
  const mid = departure.clone().lerp(arrival, .5);
  mid.y = Math.max(departure.y, arrival.y) + Math.min(4, distance * .15) + .3;
  const curve = new T.QuadraticBezierCurve3(departure, mid, arrival);
  const segments = 120, sides = 8;
  const flight = new T.Line(new T.BufferGeometry().setFromPoints(curve.getPoints(segments)),
    new T.LineDashedMaterial({color: routeInk.flight, dashSize: distance / 55, gapSize: distance / 100}));
  flight.computeLineDistances();
  scene.add(flight);
  // Keep only the head of the flight luminous. The dashed track remains behind it.
  const comet = !leg && last > 0 && new T.Mesh(
    new T.TubeGeometry(curve, segments, distance * .0039, sides, false),
    new T.MeshBasicMaterial({color: 0xc8e4ff, depthTest: false, transparent: true, opacity: .88}));
  if (comet) {
    comet.renderOrder = 7;
    scene.add(comet);
  }
  const light = new T.Mesh(new T.SphereGeometry(.08, 12, 8), new T.MeshBasicMaterial({color: routeInk.highlight}));
  scene.add(light);
  if (leg) for (const [i, point] of points.entries()) {
    const pin = new T.Mesh(new T.SphereGeometry(.009,16,8), new T.MeshBasicMaterial({color:i ? ink.label : ink.area,depthTest:false}));
    pin.position.copy(point); pin.renderOrder=5; scene.add(pin);
  }
  const cityCenter = bounds.getCenter(new T.Vector3()), extent = bounds.getSize(new T.Vector3());
  const focus = new T.Vector3(), view = new T.Vector3(), center = new T.Vector3(0, 0, 1);
  return {
    draw(progress, labels) {
      land.visible = assets.loaded;
      const approach = ease(progress / .38), travel = ease((progress - .36) / .38), settle = ease((progress - .72) / .24);
      curve.getPoint(travel, light.position);
      const head = Math.floor(segments * travel);
      flight.geometry.setDrawRange(0, last ? head + 1 : 0);
      if (comet) {
        const tail = Math.max(0, head - 14);
        comet.visible = travel > 0 && travel < 1;
        // Each tube section has two indexed triangles per side.
        comet.geometry.setDrawRange(tail * sides * 6, (head - tail) * sides * 6);
      }
      light.visible = !!last && progress >= .36;
      currentShapes.forEach(group => {group.visible = !last || travel > .99;});
      focus.copy(center).lerp(departure, approach).lerp(light.position, travel).lerp(arrival, settle);
      let radius = T.MathUtils.lerp(T.MathUtils.lerp(65, Math.max(8, distance * .9), approach), 4.6, settle);
      if (leg) {
        const u=ease((progress-.22)/.72);
        focus.copy(cityCenter).lerp(departure.clone().lerp(arrival,.5), u*.72);
        radius=mix(Math.max(.14,extent.x*1.1,extent.z*1.55),Math.max(.17,extent.z*.38,departure.distanceTo(arrival)*1.8),u);
        flight.visible=false; light.visible=false;
      }
      const tilt = leg ? 1.05 : .98 - .30 * approach;
      view.set(.12 * radius, Math.sin(tilt) * radius, Math.cos(tilt) * radius);
      camera.position.copy(focus).add(view);
      camera.lookAt(focus);
      renderer.render(scene, camera);
      const occupied = leg ? [{left: 0, top: 0, right: 110 + stops.reduce((w, s) => w + s.name.length * 27, 0), bottom: 74}] : [];
      for (let i = labels.length - 1; i >= 0; i--) {
        const label = labels[i], p = points[i].clone().project(camera);
        label.style.display = 'none';
        if ((!leg && i === last && last && travel < .99) || p.z > 1 || p.z < -1) continue;
        const x = (p.x + 1) * width / 2, y = (1 - p.y) * height / 2;
        const size = stops[i].name.length * 24 + 6;
        for (const [dx, dy] of [[5, -30], [6, 4], [-size - 5, -30], [-size - 5, 6]]) {
          const left = x + dx, top = y + dy, right = left + size, bottom = top + 26;
          if (left < 8 || right > width - 8 || top < 12 || bottom > height - 115) continue;
          if (occupied.some(b => left < b.right + 4 && right > b.left - 4 && top < b.bottom + 3 && bottom > b.top - 3)) continue;
          occupied.push({left, top, right, bottom});
          label.style.display = 'block';
          label.style.left = (left / width * 100) + '%';
          label.style.top = (top / height * 100) + '%';
          break;
        }
      }
    },
    dispose() {
      // The terrain grid is shared with other scenes; everything else belongs to this one.
      scene.traverse(object => {
        if (!object.geometry?.userData?.shared) object.geometry?.dispose();
        object.material?.dispose();
      });
      renderer.dispose();
      if (leg) renderer.forceContextLoss();
    },
  };
}

export function NationalMap({map, elapsed, duration, leg}) {
  const canvas = useRef(), labels = useRef(), model = useRef(), latest = useRef();
  // A frame is only captured once the relief texture has been decoded.
  const [handle] = useState(() => delayRender('Load national terrain texture'));
  useLayoutEffect(() => {
    let finished = false;
    const finish = () => {
      if (!finished) { finished = true; continueRender(handle); }
    };
    const scene = makeScene(canvas.current, map, leg);
    model.current = scene;
    terrainAssets().ready.then(() => {
      if (model.current === scene && latest.current) scene.draw(...latest.current);
      finish();
    });
    return () => {
      finish();
      scene.dispose();
      if (model.current === scene) model.current = null;
    };
  }, [map, leg]);
  useLayoutEffect(() => {
    latest.current = [elapsed / duration, Array.from(labels.current.children)];
    model.current?.draw(...latest.current);
  }, [map, leg, elapsed, duration]);
  return <>
    <canvas ref={canvas} data-national-map="3d" style={{width: '100%', height: '100%'}}/>
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none',
      background: 'linear-gradient(0deg,#03101dbb,transparent 28%)'}}/>
    <div ref={labels}>{(leg || map.series.slice(0, map.series.findIndex(s => s.id === map.currentId) + 1)).map(s =>
      <span key={s.id} style={{position: 'absolute', fontSize: 22, fontWeight: 600, letterSpacing: 1.2,
        lineHeight: '26px', whiteSpace: 'nowrap', color: '#fff', textShadow: '0 1px 5px #061425,0 0 3px #061425'}}>{s.name}</span>)}</div>
  </>;
}
