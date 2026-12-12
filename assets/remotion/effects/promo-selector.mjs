// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

// The authored curves use 30 fps. Keep fractional frames for smooth playback
// at other frame rates. All poses are sampled directly from clip-local time.
const FPS = 30;
const INK = '#151617', LIME = '#caff42', CREAM = '#faf9ef';
const {sin, cos, PI} = Math;
const TAU = 2 * PI;
const mix = (a, b, t) => a + (b - a) * t;
const phase = (f, a, b) => Math.min(1, Math.max(0, (f - a) / (b - a)));
const ease = (f, a, b) => .5 - .5 * cos(PI * phase(f, a, b));
const out = (f, a, b) => 1 - (1 - phase(f, a, b)) ** 4;
function pop(f, a, b) {
  const t = phase(f, a, b) - 1;
  return 1 + t * t * (2.45 * t + 1.45);
}

const fields = {
  selector: ['labels', 'count', 'unit', 'actions', 'title'],
  orbit: ['icons', 'badge', 'title', 'subtitle'],
  ticker: ['images', 'values'],
  slash: ['color', 'icon'],
  iris: ['color', 'icon'],
};

function checkKeys(value, allowed, name) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`${name} must be an object`);
  for (const key of Object.keys(value)) {
    if (!allowed.includes(key)) throw new Error(`Unknown ${name} field ${key}`);
  }
}

function checkString(value, name, lines = 1) {
  if (typeof value !== 'string' || value.includes('\r') || value.split('\n').length > lines || value.split('\n').some(line => !line.trim())) {
    throw new Error(`${name} must be non-empty text with at most ${lines} line(s)`);
  }
}

function checkCount(count) {
  if (count !== undefined && (!Number.isSafeInteger(count) || count < 0)) {
    throw new Error('count must be a non-negative integer');
  }
}

export function validateSelector(spec) {
  if (typeof spec?.type !== 'string' || !Object.hasOwn(fields, spec.type)) throw new Error('Unknown selector effect');
  checkKeys(spec, ['type', 'start', 'duration', 'speed', ...fields[spec.type]], spec.type);
  for (const name of ['unit', 'title', 'subtitle', 'badge', 'icon']) {
    if (spec[name] !== undefined) checkString(spec[name], name, spec.type === 'orbit' && name === 'title' ? 2 : 1);
  }
  if (spec.color !== undefined && (typeof spec.color !== 'string' || !/^#[\da-f]{6}$/i.test(spec.color))) {
    throw new Error('color must be #RRGGBB');
  }
  if (spec.icons !== undefined) {
    if (!Array.isArray(spec.icons) || !spec.icons.length) throw new Error('icons must be a non-empty array');
    for (const icon of spec.icons) checkString(icon, 'icons');
  }
  if (spec.type === 'ticker') {
    for (const key of ['images', 'values']) {
      if (!Array.isArray(spec[key]) || !spec[key].length) throw new Error(`ticker.${key} must be a non-empty array`);
    }
    for (const id of spec.images) checkString(id, 'ticker.images');
    let previous = -1;
    const end = (spec.duration ?? 3) * (spec.speed ?? 1);
    for (const value of spec.values) {
      checkKeys(value, ['at', 'count', 'unit'], 'ticker value');
      if (!Number.isFinite(value.at) || value.at < 0 || value.at <= previous || value.at >= end) {
        throw new Error('ticker value.at must increase within the clip in local seconds');
      }
      previous = value.at;
      if (value.count === undefined) throw new Error('ticker value.count is required');
      checkCount(value.count);
      checkString(value.unit, 'ticker value.unit');
    }
  }
  if (spec.labels !== undefined) {
    if (!Array.isArray(spec.labels) || spec.labels.length !== 3) throw new Error('labels needs three names');
    for (const label of spec.labels) checkString(label, 'labels');
  }
  checkCount(spec.count);
  if (spec.actions !== undefined) {
    if (!Array.isArray(spec.actions)) throw new Error('actions must be an array');
    let previous = -1;
    const end = (spec.duration ?? 3) * (spec.speed ?? 1);
    for (const action of spec.actions) {
      checkKeys(action, ['at', 'key', 'count'], 'action');
      if (!Number.isFinite(action.at) || action.at < 0 || action.at >= end || action.at <= previous) {
        throw new Error('action.at must increase within the clip in local seconds');
      }
      previous = action.at;
      if (![0, 1, 2].includes(action.key)) throw new Error('action.key must be 0, 1 or 2');
      checkCount(action.count);
    }
  }
}

function at(g, x, y, scale, angle, draw) {
  if (scale <= .0001) return;
  g.save();
  try {
    g.translate(x, y);
    g.rotate(angle);
    g.scale(scale, scale);
    draw();
  } finally {
    g.restore();
  }
}

function gradient(g, x, y, u, v, ...colors) {
  const paint = g.createLinearGradient(x, y, u, v);
  colors.forEach((color, i) => paint.addColorStop(i / (colors.length - 1), color));
  return paint;
}

function paint(g, fill, stroke, width = 2) {
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = width; g.stroke(); }
}

