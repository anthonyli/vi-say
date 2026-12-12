// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

const gold = '#ffda4e', ice = '#75e7ff', paper = '#fffbee', navy = '#0d1c40';
const tau = Math.PI * 2;
const clamp = x => Math.max(0, Math.min(1, x));
const smooth = x => x * x * (3 - 2 * x);
// Preserve the 30 fps choreography and snap floating-point noise at cue boundaries.
const frames = seconds => Math.round(seconds * 30 * 1e8) / 1e8;
function random(seed) {
  const n = Math.sin(seed * 32.0945 + 2.301) * 5208.73;
  return n - Math.floor(n);
}

const burstFields = ['at', 'x', 'y', 'radius', 'color'];
const fields = {
  coin: burstFields,
  'pixel-cursor': ['at', 'x', 'y', 'fromX', 'fromY', 'scale', 'color'],
  fireworks: ['bursts'],
  sparkles: ['count', 'color'],
  'pixel-swipe': ['at', 'color'],
  'pixel-reveal': ['image', 'color'],
  glitch: ['at', 'color', 'accent'],
};
const common = ['type', 'start', 'duration', 'speed'];
function validateFields(obj, allowed, name, end) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw new Error(`${name} must be an object`);
  for (const [key, value] of Object.entries(obj)) {
    const path = `${name}.${key}`;
    if (!allowed.includes(key)) throw new Error(`Unknown field ${path}`);
    if (common.includes(key) || key === 'bursts' || key === 'image') continue;
    if (key === 'color' || key === 'accent') {
      if (typeof value !== 'string' || !/^#[\da-f]{6}$/i.test(value)) throw new Error(`${path} needs #RRGGBB`);
    } else if (key === 'count') {
      if (!Number.isInteger(value) || value < 1 || value > 512) throw new Error(`${path} needs an integer from 1 to 512`);
    } else if (key === 'at') {
      if (!Number.isFinite(value) || value < 0 || value >= end) throw new Error(`${path} must be within the clip in local seconds`);
    } else {
      const max = key === 'scale' ? 10 : 1;
      const positive = key === 'scale' || key === 'radius';
      if (!Number.isFinite(value) || value > max || (positive ? value <= 0 : value < 0)) {
        throw new Error(`${path} out of range`);
      }
    }
  }
}

export function validatePixel(spec) {
  if (typeof spec?.type !== 'string' || !Object.hasOwn(fields, spec.type)) throw new Error('Unknown pixel effect');
  const end = (spec.duration ?? Infinity) * (spec.speed ?? 1);
  validateFields(spec, [...common, ...fields[spec.type]], spec.type, end);
  if (spec.type === 'pixel-reveal' && (typeof spec.image !== 'string' || !spec.image.trim())) {
    throw new Error('pixel-reveal.image needs an image key');
  }
  if (spec.type === 'fireworks' && Object.hasOwn(spec, 'bursts')) {
    if (!Array.isArray(spec.bursts) || !spec.bursts.length || spec.bursts.length > 32) {
      throw new Error('fireworks.bursts needs 1 to 32 entries');
    }
    for (const [i, burst] of spec.bursts.entries()) validateFields(burst, burstFields, `fireworks.bursts[${i}]`, end);
  }
}

function box(ctx, x, y, w, h, color) {
  ctx.fillStyle = color;
  ctx.fillRect(x, y, w, h);
}
function point(ctx, x, y, size, color) {
  box(ctx, Math.round(x - size / 2), Math.round(y - size / 2), size, size, color);
}
function flare(ctx, x, y, size, color) {
  const s = size / 10;
  x = Math.round(x);
  y = Math.round(y);
  box(ctx, x - s, y - size, 2 * s, size * 2, color);
  box(ctx, x - 3 * s, y - 3 * s, 6 * s, 6 * s, color);
  box(ctx, x - 8 * s, y - s, 16 * s, 2 * s, color);
}
function glow(ctx, x, y, radius, color) {
  const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
  gradient.addColorStop(0, color);
  gradient.addColorStop(1, 'transparent');
  box(ctx, x - radius, y - radius, 2 * radius, 2 * radius, gradient);
}
function ring(ctx, x, y, radius, lineWidth, color) {
  ctx.strokeStyle = color;
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, tau);
  ctx.stroke();
}

