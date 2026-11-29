// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import React, {useLayoutEffect, useRef} from 'react';
import * as T from 'three';

const width = 1280, height = 720;
const project = ([lon, lat]) => new T.Vector3((lon - 104) * .82, 0, 35 - lat);
const ease = t => T.MathUtils.smoothstep(t, 0, 1);

function makeScene(canvas, map) {
  const renderer = new T.WebGLRenderer({canvas, antialias: true});
  renderer.setSize(width, height, false);
  renderer.setClearColor(0x142e39);
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(39, width / height, .02, 400);
  const sky = new T.HemisphereLight(0xeafff8, 0x274747, 1.7);
  const sun = new T.DirectionalLight(0xfff0ce, 2);
  sun.position.set(-20, 18, -15);
  scene.add(sky, sun);

  function region(feature, color, depth, base) {
    const geom = feature.geometry;
    const polygons = geom.type === 'MultiPolygon' ? geom.coordinates : [geom.coordinates];
    const shapeRing = ring => ring.map(([lon, lat]) => new T.Vector2((lon - 104) * .82, lat - 35));
    const shapes = polygons.map(([outer, ...holes]) => {
      const shape = new T.Shape(shapeRing(outer));
      shape.holes = holes.map(hole => new T.Path(shapeRing(hole)));
      return shape;
    });
    const mesh = new T.Mesh(new T.ExtrudeGeometry(shapes, {depth, bevelEnabled:false}),
      new T.MeshStandardMaterial({color}));
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.y = base;
    scene.add(mesh);
    return mesh;
  }
  const land = map.country.features.filter(f => ['MultiPolygon','Polygon'].includes(f.geometry.type));
  land.forEach((f,i) => region(f, [0x316260,0x366b65,0x386963,0x42746d][i % 4], .23, 0));
  const regions = new Map([...land, ...(map.regions?.features ?? [])].map(f => [String(f.properties.adcode), f]));
  const stops = map.series.slice(0, map.series.findIndex(stop => stop.id === map.currentId) + 1);
  const points = stops.map(s => project(s.coords).setY(.36));
  const last = points.length - 1, arrival = points[last], departure = points[Math.max(0,last-1)];
  const currentShapes = [];
  stops.forEach((s,i) => {
    const shapes = regions.has(s.id) ? [regions.get(s.id)] : i === last ? map.districts.features : [];
    for (const f of shapes) {
      const mesh = region(f, i === last ? 0x4de9f1 : 0x59bbaa, .055, .24);
      if (i === last) currentShapes.push(mesh);
    }
  });
  function line(vertices, material) {
    const line = new T.Line(new T.BufferGeometry().setFromPoints(vertices), material);
    scene.add(line);
    return line;
  }
  if (last > 1) line(points.slice(0,last), new T.LineBasicMaterial({color:0xa8ddd2}));
  const distance = Math.max(1,departure.distanceTo(arrival));
  const mid = departure.clone().lerp(arrival,.5);
  mid.y += Math.min(4, distance*.15);
  const curve = new T.QuadraticBezierCurve3(departure,mid,arrival);
  const flight = line(curve.getPoints(120),new T.LineDashedMaterial({color:0x9df8ff,dashSize:distance/55,gapSize:distance/100}));
  flight.computeLineDistances();
  const light = new T.Mesh(new T.SphereGeometry(.08,12,8),new T.MeshBasicMaterial({color:0xedffff}));
  scene.add(light);
  const focus = new T.Vector3(), view = new T.Vector3(), center = new T.Vector3(0,0,1);
  return {
    draw(progress, labels) {
      const approach = ease(progress/.38), travel = ease((progress-.36)/.38), settle = ease((progress-.72)/.24);
      curve.getPoint(travel,light.position);
      flight.geometry.setDrawRange(0, last ? Math.floor(120*travel)+1 : 0);
      light.visible = !!last && progress >= .36;
      currentShapes.forEach(mesh => {mesh.visible = !last || travel > .99;});
      focus.copy(center).lerp(departure,approach).lerp(light.position,travel).lerp(arrival,settle);
      const radius = T.MathUtils.lerp(T.MathUtils.lerp(65,Math.max(8,distance*.9),approach),4.6,settle);
      const tilt = .98 - .30*approach;
      view.set(.12*radius,Math.sin(tilt)*radius,Math.cos(tilt)*radius);
      camera.position.copy(focus).add(view);
      camera.lookAt(focus);
      renderer.render(scene,camera);
      const occupied = [];
      for (let i = labels.length - 1; i >= 0; i--) {
        const label = labels[i], p = points[i].clone().project(camera);
        label.style.display = 'none';
        if ((i === last && last && travel < .99) || p.z > 1 || p.z < -1) continue;
        const x = (p.x + 1) * width / 2, y = (1 - p.y) * height / 2;
        const size = stops[i].name.length * 20 + 6;
        for (const [dx,dy] of [[5,-24],[6,4],[-size-5,-25],[-size-5,6]]) {
          const left = x + dx, top = y + dy, right = left + size, bottom = top + 24;
          if (left < 8 || right > width-8 || top < 12 || bottom > height-115) continue;
          if (occupied.some(b => left < b.right+4 && right > b.left-4 && top < b.bottom+3 && bottom > b.top-3)) continue;
          occupied.push({left,top,right,bottom});
          label.style.display = 'block';
          label.style.left = (left / width * 100) + '%';
          label.style.top = (top / height * 100) + '%';
          break;
        }
      }
    },
    dispose() {
      scene.traverse(object => {object.geometry?.dispose(); object.material?.dispose();});
      renderer.dispose();
    },
  };
}

export function NationalMap({map, elapsed, duration}) {
  const canvas = useRef(), labels = useRef(), model = useRef();
  useLayoutEffect(() => {
    model.current = makeScene(canvas.current,map);
    return () => model.current.dispose();
  }, [map]);
  useLayoutEffect(() => model.current.draw(elapsed/duration,Array.from(labels.current.children)), [map,elapsed,duration]);
  return <>
    <canvas ref={canvas} data-national-map="3d" style={{width:'100%',height:'100%'}}/>
    <div ref={labels}>{map.series.slice(0,map.series.findIndex(s=>s.id===map.currentId)+1).map(s =>
      <span key={s.id} style={{position:'absolute',fontSize:19,color:'#ddfffb',textShadow:'0 1px 4px #09232b'}}>{s.name}</span>)}</div>
  </>;
}