function box(g, x, y, w, h, r, ...style) {
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  paint(g, ...style);
}

function dot(g, x, y, r, ...style) {
  g.beginPath();
  g.arc(x, y, r, 0, TAU);
  paint(g, ...style);
}

function line(g, x, y, u, v, color, width) {
  g.beginPath();
  g.moveTo(x, y);
  g.lineTo(u, v);
  paint(g, null, color, width);
}

function shadow(g, blur, x, y, color, draw) {
  // Canvas shadows are in device pixels even when the drawing is scaled.
  const transform = g.getTransform();
  const scale = Math.hypot(transform.a, transform.b);
  g.save();
  try {
    g.shadowColor = color;
    g.shadowBlur = blur * scale;
    g.shadowOffsetX = x * scale;
    g.shadowOffsetY = y * scale;
    draw();
  } finally {
    g.restore();
  }
}

function text(g, value, x, y, size, width, color = INK, font = 'system-ui, sans-serif') {
  g.font = `900 ${size}px ${font}`;
  g.textAlign = 'center';
  g.textBaseline = 'alphabetic';
  g.fillStyle = color;
  const metrics = g.measureText(value);
  g.fillText(value, x, y + (metrics.actualBoundingBoxAscent - metrics.actualBoundingBoxDescent) / 2, width);
}

function picture(g, images, name, size) {
  const image = Object.hasOwn(images, name) && images[name];
  if (!image) throw new Error(`Missing selector image ${name}`);
  const w = image.naturalWidth || image.videoWidth || image.width;
  const h = image.naturalHeight || image.videoHeight || image.height;
  const extent = Math.max(w, h);
  const dw = w / extent * size, dh = h / extent * size;
  g.drawImage(image, -dw / 2, -dh / 2, dw, dh);
}

function pointer(g, x, y, scale, click, angle = 0) {
  at(g, x, y, scale * (1 - .2 * click), angle, () => {
    if (click > 0) dot(g, 0, 0, 70 * (1 - click) + 8, null, INK, 5 * click);
    shadow(g, 6, 0, 5, '#0005', () => {
      g.beginPath();
      g.moveTo(0, 0);
      for (const [u, v] of [[19, 79], [36, 55], [60, 91], [77, 80], [53, 45], [83, 40]]) g.lineTo(u, v);
      g.closePath();
      g.lineJoin = 'round';
      paint(g, LIME, INK, 5);
    });
  });
}

function rings(g, f, x, y, scale) {
  for (let i = 0; i < 3; i++) {
    at(g, x, y, scale, -.34 + .35 * i + .12 * sin(f * .024 + i), () => {
      const a = f * .019 + i * 1.3, w = 936 - i * 55, h = 360 + i * 42;
      g.beginPath();
      g.ellipse(0, 0, w, h, 0, 0, TAU);
      paint(g, null, '#14161244');
      dot(g, w * cos(a), h * sin(a), 10, INK);
    });
  }
}

