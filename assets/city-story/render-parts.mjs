// Copyright 2026 Anthony Li. SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { digest } from './edition.mjs';
import { renderPreviewJobs } from '../remotion/render-preview.mjs';

const MiB = 1024 * 1024;
const size = async (file) => (await fs.stat(file)).size;
const length = ({ frameRange: [a, b] }) => b - a + 1;
const hash = (value) => createHash('sha256').update(JSON.stringify(value)).digest('hex');

// Each local process announces its PID before checking for competitors. A killed
// renderer can leave a scratch directory but never a usable, unverified take.
export async function withPictureCache(dest, task) {
  const cache = path.join(path.dirname(dest), '.city-render-' + path.basename(dest));
  await fs.mkdir(cache, { recursive: true });
  if (!(await fs.lstat(cache)).isDirectory()) throw Error('分段缓存目录无效 ' + cache);
  const marker = path.join(cache, '.vi-say-parts');
  const contents = await fs.readdir(cache);
  if (!contents.length) await fs.writeFile(marker, '', { flag: 'wx' });
  else if (!contents.includes('.vi-say-parts')) throw Error('已有同名目录，拒绝覆盖 ' + cache);
  const scratch = await fs.mkdtemp(path.join(cache, '.run-' + process.pid + '-'));
  let completed = false;
  try {
    for (const name of await fs.readdir(cache)) {
      const other = path.join(cache, name);
      const owner = /^\.run-(\d+)-\w{6}$/.exec(name);
      if (!owner || other === scratch) continue;
      try {
        process.kill(Number(owner[1]), 0);
        throw Error('此版本仍在导出，请勿重复启动 ' + cache);
      } catch (error) {
        if (error.code !== 'ESRCH') throw error;
        await fs.rm(other, { recursive: true, force: true });
      }
    }
    await task(scratch, cache);
    completed = true;
    for (const name of await fs.readdir(cache)) {
      if (/^picture-\d+\.mp4(\.json)?$/.test(name)) await fs.unlink(path.join(cache, name));
    }
  } finally {
    await fs.rm(scratch, { recursive: true, force: true });
    // Never recursively remove an output root or an unrelated file.
    if (!completed) console.error('重跑同一命令可续渲，分段缓存 ' + cache);
    else if ((await fs.readdir(cache)).length === 1) {
      await fs.unlink(marker);
      await fs.rmdir(cache);
    }
  }
}

// A new seal, renderer implementation, GL backend, or exact frame range must
// invalidate old encodings even when the version number and filenames match.
async function renderIdentity(files, fps) {
  const tools = await Promise.all([
    './render-city.mjs', './render-parts.mjs', '../remotion/render-preview.mjs',
    '../remotion/runtime.mjs', '../remotion/src/preview-render-entry.jsx',
  ].map((name) => digest(new URL(name, import.meta.url))));
  return hash([files['city-edition.json'], tools, fps, process.platform, process.arch, process.version, process.env.VI_SAY_GL]);
}

export async function checkPart(renderer, job, fps) {
  const result = await renderer.RenderInternals.callFf({
    bin: 'ffprobe', indent: false, logLevel: 'error', binariesDirectory: null,
    args: ['-v', 'error', '-count_frames', '-show_entries',
      'stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames', '-of', 'json', job.output],
  });
  const { streams } = JSON.parse(result.stdout);
  const [video] = streams;
  const [n, d] = (video?.r_frame_rate ?? '').split('/').map(Number);
  if (result.stderr?.trim() || streams.length !== 1 || video.codec_type !== 'video' ||
      video.codec_name !== 'h264' || video.width !== 1920 || video.height !== 1080 ||
      n / d !== fps || Number(video.nb_read_frames) !== length(job))
    throw Error('画面分段的格式、解码或帧数有误 ' + path.basename(job.output));
}

export async function requireSpace(directory, bytes, statfs = fs.statfs) {
  const { bavail, bsize } = await statfs(directory);
  const free = bavail * bsize;
  if (free < bytes) throw Error(`空间不足，${directory} 预计还需 ${Math.ceil(bytes / MiB)} MiB，可用 ${Math.floor(free / MiB)} MiB`);
}

export async function renderParts({ dir, entry, jobs, files, cache, fps, renderer }, render = renderPreviewJobs) {
  const id = await renderIdentity(files, fps);
  const key = ({ frameRange, scale, muted }) => hash([id, frameRange, scale, muted]);
  const saved = (job) => path.join(cache, path.basename(job.output));
  const pending = [];
  let done = 0, bytes = 0;
  for (const job of jobs) {
    const file = saved(job);
    try {
      const record = JSON.parse(await fs.readFile(file + '.json', 'utf8'));
      if (record.key !== key(job) || !(await fs.lstat(file)).isFile() || record.sha256 !== await digest(file))
        throw Error('版本、帧区间或内容不符');
      await checkPart(renderer, { ...job, output: file }, fps);
    } catch (error) {
      if (error.code !== 'ENOENT') console.error('重渲 ' + path.basename(file) + '，' + error.message);
      await fs.rm(file + '.json', { force: true });
      await fs.rm(file, { force: true });
      pending.push(job);
      continue;
    }
    await fs.link(file, job.output);
    bytes += await size(file);
    done += length(job);
  }
  const publicFiles = Object.keys(files).filter(
    (name) => name === 'timeline.js' || (name.startsWith('media/') && !/\.(glb|js)$/.test(name)),
  );
  const total = jobs.reduce((sum, job) => sum + length(job), 0);
  const sizes = new Map(await Promise.all(Object.keys(files).map(async (name) => [name, await size(path.join(dir, name))])));
  const sum = (names) => names.reduce((s, n) => s + sizes.get(n), 0);
  const portable = sum(Object.keys(files));
  const temporary = os.tmpdir();
  const shared = (await fs.stat(temporary)).dev === (await fs.stat(cache)).dev;
  const progress = async (staging = 0) => {
    console.error(`正片画面 ${done}/${total} 帧`);
    // Start with 12 Mbit/s, then use observed compressed bytes per frame.
    const rest = (total - done) * (done ? bytes / done : 1.5 * MiB / fps);
    const movie = bytes + rest + 32000 * total / fps;
    const work = staging + (done < total ? Math.min(720, total - done) * 0.5 * MiB : 0);
    if (!shared && work) await requireSpace(temporary, work);
    await requireSpace(cache, Math.max(rest + (shared ? work : 0), rest + movie + portable) + 128 * MiB);
  };
  console.error(`已核对并复用 ${jobs.length - pending.length}/${jobs.length} 段`);
  await progress(pending.length ? sum(publicFiles) : 0);
  if (pending.length) await render(dir, entry, pending, {
    publicFiles,
    onJobComplete: async (job) => {
      await checkPart(renderer, job, fps);
      const record = { key: key(job), sha256: await digest(job.output) };
      await fs.link(job.output, saved(job));
      // Commit the digest last. A partial JSON file is discarded on restart.
      await fs.writeFile(saved(job) + '.json', JSON.stringify(record), { flag: 'wx' });
      done += length(job);
      bytes += await size(job.output);
      await progress();
    },
  });
  if (done !== total) throw Error('画面分段未全部完成');
}
