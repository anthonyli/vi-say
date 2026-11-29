// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { verifyEdition } from './edition.mjs';
import { renderPreviewJobs } from '../remotion/render-preview.mjs';
import { loadRuntime } from '../remotion/runtime.mjs';

export function isFlash(a, b, c) {
  let sum = 0,
    large = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i] - b[i],
      y = c[i] - b[i];
    if (x * y <= 0) continue;
    const delta = Math.min(Math.abs(x), Math.abs(y));
    sum += delta;
    if (delta > 25) large++;
  }
  return sum / a.length > 4 && large / a.length > 0.06;
}

async function verify(file, props, renderer) {
  const inRoute = props.routeStops?.length;
  const filter = (inRoute ? 'crop=iw*.644:ih*.673:iw*.315:ih*.101,' : '') + 'scale=112:64:flags=area';
  const stream = renderer.RenderInternals.callFf({
    bin: 'ffmpeg',
    indent: false,
    logLevel: 'error',
    binariesDirectory: null,
    options: { buffer: false, encoding: null },
    args: [
      '-v',
      'error',
      '-xerror',
      '-i',
      file,
      '-vf',
      filter,
      '-an',
      '-pix_fmt',
      'gray',
      '-c:v',
      'rawvideo',
      '-f',
      'image2pipe',
      'pipe:1',
    ],
  });
  const windows = props.shots.slice(1).flatMap((shot, k) => {
    const prior = props.shots[k],
      stop = props.routeStops?.find((s) => s.start === shot.start);
    if (shot.kind !== 'image' || (!stop && prior.kind !== 'image')) return [];
    const at = shot.start + (stop?.flightSeconds ?? 0);
    return [[at, Math.min(shot.end, at + 1)]];
  });
  let rest = Buffer.alloc(0),
    a,
    b,
    count = 0;
  const issues = [],
    size = 112 * 64;
  for await (const chunk of stream.stdout) {
    const data = Buffer.concat([rest, chunk]);
    let pos = 0;
    while (pos + size <= data.length) {
      const c = data.subarray(pos, pos + size),
        t = (count - 1) / props.fps;
      if (a && windows.some(([start, end]) => t >= start && t <= end) && isFlash(a, b, c))
        issues.push(t.toFixed(3));
      a = b;
      b = c;
      count++;
      pos += size;
    }
    rest = data.subarray(pos);
  }
  await stream;
  if (rest.length || count !== Math.ceil(props.duration * props.fps)) throw Error('整片帧数不匹配');
  if (issues.length) throw Error('图片接点有明暗反转，须复核（秒）：' + issues.slice(0, 20).join('、'));
}

async function main() {
  const [input, root] = process.argv.slice(2);
  const dir = await fs.realpath(input),
    version = path.basename(dir);
  if (!/^v[1-9]\d*$/.test(version)) throw Error('请选择已核对的 vN 预览目录');
  const entry = await verifyEdition(dir);
  const text = await fs.readFile(path.join(dir, 'timeline.js'), 'utf8');
  const { props } = JSON.parse(text.replace(/^\s*window\.viSayPreview\s*=\s*/, '').replace(/;\s*$/, ''));
  const dest = path.resolve(root, version),
    filename = '城市正片-' + version + '.mp4';
  await fs.mkdir(dest, { recursive: true });
  const final = path.join(dest, filename);
  try {
    await fs.access(final);
    throw Error('此版本已有正片；修改后请使用新的预览版本');
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  const scratch = await fs.mkdtemp(path.join(dest, '.render-'));
  try {
    const movie = path.join(scratch, filename);
    await renderPreviewJobs(dir, entry, [
      { output: movie, scale: 1.5 },
    ]);
    const { renderer } = await loadRuntime();
    await verify(movie, props, renderer);
    await fs.link(movie, final);
    console.log(final);
  } finally {
    await fs.rm(scratch, { recursive: true, force: true });
  }
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