const keys = [
  {x: -313, width: 238, palette: ['#f5f4ec', '#ffffff', '#dddad2', '#aaa699', '#fff']},
  {x: -56, width: 238, palette: ['#aca1ff', '#c8baff', '#9c90ed', '#6353a5', '#eee6ff']},
  {x: 253, width: 337, palette: ['#cbff38', '#deff73', '#b4dd36', '#69870c', '#f1ffc7']},
];

function keycap(g, {x, width: w, palette}, press, label) {
  at(g, x, 157, 1, 0, () => {
    const [face, highlight, side, low, rim] = palette;
    const z = 46 - 39 * press;
    box(g, -w / 2 - 5, -95, w + 10, 190, 34, '#0b0b0b', '#929192', 3);
    shadow(g, 15, 3, 8, '#000b', () => box(g, -w / 2 + 3, -88, w - 6, 176, 31, low));
    const edge = gradient(g, -w / 2, 0, w / 2, 0, low, side, low, low, side, low);
    for (let i = 0; i <= z; i += 2) {
      const inset = i / z * 12;
      box(g, -w / 2 + 3 + inset, -90 - i + inset, w - 6 - 2 * inset, 180 - 2 * inset, 30, edge);
    }
    box(g, -w / 2 + 15, -78 - z, w - 30, 156, 26, gradient(g, 0, -90 - z, 0, 90 - z, highlight, face, highlight), rim, 4);
    text(g, label, 0, -z, 61, w - 56);
  });
}

function dial(g, angle) {
  dot(g, 0, 0, 108, '#656561', '#fff', 4);
  dot(g, 0, 0, 102, '#171719');
  shadow(g, 20, 4, 7, '#0009', () => dot(g, 0, -12, 94, INK));
  for (let i = 0; i < 54; i++) {
    const a = i * TAU / 54;
    line(g, 84 * sin(a), -12 + 84 * cos(a), 94 * sin(a), -12 + 94 * cos(a), '#585955', 4);
  }
  dot(g, 0, -27, 86, gradient(g, -80, -115, 77, 55, '#555654', '#181919', '#343635'), '#636462', 3);
  for (let r = 20; r < 82; r += 4) dot(g, 0, -27, r, null, '#ffffff12', 1);
  at(g, 0, -27, 1, angle, () => box(g, -5, -79, 10, 40, 4, LIME));
}

function deck(g, spec, pose, angle) {
  const edge = gradient(g, -500, 0, 500, 0, '#97978f', '#cccac0', '#a7a6a0', '#bcb9b3', '#e4e4de', '#858584');
  shadow(g, 48, 18, 46, '#18112d60', () => box(g, -492, -275, 1000, 610, 82, INK));
  for (let i = 62; i >= 0; i -= 2) {
    box(g, -500 + i * .12, -308 + i, 1000, 610, 84, i > 48 && i < 56 ? '#393939' : edge);
  }
  box(g, -500, -308, 1000, 610, 84, gradient(g, -365, -299, 400, 304, '#fffffa', '#e6e6df', '#d8d6cc'), '#fffffb', 5);
  for (const x of [-448, 448]) for (const y of [-254, 253]) {
    dot(g, x, y, 10, '#403f3d', '#fff');
    dot(g, x - 1, y - 2, 8, gradient(g, x, y - 8, x, y + 8, '#fdfcf8', '#868581'));
    at(g, x, y, 1, x * y, () => line(g, -6, 0, 6, 0, '#494840', 3));
  }
  box(g, -432, -177, 602, 199, 40, '#95948f', '#fff', 5);
  box(g, -428, -174, 594, 190, 38, gradient(g, -360, -160, 0, 0, '#343738', '#16191b', '#101413'), '#0b0b0b', 6);
  g.fillStyle = '#ffffff0d';
  for (let x = -407; x < 155; x += 9) for (let y = -152; y < 4; y += 9) g.fillRect(x, y, 3, 3);
  text(g, String(pose.count).padStart(2, '0'), -285, -81, 156, 240, LIME, 'monospace');
  text(g, spec.unit ?? 'ITEMS', -39, -101, 53, 242, CREAM);
  for (let i = 0; i < 17; i++) {
    box(g, -146 + i * 13, -46, 9, 19, 2, i < Math.round(pose.count / pose.max * 17) ? LIME : '#515454');
    box(g, -359 + i * 12, 264, 6, 14, 3, '#67655e');
  }
  at(g, 315, -77, 1, 0, () => dial(g, angle));
  const labels = spec.labels ?? ['A', 'B', 'C'];
  keys.forEach((key, i) => keycap(g, key, pose.press[i], labels[i]));
}

