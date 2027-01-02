// SPDX-License-Identifier: Apache-2.0

// Reserve a slot for the street scene and only queue distinct props that
// will still fit beside it. Repeated cuts to the same GLB cost no new slot.
export function openingModel(shots, index, overview, remaining, capacity, modelFor) {
  const queue = new Map();
  const city = shots[overview];
  for (let i = index + 1; i < shots.length && queue.size < capacity - 1; i++) {
    const shot = shots[i];
    if (i === overview || !shot.roam) break;
    const name = modelFor(shot);
    if (name && name !== 'street.glb' && !queue.has(name)) queue.set(name, shot);
  }
  const lead = Math.max(0, Math.ceil(remaining / 2) - 1);
  if (lead >= queue.size) return city;
  return [...queue.values()][queue.size - lead - 1];
}

// Shader-injected contact shadows, sky and horizon textures are not stored
// in the original GLB. A mirror target is owned by its own render pass.
export function sceneTextures(entry) {
  const maps = new Set(entry.preloadMaps);
  const include = t => { if (t?.isTexture && !t.isRenderTargetTexture) maps.add(t); };
  entry.scene.traverse(o => {
    for (const m of [].concat(o.material || [])) {
      for (const [k,t] of Object.entries(m)) if (k !== 'envMap') include(t);
      for (const uniform of Object.values(m.uniforms || {})) include(uniform?.value);
    }
  });
  return maps;
}
