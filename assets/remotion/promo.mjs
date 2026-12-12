// Copyright 2026 Anthony Li
// SPDX-License-Identifier: Apache-2.0

import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {validatePromo} from './effects/promo-motion.mjs';
import {loadRuntime} from './runtime.mjs';
import {versionPreview} from './version-preview.mjs';

const imageTypes = new Map([['.png', 'png'], ['.jpeg', 'jpeg'], ['.jpg', 'jpeg'], ['.webp', 'webp'], ['.svg', 'svg+xml']]);

// Inline small textures so the supplied demo can also run from a local file URL.
export async function preparePromo(input) {
  const doc = JSON.parse(await fs.readFile(input, 'utf8'));
  const assets = new Map(), images = new Map();
  let remaining = 128 * 1024;
  for (const key of validatePromo(doc)) {
    const source = path.resolve(path.dirname(input), doc.images[key]);
    const ext = path.extname(source).toLowerCase();
    const info = await fs.stat(source);
    if (!imageTypes.has(ext) || !info.isFile() || !info.size) throw new Error('Invalid promo image: ' + key);
    if (info.size <= remaining) {
      remaining -= info.size;
      images.set(key, 'data:image/' + imageTypes.get(ext) + ';base64,' + await fs.readFile(source, 'base64'));
    } else {
      if (!assets.has(source)) assets.set(source, 'texture-' + assets.size + ext);
      images.set(key, 'media/' + assets.get(source));
    }
  }
  return {timeline: {...doc, images: Object.fromEntries(images)}, assets};
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [input, target, ...extra] = process.argv.slice(2);
  if (!input || !target || extra.length) throw new Error('Usage: node promo.mjs TIMELINE.json PREVIEW_DIR|--validate-only');
  const {timeline, assets} = await preparePromo(input);
  if (target === '--validate-only') console.log('Valid promo timeline and local image paths');
  else {
    const compositionEntry = fileURLToPath(new URL('./src/promo.jsx', import.meta.url));
    console.log(await versionPreview(timeline, assets, path.resolve(target), await loadRuntime(), {compositionEntry}));
  }
}