const rimPoints = Array.from({length: 16}, (_, i) => {
  const angle = (i + .5) * tau / 16;
  return [100 * Math.cos(angle), 100 * Math.sin(angle)];
});
function coinFace(ctx, radius, angle, color) {
  ctx.save();
  ctx.rotate(-.14);
  ctx.scale(radius / 100, radius / 100);
  const face = Math.max(.03, Math.abs(Math.cos(angle))), side = Math.sin(angle);
  function rim(fill, scale, depth) {
    ctx.beginPath();
    for (const [x, y] of rimPoints) ctx.lineTo(x * face * scale + depth * side, y * scale);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
  }
  for (let i = -18; i <= 18; i++) rim(i <= -15 ? '#552645' : i % 7 < 1 ? '#da7300' : '#ffad06', 1.04, i);
  const shine = ctx.createLinearGradient(-20, -90, 15, 100);
  shine.addColorStop(0, '#fffa9f');
  shine.addColorStop(.24, color);
  shine.addColorStop(.72, '#ffb813');
  shine.addColorStop(1, '#ff8e0b');
  rim('#6b3033', 1.06, 18);
  rim(shine, 1, 18);
  rim('#df620b', .81, 18);
  rim('#fff499', .74, 18);
  rim(shine, .71, 18);
  ctx.translate(18 * side, 0);
  ctx.scale(face, 1);
  box(ctx, -20, -51, 32, 106, '#be5508');
  box(ctx, 4, -44, 19, 99, '#ffef81');
  box(ctx, -69, -66, 27, 13, '#fffcd0');
  box(ctx, -69, -57, 12, 28, '#fffbc4');
  ctx.restore();
}

function coin(ctx, {x = .5, y = .5, radius = 225 / 1080, color = gold, at = 1.1}, seconds, w, h) {
  const dt = frames(seconds - at);
  if (dt >= 20) return;
  ctx.translate(w * x, h * y);
  ctx.scale(radius * 1080 / 225, radius * 1080 / 225);
  if (dt < 0) {
    const f = dt + 33;
    const intro = 1 - smooth(clamp((f - 22) / 9));
    const r = 24 + (201 + Math.cos(f * .18) * 14) * (1 - smooth(clamp((f - 14) / 18)));
    const alpha = ctx.globalAlpha, travel = frames(seconds) * .046;
    for (let i = 0; i < 96 && intro > 0; i++) {
      const t = (random(i + 432) + travel) % 1;
      ctx.save();
      ctx.rotate(random(i) * tau);
      ctx.globalAlpha = alpha * intro * .507 * Math.sin(t * Math.PI);
      box(ctx, 170 + t * 930, 0, (40 + random(i + 20) * 150) * .65, 2 + 5 * random(i + 97), i % 4 ? ice : paper);
      ctx.restore();
    }
    glow(ctx, 0, 0, 350 * intro + 20, '#fffad4ac');
    coinFace(ctx, r, (.4 - tau) * (1 - clamp(f / 25)) ** 4 - .22, color);
    flare(ctx, r * .7, -r * .69, 32 + 32 * Math.cos(f * .54), paper);
  } else {
    const t = dt / 20, reach = 40 + t * 490;
    ctx.globalAlpha *= 1 - t;
    ring(ctx, 0, 0, 40 + t * 370, 6, color);
    for (let i = 0; i < 18; i++) {
      const a = i * tau / 18;
      flare(ctx, Math.cos(a) * reach, Math.sin(a) * reach, 19 * (1 - t), i % 2 ? paper : color);
    }
  }
}

