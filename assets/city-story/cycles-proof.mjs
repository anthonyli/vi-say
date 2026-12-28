// SPDX-License-Identifier: Apache-2.0
// Render from the compiler's final frame numbers, including mid-shot cue poses.
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { stdin } from 'node:process';
import { renderShot, sampleIndices } from './cycles.mjs';

const target = process.argv[2];
const config = { program: process.env.VISAY_BLENDER, cache: process.env.VISAY_CYCLES_CACHE };
const chunks = [];
for await (const chunk of stdin) chunks.push(chunk);
const { fps, jobs } = JSON.parse(Buffer.concat(chunks).toString('utf8'));
await mkdir(target);
const samples = [];
for (const { shot, file } of jobs) {
  const selection = sampleIndices(shot);
  const result = await renderShot(config, { fps }, shot, file, selection);
  const frames = [];
  for (const index of selection) {
    const frame = shot.first + index;
    const name = 'frame-' + String(frame).padStart(6, '0') + '.jpg';
    await writeFile(path.join(target, name), await result.frame(index), { flag: 'wx' });
    frames.push({ frame, file: name });
  }
  samples.push({ label: shot.label, key: result.key, settings: shot.cycles, frames });
}
await writeFile(path.join(target, 'frames.json'), JSON.stringify({ fps, samples }, null, 2) + '\n');
