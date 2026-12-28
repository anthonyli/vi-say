// SPDX-License-Identifier: Apache-2.0
import * as T from 'three';

// Decode directly into the GLB backing store. Array.from(atob(...)) boxes
// every byte, which can exceed a mobile tab's memory before the first draw.
export function unpackGLB(text) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(text);
  const pad = text.endsWith('==') ? 2 : text.endsWith('=') ? 1 : 0;
  const out = new Uint8Array(Math.floor((text.length * 3) / 4) - pad);
  for (let i = 0, offset = 0; i < text.length; i += 65536) {
    const chunk = atob(text.slice(i, i + 65536));
    for (let j = 0; j < chunk.length; j++) out[offset++] = chunk.charCodeAt(j);
  }
  return out;
}

// Chrome can refuse an ImageBitmapLoader fetch for a blob:null URL on file://.
// Decode the embedded image bytes directly. Leave samplers and color space to glTF.
export function embeddedTextures(parser) {
  const base = parser.loadImageSource.bind(parser);
  const bitmaps = new Map();
  parser.loadImageSource = async (i, sourceLoader) => {
    const image = parser.json.images[i];
    if (image.bufferView == null || typeof createImageBitmap === 'undefined') return base(i, sourceLoader);
    if (!bitmaps.has(i))
      bitmaps.set(
        i,
        parser.getDependency('bufferView', image.bufferView).then((bytes) =>
          createImageBitmap(new Blob([bytes], { type: image.mimeType }), {
            colorSpaceConversion: 'none',
            premultiplyAlpha: 'none',
          }),
        ),
      );
    return new T.CanvasTexture(await bitmaps.get(i));
  };
  return { name: 'EmbeddedCityTextures' };
}

// A long itinerary can have dozens of buildings with independent textures.
// Keep the common terrain and the most recently used scenes. Eviction never
// closes an environment map shared by the renderer or the room light.
export function releaseModel({ object, mixer, reflections, sun }) {
  mixer.stopAllAction();
  mixer.uncacheRoot(object);
  reflections?.dispose();
  sun.shadow?.dispose();
  const resources = new Set(),
    images = new Set();
  object.traverse((node) => {
    if (!node.isMesh && !node.isPoints) return;
    resources.add(node.geometry);
    for (const m of [].concat(node.material)) {
      if (resources.has(m)) continue;
      resources.add(m);
      for (const [name, texture] of Object.entries(m)) {
        if (!texture?.isTexture || name === 'envMap') continue;
        resources.add(texture);
        if (texture.image?.close) images.add(texture.image);
      }
    }
  });
  for (const resource of resources) resource.dispose();
  for (const bitmap of images) bitmap.close();
}

export function retainModel(cache, name, capacity = 4) {
  const ready = cache.get(name);
  cache.delete(name);
  cache.set(name, ready);
  for (const [key, entry] of cache) {
    if (cache.size <= capacity) break;
    if (key === 'street.glb' || key === name) continue;
    cache.delete(key);
    entry.then(releaseModel, () => {});
  }
  return ready;
}