function sampleActions(spec, frame) {
  const actions = spec.actions ?? [{at: 2.1, key: 2}];
  let count = spec.count ?? 12;
  const pose = {x: 627, y: 440, click: 0, press: [0, 0, 0], max: Math.max(1, count)};
  for (let i = 0; i < actions.length; i++) {
    const action = actions[i], at = action.at * FPS;
    // Shorten the pointer flight first. Preserve the 8 + 9 frame click
    // unless two successive pulses would overlap.
    const gap = i ? at - actions[i - 1].at * FPS : Infinity;
    const next = i + 1 < actions.length ? actions[i + 1].at * FPS - at : Infinity;
    const before = Math.min(1, gap / 17);
    const t = (frame - at) / (frame < at ? before : Math.min(1, next / 17));
    const travel = ease((frame - at) / before, Math.max(-30, 9 - gap / before), -3);
    pose.x = mix(pose.x, keys[action.key].x + 26, travel);
    pose.y = mix(pose.y, 144, travel);
    pose.click += ease(t, -8, 0) * (1 - ease(t, 0, 9));
    pose.press[action.key] += ease(t, -5, 0) * (1 - ease(t, 3, 10));
    if (action.count !== undefined) {
      count = mix(count, action.count, out(t, 0, 12));
      pose.max = Math.max(pose.max, action.count);
    }
  }
  pose.count = Math.round(count);
  return pose;
}

function selector(g, spec, frame, end, w, h, portrait) {
  const f = frame + 90;
  const enter = out(f, 87, 112), exit = ease(frame - end, -16, 8);
  const center = h / 2 + (portrait ? 95 : 84);
  rings(g, f, w / 2, center + (portrait ? 26 : 12), portrait ? .89 : 1.06);
  if (spec.title) {
    at(g, w / 2, portrait ? h / 2 - 443 : 128, pop(f, 91, 106), 0,
      () => text(g, spec.title, 0, 0, portrait ? 140 : 130, w * .9));
  }
  const x = w / 2 - w * .8 * (1 - enter) - 480 * exit;
  const y = center + sin(f * .075) * 14 - 180 * exit;
  const scale = Math.min(portrait ? .91 : 1.18, w / 1170) * (.7 + .3 * enter + 2.2 * exit);
  const angle = -.103 + .04 * sin(f * .064) - .7 * (1 - enter) + .12 * exit;
  at(g, x, y, scale, angle, () => {
    g.scale(1, .88 + .05 * sin(f * .06));
    const pose = sampleActions(spec, frame);
    deck(g, spec, pose, f * .04);
    if (spec.actions?.length !== 0) pointer(g, pose.x, pose.y, 1.3, pose.click);
  });
}

function sun(g, angle, color) {
  g.rotate(angle);
  g.fillStyle = color;
  for (let i = 0; i < 6; i++) {
    g.rotate(PI / 6);
    g.fillRect(-7, -52, 14, 104);
  }
}