const hand = [
  '.##', '#ww#', '#ww#', '#ww#', '#ww###', '#ww#ww###', '#ww#ww#ww###', '#wwwwwwww#ww#',
  '#wwwwwwwwwww#', '#wwwwwwwwwww#', '.#wwwwwwwwww#', '.#wwwwwwwww#',
  '..#wwwwwwww#', '...#wwwwww#', '...#bbbbbb#', '...########',
];
function cursor(ctx, {x = .5, y = .5, fromX, fromY, scale = 1.22, at = 1.1, color = gold}, seconds, w, h) {
  const dt = frames(seconds - at);
  if (dt < -18 || dt >= 19) return;
  const remaining = clamp((-dt - 1) / 17) ** 4;
  const dx = fromX === undefined ? 320 : (fromX - x) * w;
  const dy = fromY === undefined ? 600 : (fromY - y) * h;
  ctx.translate(x * w + dx * remaining, y * h + dy * remaining);
  ctx.globalAlpha *= 1 - clamp((dt - 5) / 14);
  const press = scale * (1 - .2 * clamp(1 - Math.abs(dt) / 4));
  ctx.save();
  ctx.rotate(-.25);
  ctx.scale(press, press);
  hand.forEach((row, j) => {
    for (let i = 0; i < row.length; i++) {
      const ch = row[i];
      if (ch !== '.') box(ctx, (i - 2) * 5, j * 5, 5.4, 5.4, ch === '#' ? navy : ch === 'w' ? '#fff' : '#a2c3f4');
    }
  });
  ctx.restore();
  if (dt >= 0 && dt < 12) {
    ctx.globalAlpha *= 1 - dt / 12;
    ring(ctx, 0, 0, 17 + dt * 6, 6, color);
    ring(ctx, 0, 0, 25 + dt * 6, 3, paper);
  }
}

const defaultBursts = [
  {at: .5, x: .5, y: .28, radius: .2, color: gold},
  {at: .9, x: .25, y: .42, radius: .15, color: ice},
  {at: 1.23, x: .73, y: .4, radius: .17, color: '#fb87bc'},
];
function fireworks(ctx, {bursts = defaultBursts}, seconds, w, h) {
  const alpha = ctx.globalAlpha;
  for (const {at = .5, x = .5, y = .5, radius = .2, color = gold} of bursts) {
    const age = frames(seconds - at) / 39;
    if (age < -.38 || age > 1) continue;
    const cx = x * w, cy = y * h, r = radius * 1080;
    if (age < 0) {
      for (let j = 0; j < 24; j++) {
        const d = -age / .38 + j * .014;
        ctx.globalAlpha = alpha * (1 - j / 24);
        point(ctx, cx - 120 * d, cy + 720 * d ** 2, 8 * (1 - j / 25), j ? color : '#fff');
      }
      continue;
    }
    ctx.globalAlpha = alpha * (1 - age) ** 3 * .48;
    glow(ctx, cx, cy, r * 1.35, color);
    for (let i = 0; i < 104; i++) {
      const angle = random(20 + i * 17) * tau;
      const speed = (.29 + .86 * random(i * 31) ** .55) * r;
      for (let k = 0; k < 5; k++) {
        const t = age - k * .018;
        if (t < 0) break;
        const reach = (1 - Math.exp(-t * 4)) * speed;
        const px = Math.round((cx + reach * Math.sin(angle)) / 4) * 4;
        const py = Math.round((cy + reach * Math.cos(angle) + t * t * r * .56) / 4) * 4;
        ctx.globalAlpha = alpha * (1 - t ** 1.6) * (1 - k * .19) * (.52 + .48 * Math.cos(18 * t + i) ** 2);
        point(ctx, px, py, !k && i % 3 === 0 ? 9 : 5, i % 6 === 0 || t < .11 ? paper : color);
      }
    }
  }
}

