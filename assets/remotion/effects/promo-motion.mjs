// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import {createHandheld, validateHandheld} from './promo-handheld.mjs';
import {drawPixel, validatePixel} from './promo-pixel.mjs';
import {drawSelector, validateSelector} from './promo-selector.mjs';

const pixel = ['coin', 'pixel-cursor', 'sparkles', 'fireworks', 'pixel-swipe', 'pixel-reveal', 'glitch'];
const selector = ['orbit', 'selector', 'ticker', 'slash', 'iris'];
export const PROMO_EFFECTS = ['backdrop', 'pop-text', 'handheld', ...pixel, ...selector];
const common = ['type', 'start', 'duration', 'speed'];
const normalized = n => Number.isFinite(n) && n >= 0 && n <= 1;
const positive = n => Number.isFinite(n) && n > 0;
const isObject = obj => obj !== null && typeof obj === 'object' && !Array.isArray(obj);
const color = value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value);

function checkKeys(obj, fields) {
  if (!isObject(obj)) throw new Error('Expected an object');
  for (const key of Object.keys(obj)) {
    if (!fields.includes(key)) throw new Error('Unknown promo field: ' + key);
  }
}

function validateArt(layer) {
  const bg = layer.type === 'backdrop';
  checkKeys(layer, [...common, 'color', ...(bg ? ['toColor', 'image', 'zoom'] : ['text', 'y', 'size', 'outline'])]);
  for (const key of ['color', 'toColor', 'outline']) {
    if (key in layer && !color(layer[key])) throw new Error(key + ' needs #RRGGBB');
  }
  if (bg) {
    if ('zoom' in layer && !positive(layer.zoom)) throw new Error('Expected positive zoom');
  } else if (typeof layer.text !== 'string' || !layer.text.trim() || /[\r\n]/.test(layer.text)
    || ('y' in layer && !normalized(layer.y)) || ('size' in layer && !(positive(layer.size) && layer.size <= 1))) {
    throw new Error('pop-text needs a single line and proportional size/y');
  }
}

export function validatePromo(doc) {
  checkKeys(doc, ['title', 'width', 'height', 'fps', 'duration', 'images', 'layers']);
  if (![doc.width, doc.height].every(n => Number.isInteger(n) && n > 0 && n % 2 === 0)
      || !positive(doc.fps) || !positive(doc.duration) || Math.round(doc.duration * doc.fps) < 1)
    throw new Error('Expected even dimensions, positive fps and at least one frame');
  if (('title' in doc && typeof doc.title !== 'string') || ('images' in doc && !isObject(doc.images))
      || !Array.isArray(doc.layers) || !doc.layers.length)
    throw new Error('Expected a title string, image map and non-empty layers');
  const images = new Set();
  for (const [index, layer] of doc.layers.entries()) {
    try {
      if (!isObject(layer) || !PROMO_EFFECTS.includes(layer.type)) throw new Error('Unknown promo effect');
      if (!Number.isFinite(layer.start) || layer.start < 0 || !positive(layer.duration)
          || layer.start + layer.duration > doc.duration + 1e-8 || ('speed' in layer && !positive(layer.speed)))
        throw new Error('Invalid layer timing');
      if (pixel.includes(layer.type)) validatePixel(layer);
      else if (selector.includes(layer.type)) validateSelector(layer);
      else if (layer.type === 'handheld') validateHandheld(layer);
      else validateArt(layer);
      const refs = ['screen', 'alternate', 'image', 'icon'].filter(key => key in layer).map(key => layer[key]);
      for (const key of [...refs, ...(layer.icons ?? []), ...(layer.images ?? [])]) {
        if (typeof key !== 'string' || !key || !Object.hasOwn(doc.images ?? {}, key)
            || typeof doc.images[key] !== 'string' || !doc.images[key].trim()) throw new Error('Missing image: ' + key);
        images.add(key);
      }
    } catch (error) {
      throw new Error('layers[' + index + ']: ' + error.message, {cause: error});
    }
  }
  return images;
}

function backdrop(ctx, layer, progress, w, h, images) {
  if (layer.toColor) {
    const gradient = ctx.createLinearGradient(0, 0, w * .3, h);
    gradient.addColorStop(0, layer.color ?? '#11162b');
    gradient.addColorStop(1, layer.toColor);
    ctx.fillStyle = gradient;
  } else ctx.fillStyle = layer.color ?? '#11162b';
  ctx.fillRect(0, 0, w, h);
  if (layer.image) {
    const img = images[layer.image];
    const zoom = 1 + ((layer.zoom ?? 1) - 1) * progress * progress * (3 - 2 * progress);
    const s = zoom * Math.max(w / img.width, h / img.height);
    ctx.drawImage(img, (w - img.width * s) / 2, (h - img.height * s) / 2, img.width * s, img.height * s);
  }
}

// Stagger individual glyphs, with a short overshoot and a solid lower edge.
function popText(ctx, layer, seconds, w, h) {
  const letters = Array.from(layer.text);
  const size = Math.min((layer.size ?? .094) * Math.min(w, h), w * .88 / letters.length);
  ctx.font = '900 ' + size + 'px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineWidth = size * .1;
  ctx.strokeStyle = layer.outline ?? '#0d1c40';
  for (const [i, letter] of letters.entries()) {
    const t = Math.min(1, (seconds * 30 - i * 1.2) / 8);
    if (t <= 0) continue;
    const x = w / 2 + (i - (letters.length - 1) / 2) * size;
    const y = h * (layer.y ?? .12) + size * (.65 * (1 - t) ** 3 - Math.sin(Math.PI * t) * .12);
    ctx.globalAlpha = Math.min(1, t * 3);
    ctx.strokeText(letter, x, y + size * .07);
    ctx.strokeText(letter, x, y);
    ctx.fillStyle = layer.color ?? '#fffbee';
    ctx.fillText(letter, x, y);
  }
}

// Reuse the renderer while a device is on screen. All motion comes from absolute time.
export function createPromoPainter(ctx, doc, images, three) {
  const {width: w, height: h} = doc;
  const devices = new Map();
  return {
    draw(time) {
      ctx.clearRect(0, 0, w, h);
      for (const layer of doc.layers) {
        const elapsed = time - layer.start;
        if (elapsed < -1e-8 || elapsed >= layer.duration - 1e-8) {
          if (devices.has(layer)) {
            devices.get(layer).dispose();
            devices.delete(layer);
          }
          continue;
        }
        const seconds = Math.max(0, elapsed) * (layer.speed ?? 1);
        ctx.save();
        try {
          if (layer.type === 'backdrop') backdrop(ctx, layer, elapsed / layer.duration, w, h, images);
          else if (layer.type === 'pop-text') popText(ctx, layer, seconds, w, h);
          else if (layer.type === 'handheld') {
            if (!devices.has(layer)) devices.set(layer, createHandheld(three, layer, w, h, images));
            devices.get(layer).draw(ctx, seconds);
          } else if (pixel.includes(layer.type)) drawPixel(ctx, layer, seconds, w, h, images);
          else drawSelector(ctx, layer, seconds, w, h, images);
        } finally {
          ctx.restore();
        }
      }
    },
    dispose() {
      for (const device of devices.values()) device.dispose();
      devices.clear();
    },
  };
}
