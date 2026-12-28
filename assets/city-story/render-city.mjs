// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { verifyEdition, digest, roamFiles, portableCopy } from './edition.mjs';
import { withPictureCache, renderParts } from './render-parts.mjs';
import { renderPreviewJobs } from '../remotion/render-preview.mjs';
import { loadRuntime } from '../remotion/runtime.mjs';

import { verifySound } from './verify-sound.mjs';

import { verifyMotion } from './verify-motion.mjs';
export { isFlash } from './verify-motion.mjs';

export function pictureJobs(props, scratch) {
  // Bound the intermediate frame cache even on long episodes. Audio is encoded once.
  const count = Math.ceil(props.duration * props.fps);
  const jobs = [];
  for (let from = 0; from < count; from += 720) {
    jobs.push({
      output: path.join(scratch, 'picture-' + jobs.length + '.mp4'),
      scale: 1.5,
      muted: true,
      frameRange: [from, Math.min(from + 719, count - 1)],
    });
  }
  return jobs;
}

async function renderRoam(dir, entry, props, files, scratch, movie, cache) {
  const jobs = pictureJobs(props, scratch);
  const { renderer } = await loadRuntime();
  await renderParts({ dir, entry, jobs, files, cache, fps: props.fps, renderer });
  const list = path.join(scratch, 'parts.ffconcat');
  await fs.writeFile(list, jobs.map((j) => 'file ' + path.basename(j.output) + '\n').join(''));
  const duration = String(Math.ceil(props.duration * props.fps) / props.fps);
  await renderer.RenderInternals.callFf({
    bin: 'ffmpeg',
    indent: false,
    logLevel: 'error',
    binariesDirectory: null,
    args: [
      '-v',
      'error',
      '-xerror',
      '-f',
      'concat',
      '-safe',
      '1',
      '-i',
      list,
      '-i',
      path.join(dir, 'media/narration.wav'),
      '-map',
      '0:v:0',
      '-map',
      '1:a:0',
      '-c:v',
      'copy',
      '-c:a',
      'aac',
      '-ar',
      '48000',
      '-b:a',
      '256k',
      '-af',
      'apad=whole_dur=' + duration,
      '-t',
      duration,
      '-movflags',
      '+faststart',
      movie,
    ],
  });
}

async function main() {
  const [input, root, option] = process.argv.slice(2);
  const dir = await fs.realpath(input),
    version = path.basename(dir);
  if (!/^v[1-9]\d*$/.test(version) || path.basename(path.resolve(input)) !== version)
    throw Error('请选择已核对的 vN 预览目录');
  const entry = await verifyEdition(dir);
  const text = await fs.readFile(path.join(dir, 'timeline.js'), 'utf8');
  const { props } = JSON.parse(text.replace(/^\s*window\.viSayPreview\s*=\s*/, '').replace(/;\s*$/, ''));
  const files = props.roam ? await roamFiles(dir) : null;
  const inspect = async (movie) => {
    const { renderer } = await loadRuntime();
    const motion = await verifyMotion(movie, props, renderer, dir);
    const sound = await verifySound(renderer, path.join(dir, 'media/narration.wav'), movie, props);
    const result = { ...motion, sound };
    console.log(JSON.stringify(result));
    return result;
  };
  if (option === '--verify') return inspect(path.resolve(root));
  if (option) throw Error('Unknown city-render option');
  const dest = path.resolve(root, version),
    filename = '城市正片-' + version + '.mp4';
  await fs.mkdir(dest, { recursive: true });
  const final = path.join(dest, filename);
  const portable = path.join(dest, '三维漫游'),
    audit = path.join(dest, '成片核对.json');
  for (const output of files ? [final, portable, audit] : [final]) {
    try {
      await fs.lstat(output);
      throw Error('此版本已有成片或配套文件，请核对输出目录 ' + output);
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  async function exportFilm(scratch, cache) {
    const movie = path.join(scratch, filename);
    // Use the frozen PCM master once. In particular a 24 kHz mono source
    // must not be mixed down or fractionally shifted by a browser audio graph.
    if (files) await renderRoam(dir, entry, props, files, scratch, movie, cache);
    else await renderPreviewJobs(dir, entry, [{ output: movie, scale: 1.5 }]);
    let report;
    try {
      report = await inspect(movie);
    } catch (error) {
      const candidate = path.join(dest, '待核对-' + path.basename(scratch) + '.mp4');
      await fs.rename(movie, candidate);
      throw Error(error.message + '，候选保留在 ' + candidate, { cause: error });
    }
    if (files) {
      const folder = path.join(scratch, 'tour');
      await portableCopy(dir, folder, files);
      const result = {
        ...report,
        version,
        filename,
        sha256: await digest(movie),
        edition: files['city-edition.json'],
      };
      await fs.writeFile(path.join(scratch, 'audit'), JSON.stringify(result, null, 2) + '\n');
      await fs.rename(folder, portable);
      await fs.link(path.join(scratch, 'audit'), audit);
      console.log(path.join(portable, 'index.html'));
    }
    await fs.link(movie, final);
    console.log(final);
  }
  if (files) return withPictureCache(dest, exportFilm);
  const scratch = await fs.mkdtemp(path.join(dest, '.render-'));
  try {
    await exportFilm(scratch);
  } finally {
    await fs.rm(scratch, { recursive: true, force: true });
  }
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