function sparkles(ctx, {count = 65, color = gold}, seconds, w, h) {
  const alpha = ctx.globalAlpha, f = frames(seconds);
  for (let i = 0; i < count; i++) {
    const strength = Math.sin(i * 5.53 + f * (.08 + random(i) * .05));
    if (strength <= .15) continue;
    ctx.globalAlpha = alpha * strength * .9;
    const size = Math.ceil((3 + random(i * 3 + 2) ** 3 * 14) * strength);
    flare(ctx, random(i * 3) * w, random(i * 3 + 1) * h, size, i % 3 ? paper : color);
  }
}

function swipe(ctx, {at = .3, color = ice}, seconds, w, h) {
  const t = frames(seconds - at) / 8;
  if (Math.abs(t) >= 1) return;
  ctx.scale(w / 1920, h / 1080);
  for (let j = 0; j < 18; j++) {
    const x = t * 2600 + 1230 - j * 30, y = j * 60;
    box(ctx, x - 400, y, 750, 61, navy);
    box(ctx, x - 310, y, 595, 61, color);
    box(ctx, x - 140, y, 152, 61, paper);
    box(ctx, x + 380, y, 30, 61, color);
  }
}

function reveal(ctx, {image, color = ice}, seconds, w, h, images) {
  const t = smooth(clamp(frames(seconds) / 18));
  if (!t) return;
  const img = images[image], scale = Math.max(w / img.width, h / img.height);
  const dw = img.width * scale, dh = img.height * scale;
  // Shared integer row boundaries avoid hairline gaps on non-1080p canvases.
  const rows = [];
  if (t < 1) {
    ctx.beginPath();
    for (let j = 0; j < 36; j++) {
      const y = Math.round(j * h / 36), height = Math.round((j + 1) * h / 36) - y;
      const x = Math.round((t * 2450 - 530 + j * 15) * w / 1920);
      if (x <= 0 || !height) continue;
      ctx.rect(0, y, x, height);
      rows.push([x, y, height]);
    }
    ctx.clip();
  }
  ctx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
  const edge = Math.max(1, Math.round(16 * w / 1920));
  for (const [x, y, height] of rows) box(ctx, x - edge, y, edge, height, color);
}

// The source is the already composited current frame. Read and write in physical pixels.
function glitch(ctx, {at = .2, color = '#e12090', accent = '#25eee7'}, seconds, w, h) {
  const dt = frames(seconds - at), strength = clamp(1 - Math.abs(dt) / 5);
  if (!strength) return;
  const f = Math.round(dt), alpha = ctx.globalAlpha;
  for (let i = 0; i < 24; i++) {
    const y = Math.floor(random(i + f) * h);
    const height = Math.min(h - y, Math.ceil((6 + random(i + 85) * 58) * h / 1080));
    const dx = Math.round((random(i + f * 11) - .5) * 410 * strength * w / 1920);
    ctx.globalAlpha = alpha;
    ctx.drawImage(ctx.canvas, 0, y, w, height, dx, y, w, height);
    ctx.globalAlpha = alpha * .29 * strength;
    box(ctx, (random(i + 301) - 370 / 1920) * w, y, random(i + 900) * 750 * w / 1920, height * .4, i % 2 ? color : accent);
  }
  ctx.globalAlpha = alpha * strength * .24;
  const pitch = Math.max(2, Math.round(7 * h / 1080));
  for (let y = 0; y < h; y += pitch) box(ctx, 0, y, w, Math.round(pitch * 3 / 7), '#000b21');
}

const draw = {coin, 'pixel-cursor': cursor, fireworks, sparkles, 'pixel-swipe': swipe, 'pixel-reveal': reveal, glitch};
export function drawPixel(ctx, spec, seconds, width, height, images) {
  if (seconds < 0) return;
  ctx.save();
  try {
    // Object motion uses 1080 units on the short edge. Transitions span the full frame.
    const scale = spec.type === 'glitch' || spec.type === 'pixel-reveal' ? 1 : Math.min(width, height) / 1080;
    ctx.scale(scale, scale);
    draw[spec.type](ctx, spec, seconds, width / scale, height / scale, images);
  } finally {
    ctx.restore();
  }
}