function tile(g, images, name, i) {
  shadow(g, 25, 12, 26, '#16162545', () => box(g, -147, -127, 310, 302, 78, '#686670'));
  const edge = gradient(g, -153, 0, 164, 0, '#b8b8ba', '#fcfcff', '#c4c4c6', '#a5a4ae', '#eeeef3', '#9d9e9e');
  for (let j = 30; j >= 0; j -= 2) box(g, -155 + j * .38, -155 + j, 310, 310, 75, edge);
  box(g, -155, -155, 310, 310, 75, gradient(g, -113, -160, 97, 166, '#fff', '#fcfcff', '#e7e6e6'), '#fff', 5);
  if (name !== undefined) return picture(g, images, name, 224);
  const color = ['#7561ed', '#ff7045', INK, '#51b682'][i % 4];
  if (i % 3 === 0) dot(g, 0, 0, 78, null, color, 46);
  if (i % 3 === 1) at(g, 0, 0, 2, 0, () => sun(g, 0, color));
  if (i % 3 === 2) for (const x of [-49, 49]) for (const y of [-49, 49]) box(g, x - 41, y - 41, 82, 82, 23, color);
}

function orbit(g, spec, f, end, w, h, portrait, images) {
  const count = spec.icons?.length ?? 14;
  const tail = f - end;
  rings(g, f, w / 2, h / 2, portrait ? .93 : 1.2);
  for (let i = 0; i < count; i++) {
    const a = i * TAU / count + .009 * f;
    const radius = 1 + .025 * cos(i * 7 + f * .09) + 1.16 * ease(tail, -18, 5);
    const x = w / 2 + (portrait ? .515 : .465) * w * radius * cos(a);
    const y = h / 2 + (portrait ? .386 : .509) * h * radius * sin(a);
    const grow = mix(.46, 1, pop(f, -8 + i % 4, 12 + i % 4));
    const size = (portrait ? 179 : 177) * (1 + .31 * sin(a * 4 + 2) + .16 * sin(a + 3)) * grow;
    at(g, x, y, size / 310, sin(a * 3 + f * .028) * .37, () => tile(g, images, spec.icons?.[i], i));
  }
  const zoom = 1 + .1 * ease(tail, -22, -5) + 4 * ease(tail, -7, 9);
  const fit = portrait ? Math.min(1, h / 1500) : Math.min(1, w / 1536);
  at(g, w / 2, h / 2 - (portrait ? 50 : 0), zoom * fit, -.039, () => {
    if (spec.badge) {
      at(g, 0, portrait ? -277 : -157, .79, 0, () => {
        box(g, -200, -47, 400, 94, 47, INK);
        text(g, spec.badge, 0, 0, 48, 342, CREAM);
      });
    }
    const lines = (spec.title ?? 'A / B / C').split('\n');
    at(g, 0, portrait ? -53 : -4, mix(.72, 1, pop(f, -6, 12)), 0, () => {
      if (lines.length === 1) text(g, lines[0], 0, 0, portrait ? 208 : 156, portrait ? 912 : 1270);
      else {
        text(g, lines[0], 0, portrait ? -43 : -52, portrait ? 208 : 99, portrait ? 912 : 1270);
        text(g, lines[1], 0, portrait ? 153 : 52, portrait ? 147 : 94, portrait ? 912 : 1270);
      }
    });
    at(g, 0, portrait ? 350 : 205, pop(f, 12, 27), .005, () => {
      box(g, -335, -88, 670, 176, 20, INK);
      text(g, spec.subtitle ?? 'GO', 0, -1, 140, 604, LIME);
    });
    at(g, portrait ? -349 : -414, portrait ? 217 : 148, .88, 0, () => sun(g, f * .038, INK));
    pointer(g, portrait ? 258 : 275, portrait ? 423 : 257, 1.19, ease(tail, -28, -22) * (1 - ease(tail, -22, -11)), -.02);
  });
}

