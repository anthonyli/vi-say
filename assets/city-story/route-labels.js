import { routeInk } from './route-palette.js';
import ink from './local-map-style.json';
const geo = window.cityModel.annotations;
export const places = geo.landmarks;
export function annotate(
  ctx,
  project,
  ground,
  stops,
  points,
  index,
  mode,
  range,
  portion = 1,
  hits = null,
  trail = null,
) {
  const wide = mode === 'wide' || mode === 'districts',
    free = mode === 'free',
    used = [],
    W = 1280,
    H = 720;
  const contour = window.cityModel.terrain.surface === 'contour';
  const visibleNames = new Set();
  const lines = (path, col, width) => {
    ctx.beginPath();
    let count = 0;
    for (const p of path) {
      if (p[2] < -1 || p[2] > 1 || Math.abs(p[0]) > 6500 || Math.abs(p[1]) > 4800) {
        count = 0;
        continue;
      }
      if (count++) ctx.lineTo(p[0], p[1]);
      else ctx.moveTo(p[0], p[1]);
    }
    ctx.strokeStyle = col;
    ctx.lineWidth = width;
    ctx.stroke();
  };
  function dot(p, color, r) {
    ctx.beginPath();
    ctx.arc(p[0], p[1], r, 0, 2 * Math.PI);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = ink.label;
    ctx.lineWidth = 1.7;
    ctx.stroke();
  }
  function ok(p) {
    return p[2] < 1 && p[2] > -1 && p[0] > 5 && p[0] < 1275 && p[1] > 16 && p[1] < 680;
  }
  function tag(p, name, kind, offsets, target = null) {
    if (!ok(p) || visibleNames.has(name)) return false;
    const road = kind === 'road',
      now = kind === 'now';
    ctx.font = (contour ? '500 20px' : road ? '550 20px' : '650 22px') + ' "PingFang SC",sans-serif';
    const w = ctx.measureText(name).width + (road ? 10 : 20),
      h = road ? 25 : 35;
    for (const [dx, dy] of offsets) {
      let x = p[0] + dx - (dx < 0 ? w : 0),
        y = p[1] + dy - h / 2;
      if (
        x < 8 ||
        x + w > W - 8 ||
        y < 12 ||
        y + h > (free ? H - 8 : 591) ||
        used.some((a) => x < a[2] + 4 && x + w > a[0] - 4 && y < a[3] + 4 && y + h > a[1] - 4)
      )
        continue;
      if (mode === 'near' && (x + w > 383 || y > 440 || y < 79)) continue;
      // Keep labels clear of the route card (left column) while the camera is travelling.
      if (mode === 'flight' && trail && x < 345 && y + h > 100 && y < 430) continue;
      used.push([x, y, x + w, y + h]);
      visibleNames.add(name);
      if (hits && target !== null) hits.push({ x, y, w, h, target });
      if (contour) {
        const tx=x+5, ty=y+(road ? 20 : 24);
        if (!road) lines([p, [dx<0 ? x+w : x, y+h/2, p[2]]], ink.boundary, .9);
        ctx.strokeStyle=ink.ground; ctx.lineWidth=2.5; ctx.lineJoin='round';
        ctx.strokeText(name,tx,ty);
        ctx.fillStyle=ink.label; ctx.fillText(name,tx,ty);
      } else if (road) {
        ctx.strokeStyle = ink.label;
        ctx.lineWidth = 4.8;
        ctx.lineJoin = 'round';
        ctx.strokeText(name, x + 5, y + 20);
        ctx.fillStyle = ink.ground;
        ctx.fillText(name, x + 5, y + 20);
      } else {
        lines([p, [dx < 0 ? x + w : x, y + h / 2, p[2]]], now ? ink.route : ink.boundary, 1.7);
        ctx.fillStyle = now ? ink.relief + 'f5' : kind === 'building' ? ink.label + 'f5' : ink.ground + 'e8';
        ctx.beginPath();
        ctx.roundRect(x, y, w, h, 6);
        ctx.fill();
        ctx.fillStyle = kind === 'building' ? ink.ground : ink.label;
        ctx.fillText(name, x + 10, y + 25);
      }
      return true;
    }
    return false;
  }
  // On a satellite overview, let the relief and settlements establish the geography.
  const landscape = (window.cityModel.terrain.surface === 'satellite' || contour) && (wide || (free && range > 550));
  const end = contour && landscape ? stops.length-1 : landscape ? 0 : wide ? stops.length - 1 : index;
  for (let i = 1; i <= end; i++) {
    const f = i === index && !wide ? portion : 1;
    // The route hugs the ground (and the roads when a network is supplied); no flight arcs inside the city.
    const raw = trail
      ? trail(i, f)
      : Array.from({ length: 37 }, (_, j) => [
          points[i - 1].x + (points[i].x - points[i - 1].x) * ((j * f) / 36),
          points[i - 1].z + (points[i].z - points[i - 1].z) * ((j * f) / 36),
        ]);
    const path = raw.map(([x, z]) => project(ground(x, z, 0.9)));
    const active = i === index && !wide;
    ctx.save();
    ctx.setLineDash([]);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    // A narrow dark keyline separates the silver route from pale terrain.
    // Far shots would reduce a fixed-width line to a hair, so the stroke grows with the camera distance.
    const thick = Math.max(1, Math.min(3.2, range / 260));
    if (!contour) lines(path, routeInk.edge, (active ? 6.6 : 4.4) * thick);
    if (active) {
      ctx.shadowColor = routeInk.glow;
      ctx.shadowBlur = 9;
    }
    if(mode==='districts') ctx.globalAlpha=.7;
    lines(path, active ? routeInk.flight : routeInk.history, contour ? (active ? 2 : 1) : (active ? 3.6 : 2.5) * thick);
    ctx.restore();
    if (active && portion > 0 && portion < 1) {
      const tip = path.at(-1);
      if (ok(tip)) {
        const [x, y] = tip;
        ctx.save();
        const halo = ctx.createRadialGradient(x, y, 1, x, y, 24);
        halo.addColorStop(0, routeInk.highlight);
        halo.addColorStop(0.28, routeInk.halo);
        halo.addColorStop(1, routeInk.glow + '00');
        ctx.fillStyle = halo;
        ctx.fillRect(x - 24, y - 24, 48, 48);
        ctx.beginPath();
        ctx.arc(x, y, 4.2, 0, 2 * Math.PI);
        ctx.fillStyle = '#ffffff';
        ctx.fill();
        ctx.restore();
      }
    }
  }
  if(mode==='districts') return;
  const offsets = [
    [14, -32],
    [-16, 31],
    [15, 36],
    [-16, -39],
    [2, -67],
    [-16, 60],
    [8, 73],
    [9, -106],
    [-10, -113],
  ];
  const seen = new Set();
  const pins = [];
  const order = wide || landscape ? stops.map((_, i) => i) : Array.from({ length: index + 1 }, (_, j) => index - j);
  for (const i of order) {
    const s = stops[i],
      key = s.label;
    if (seen.has(key)) continue;
    seen.add(key);
    const p = project(points[i]);
    if (!ok(p)) continue;
    if (landscape) {
      if (pins.some(other => Math.hypot(other[0] - p[0], other[1] - p[1]) < 90)) continue;
      pins.push(p);
    }
    const now = !wide && i === index && portion > 0.96;
    dot(p, now ? routeInk.pin : routeInk.pastPin, now ? 7 : 4);
    if (now && mode === 'near') continue;
    tag(p, (landscape && s.regionLabel) || s.shortLabel || s.label, now ? 'now' : 'past', offsets, i);
  }
  if (wide || range > 550) return;
  for (const [k, l] of geo.landmarks.entries()) {
    if (free && stops[index]?.label === l.name) continue;
    const p = project(ground(...l.xz, 1.8));
    if (!ok(p)) continue;
    dot(p, ink.relief, 4);
    tag(
      p,
      l.name,
      'building',
      [
        [-35, -40],
        [-26, -73],
        [9, -54],
        [-22, 49],
        [10, 76],
        [-36, 89],
      ],
      -2 - k,
    );
  }
  const candidates = [];
  for (const road of geo.roads) {
    for (let i = 1; i < road.path.length; i++) {
      const a = road.path[i - 1],
        b = road.path[i],
        pa = project(ground(...a, 0.4)),
        pb = project(ground(...b, 0.4));
      if (pa[2] > 1 || pb[2] > 1 || pa[2] < -1 || pb[2] < -1) continue;
      for (let t of [0.25, 0.5, 0.75]) {
        const x = pa[0] + (pb[0] - pa[0]) * t,
          y = pa[1] + (pb[1] - pa[1]) * t;
        if (x < 18 || x > (mode === 'near' ? 365 : 1240) || y < 90 || y > (mode === 'near' ? 432 : 630))
          continue;
        candidates.push({
          p: [x, y, 0],
          name: road.name,
          score:
            Math.hypot(x - (mode === 'near' ? 161 : 550), y - 342) -
            Math.min(25, Math.hypot(pb[0] - pa[0], pb[1] - pa[1]) * 0.08),
        });
        break;
      }
    }
  }
  const names = new Set();
  for (const c of candidates.sort((a, b) => a.score - b.score)) {
    if (names.has(c.name)) continue;
    if (
      tag(c.p, c.name, 'road', [
        [4, -10],
        [-4, 11],
        [2, -24],
        [-4, 24],
      ])
    )
      names.add(c.name);
    if (names.size >= (free ? 5 : 2)) break;
  }
}
