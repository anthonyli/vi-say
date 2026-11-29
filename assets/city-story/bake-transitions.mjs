// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import {renderPreviewJobs} from '../remotion/render-preview.mjs';
import {mkdtemp, rm, symlink, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {glTransitionPreset} from '../remotion/gl-transitions.mjs';

// Bake the two authored shots, without captions, using the same component as the film.
// Local HTML then plays the real shader even in browsers without HTML-in-canvas.
export async function bakeTransitions(doc, preview, scale = 1) {
  const jobs = doc.shots.flatMap((shot,index) => {
    const preset = glTransitionPreset(shot.transition);
    if (!index || !preset) return [];
    const first = Math.ceil(shot.start*doc.fps);
    const frames = Math.min(Math.ceil(shot.end*doc.fps)-first, Math.max(1,Math.round(preset.seconds*doc.fps)));
    shot.transitionFrames = frames;
    return [{shot, first, frames, name:'junction-'+index+'.mp4'}];
  });
  if (!jobs.length) return;
  const scratch = await mkdtemp(path.join(path.dirname(preview),'shader-'));
  const timeline = props => 'window.viSayPreview = '+JSON.stringify({props,recorded:false})+';\n';
  try {
    await symlink(path.resolve(preview,'media'),path.join(scratch,'media'),'dir');
    await writeFile(path.join(scratch,'timeline.js'),timeline({...doc, imagesOnly:true}));
    const entry = fileURLToPath(new URL('./review.jsx',import.meta.url));
    await renderPreviewJobs(scratch, entry, jobs.map(({first,frames,name}) => ({
      output:path.join(preview,'media',name), frameRange:[first,first+frames-1], muted:true, scale,
    })));
    for (const {shot,name} of jobs) shot.transitionClip = name;
    await writeFile(path.join(preview,'timeline.js'),timeline(doc));
  } finally {
    await rm(scratch,{recursive:true,force:true});
  }
}