function ticker(g, spec, f, w, h, portrait, images) {
  const cards = spec.images.map(id => {
    if (!Object.hasOwn(images, id) || !images[id]) throw new Error(`Missing ticker image ${id}`);
    return images[id];
  });
  const fit = portrait ? Math.min(1, h / 1920) : Math.min(1, w / 1280);
  const width = portrait ? 314 * fit : 377, height = width * .54, step = width + 25;
  const drift = f * 1.87 + 390 * (out(f, -6, 23) - 1);
  for (let row = 0; row < 4; row++) {
    const shift = (row % 2 ? drift + 150 : -drift) - 76;
    const gap = portrait ? 521 * fit : 350;
    const y = h / 2 + (row < 2 ? -1 : 1) * (gap + (row === 0 || row === 3 ? height + 26 : 0));
    for (let i = Math.floor(-shift / step); i <= Math.ceil((w - shift) / step); i++) {
      const index = (i + 1 + row * 4) % cards.length;
      const img = cards[(index + cards.length) % cards.length];
      const scale = Math.max(width / img.width, height / img.height);
      at(g, i * step + shift, y, 1, -.036, () => {
        box(g, -width / 2, -height / 2, width, height, 28);
        g.clip();
        g.drawImage(img, -img.width * scale / 2, -img.height * scale / 2, img.width * scale, img.height * scale);
      });
    }
  }
  const i = spec.values.findLastIndex(value => value.at * FPS <= f + 1e-8);
  if (i < 0) return;
  const value = spec.values[i], age = f - value.at * FPS;
  const enter = i ? pop(age, -4, 12) : pop(age, -3, 11);
  const next = spec.values[i + 1];
  const exit = next ? ease(f - next.at * FPS, -5, 0) : 0;
  at(g, w / 2, h / 2 - (portrait ? 55 : 25), fit * enter * (1 - .64 * exit), -.028, () => {
    text(g, String(value.count), portrait ? 0 : -211, portrait ? 0 : -7, portrait ? 350 : 362, portrait ? 950 : 615, LIME, 'monospace');
    text(g, value.unit, portrait ? 0 : 328, portrait ? 237 : 14, portrait ? 123 : 150, portrait ? 950 : 430, CREAM);
  });
}

function slash(g, spec, f, w, h, images) {
  if (f <= 0 || f >= 18) return;
  // Cover all corners on the cut even on a tall canvas.
  const angle = .22;
  const half = (w * cos(angle) + h * sin(angle)) / 2 + 2;
  const travel = Math.max(1.23 * w, 2 * half / cos(angle) + 2);
  const x = w / 2 + mix(-travel, travel, ease(f, 0, 18));
  at(g, x, h / 2, 1, angle, () => {
    const extent = h + w * sin(angle);
    g.fillStyle = INK;
    g.fillRect(-half, -extent, half * 2, extent * 2);
    g.fillStyle = spec.color ?? LIME;
    g.fillRect(-half + w * .03, -extent, half * 2 - w * .08, extent * 2);
    if (spec.icon) picture(g, images, spec.icon, 202);
  });
}

function iris(g, spec, f, w, h, images) {
  if (f <= 0 || f >= 14) return;
  const reveal = f < 6 ? ease(f, 0, 6) : 1 - ease(f, 6, 14);
  at(g, w / 2, h / 2, reveal, 0, () => {
    dot(g, 0, 0, Math.hypot(w, h) * .522, spec.color ?? INK);
    if (spec.icon) picture(g, images, spec.icon, 240);
  });
}

export function drawSelector(ctx, spec, seconds, width, height, images = {}) {
  if (seconds < 0) return;
  const scale = Math.min(width, height) / 1080;
  const w = width / scale, h = height / scale;
  const frame = seconds * FPS, end = (spec.duration ?? 3) * (spec.speed ?? 1) * FPS;
  at(ctx, 0, 0, scale, 0, () => {
    switch (spec.type) {
      case 'selector': return selector(ctx, spec, frame, end, w, h, h > w);
      case 'orbit': return orbit(ctx, spec, frame, end, w, h, h > w, images);
      case 'ticker': return ticker(ctx, spec, frame, w, h, h > w, images);
      case 'slash': return slash(ctx, spec, frame, w, h, images);
      case 'iris': return iris(ctx, spec, frame, w, h, images);
      default: throw new Error('Unknown selector effect');
    }
  });
}
